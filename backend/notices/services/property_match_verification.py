from django.db import transaction
from django.utils import timezone

from notices.models import Notice
from notices.services.notification_match_policy import evaluate_saved_search_match
from searches.models import (
    PropertyMatchVerificationHistory,
    SavedSearchMatch,
)


class PropertyMatchVerificationConflict(Exception):
    pass


def _require_administrator(administrator):
    if not (
        administrator
        and administrator.is_authenticated
        and administrator.is_active
        and administrator.is_staff
    ):
        raise PermissionError("Administrator access is required.")


def _remarks(value):
    if not isinstance(value, str):
        raise ValueError("Review remarks must be text.")
    value = value.strip()
    if not value:
        raise ValueError("Review remarks are required.")
    if len(value) > 5000:
        raise ValueError("Review remarks are too long.")
    return value


def _history(match, action, administrator=None, remarks="", evidence=None, previous_evidence=None):
    return PropertyMatchVerificationHistory.objects.create(
        match=match,
        match_id_snapshot=match.pk,
        saved_search_id_snapshot=match.saved_search_id,
        notice_id_snapshot=match.notice_id,
        action=action,
        administrator=administrator,
        remarks=remarks,
        evidence=evidence if evidence is not None else match.matched_criteria,
        previous_evidence=previous_evidence or [],
    )


def ensure_pending_verification_history(match):
    if not match.verification_history.exists():
        return _history(
            match,
            PropertyMatchVerificationHistory.Action.PENDING,
            remarks="Canonical property match created; administrator review is pending.",
        )
    return None


def invalidate_changed_match_evidence(match, new_evidence):
    """Drop a prior decision when canonical evidence for this customer match changes."""
    old_evidence = match.matched_criteria
    if old_evidence == new_evidence and match.is_current:
        return False

    _history(
        match,
        PropertyMatchVerificationHistory.Action.INVALIDATED,
        remarks="Canonical matching evidence changed; prior verification is no longer valid.",
        evidence=new_evidence,
        previous_evidence=old_evidence,
    )
    match.verification_status = SavedSearchMatch.VerificationStatus.PENDING
    match.verification_decided_by = None
    match.verification_decided_at = None
    match.verification_remarks = ""
    match.verification_evidence = []
    match.matched_criteria = new_evidence
    match.matched_at = timezone.now()
    match.is_current = True
    match.save(update_fields=[
        "verification_status",
        "verification_decided_by",
        "verification_decided_at",
        "verification_remarks",
        "verification_evidence",
        "matched_criteria",
        "matched_at",
        "is_current",
    ])
    _history(
        match,
        PropertyMatchVerificationHistory.Action.PENDING,
        remarks="Updated canonical evidence requires a new administrator review.",
    )
    return True


def invalidate_removed_match(match):
    """Preserve audit history before a stale per-search match is removed."""
    if not match.is_current:
        return False
    _history(
        match,
        PropertyMatchVerificationHistory.Action.INVALIDATED,
        remarks="Canonical saved-search match is no longer valid.",
    )
    match.is_current = False
    match.verification_status = SavedSearchMatch.VerificationStatus.INVALIDATED
    match.verification_decided_by = None
    match.verification_decided_at = None
    match.verification_remarks = ""
    match.verification_evidence = []
    match.save(update_fields=[
        "is_current",
        "verification_status",
        "verification_decided_by",
        "verification_decided_at",
        "verification_remarks",
        "verification_evidence",
    ])
    return True


def _locked_match(match_id):
    reference = SavedSearchMatch.objects.only("notice_id").get(pk=match_id)
    notice = Notice.objects.select_for_update().get(pk=reference.notice_id)
    match = (
        SavedSearchMatch.objects.select_for_update()
        .select_related("saved_search", "saved_search__user")
        .get(pk=match_id, notice=notice)
    )
    return notice, match


def _validate_match_for_verification(notice, match):
    if notice.status != Notice.Status.APPROVED:
        raise PropertyMatchVerificationConflict(
            "Only matches for an approved notice can be verified."
        )
    if not match.saved_search.is_active or not match.saved_search.user.is_active:
        raise PropertyMatchVerificationConflict(
            "The saved search or customer account is inactive."
        )
    evidence_policy = evaluate_saved_search_match(match)
    if not evidence_policy["eligible_for_notification_review"]:
        raise ValueError(
            "The match lacks an exact property identifier and location evidence required for verification."
        )


def _cancel_pending_user_notice_notifications(match, reason):
    from notifications.models import NotificationLog
    from searches.models import SavedSearchMatch

    candidates = (
        SavedSearchMatch.objects.filter(
            notice_id=match.notice_id,
            is_current=True,
            saved_search__user_id=match.saved_search.user_id,
            saved_search__is_active=True,
            saved_search__user__is_active=True,
            notice__status=Notice.Status.APPROVED,
        )
        .select_related("saved_search")
        .prefetch_related("saved_search__criteria")
    )
    another_eligible_match = any(
        evaluate_saved_search_match(candidate)["eligible_for_alert"]
        for candidate in candidates
    )
    if another_eligible_match:
        return 0

    return NotificationLog.objects.filter(
        notice_id=match.notice_id,
        subscription__user_id=match.saved_search.user_id,
        status__in=[
            NotificationLog.Status.PENDING,
            NotificationLog.Status.RETRY_WAIT,
        ],
    ).update(
        status=NotificationLog.Status.FAILED,
        failed_at=timezone.now(),
        next_retry_at=None,
        error_message=reason,
        updated_at=timezone.now(),
    )


@transaction.atomic
def verify_property_match(*, match_id, administrator, remarks):
    _require_administrator(administrator)
    remarks = _remarks(remarks)
    notice, match = _locked_match(match_id)
    _validate_match_for_verification(notice, match)

    if match.verification_status == SavedSearchMatch.VerificationStatus.VERIFIED:
        if match.is_current and match.verification_evidence == match.matched_criteria:
            return match, False
        raise PropertyMatchVerificationConflict(
            "Verification evidence changed. Review the pending match again."
        )
    if not match.is_current or match.verification_status != SavedSearchMatch.VerificationStatus.PENDING:
        raise PropertyMatchVerificationConflict(
            "Only a pending property match can be verified."
        )

    ensure_pending_verification_history(match)
    match.verification_status = SavedSearchMatch.VerificationStatus.VERIFIED
    match.verification_decided_by = administrator
    match.verification_decided_at = timezone.now()
    match.verification_remarks = remarks
    match.verification_evidence = match.matched_criteria
    match.save(update_fields=[
        "verification_status",
        "verification_decided_by",
        "verification_decided_at",
        "verification_remarks",
        "verification_evidence",
    ])
    _history(
        match,
        PropertyMatchVerificationHistory.Action.VERIFIED,
        administrator=administrator,
        remarks=remarks,
        evidence=match.verification_evidence,
    )

    from notifications.services import queue_approved_notice_notifications
    queue_approved_notice_notifications(notice.pk)
    return match, True


@transaction.atomic
def reject_property_match(*, match_id, administrator, remarks):
    _require_administrator(administrator)
    remarks = _remarks(remarks)
    notice, match = _locked_match(match_id)
    _validate_match_for_verification(notice, match)

    if match.verification_status == SavedSearchMatch.VerificationStatus.REJECTED:
        return match, False
    if not match.is_current or match.verification_status != SavedSearchMatch.VerificationStatus.PENDING:
        raise PropertyMatchVerificationConflict(
            "Only a pending property match can be rejected."
        )

    ensure_pending_verification_history(match)
    match.verification_status = SavedSearchMatch.VerificationStatus.REJECTED
    match.verification_decided_by = administrator
    match.verification_decided_at = timezone.now()
    match.verification_remarks = remarks
    match.verification_evidence = match.matched_criteria
    match.save(update_fields=[
        "verification_status",
        "verification_decided_by",
        "verification_decided_at",
        "verification_remarks",
        "verification_evidence",
    ])
    _history(
        match,
        PropertyMatchVerificationHistory.Action.REJECTED,
        administrator=administrator,
        remarks=remarks,
        evidence=match.verification_evidence,
    )
    _cancel_pending_user_notice_notifications(
        match,
        "Property match verification was rejected.",
    )
    return match, True


@transaction.atomic
def revoke_property_match_verification(*, match_id, administrator, remarks):
    _require_administrator(administrator)
    remarks = _remarks(remarks)
    notice, match = _locked_match(match_id)

    if match.verification_status == SavedSearchMatch.VerificationStatus.REVOKED:
        return match, False
    if not match.is_current or match.verification_status != SavedSearchMatch.VerificationStatus.VERIFIED:
        raise PropertyMatchVerificationConflict(
            "Only a verified property match can be revoked."
        )

    match.verification_status = SavedSearchMatch.VerificationStatus.REVOKED
    match.verification_decided_by = administrator
    match.verification_decided_at = timezone.now()
    match.verification_remarks = remarks
    match.save(update_fields=[
        "verification_status",
        "verification_decided_by",
        "verification_decided_at",
        "verification_remarks",
    ])
    _history(
        match,
        PropertyMatchVerificationHistory.Action.REVOKED,
        administrator=administrator,
        remarks=remarks,
        evidence=match.verification_evidence,
    )
    _cancel_pending_user_notice_notifications(
        match,
        "Property match verification was revoked.",
    )
    return match, True
