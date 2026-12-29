"""Manager-mediated promotion of narrowly scoped OCR evidence candidates."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from companies.internal_permissions import has_internal_permission
from notices.models import Notice, NoticeEntity, NoticeExtractionEvidence, NoticePage, ReviewHistory
from notices.services.candidate_options import candidate_options
from notices.services.entity_correction import correct_notice_entity
from notices.services.evidence_persistence import calculate_payload_hash, validate_evidence_payload


CANDIDATE_PERMISSIONS = (
    "notices.view_notice",
    "notices.view_noticeentity",
    "notices.view_noticepage",
    "notices.view_noticeextractionevidence",
    "notices.view_reviewhistory",
    "notices.change_notice",
    "matching.verify_schedule_associations",
)


class CandidateReviewConflict(Exception):
    pass


def can_review_candidates(user):
    return all(has_internal_permission(user, permission) for permission in CANDIDATE_PERMISSIONS)


def _authorize(user):
    if not can_review_candidates(user):
        raise PermissionDenied("Manager notice and association review permissions are required.")


def _state(notice_id):
    notice = Notice.objects.select_for_update().get(pk=notice_id)
    rows = list(NoticeEntity.objects.select_for_update().filter(notice=notice).order_by("pk"))
    entities = [
        {
            "id": row.pk,
            "entity_type": row.entity_type,
            "value": row.value,
            "confidence": row.confidence,
            "updated_at": row.updated_at.isoformat(),
        }
        for row in rows
    ]
    empty = {"digest": None, "evidence_id": None, "candidates": [], "can_edit": False}
    if notice.status != Notice.Status.NEEDS_REVIEW:
        return notice, rows, {**empty, "message": "Candidate selection is available only before notice approval."}

    pages = list(NoticePage.objects.select_for_update().filter(notice=notice).order_by("pk"))
    if len(pages) != 1:
        return notice, rows, {**empty, "message": "A multi-page or missing-page notice requires separate scope review."}

    evidence = NoticeExtractionEvidence.objects.select_for_update().filter(
        notice_page=pages[0]
    ).order_by("-pk").first()
    if evidence is None:
        return notice, rows, {**empty, "message": "No extraction evidence is available."}

    payload = evidence.payload
    try:
        if (
            not isinstance(payload, dict)
            or calculate_payload_hash(payload) != evidence.payload_hash
            or payload.get("verified") is not False
            or payload.get("requires_review") is not True
            or payload.get("approved_for_search") is not False
            or payload.get("eligible_for_alert") is not False
        ):
            raise ValueError("Invalid evidence")
        result = payload["notice_result"]
        validate_evidence_payload(result)
        if " ".join(result["raw_text"].split()) != " ".join(notice.notice_text.split()):
            raise ValueError("Notice text differs from evidence")
        options = candidate_options(result, entities)
    except (AttributeError, KeyError, TypeError, ValueError):
        return notice, rows, {**empty, "message": "The latest evidence cannot safely support candidate selection."}

    last_history_id = ReviewHistory.objects.filter(notice=notice).order_by("-pk").values_list("pk", flat=True).first()
    digest = calculate_payload_hash({
        "notice_id": notice.pk,
        "status": notice.status,
        "notice_updated_at": notice.updated_at.isoformat(),
        "evidence_id": evidence.pk,
        "evidence_hash": evidence.payload_hash,
        "entities": entities,
        "last_history_id": last_history_id,
        "options": options,
    })
    return notice, rows, {
        "digest": digest,
        "evidence_id": evidence.pk,
        "evidence_hash": evidence.payload_hash,
        "candidates": options,
        "can_edit": bool(options),
        "message": "" if options else "No supported, unsaved OCR candidates are available.",
    }


@transaction.atomic
def candidate_review_snapshot(*, notice_id, reviewer):
    _authorize(reviewer)
    return _state(notice_id)[2]


@transaction.atomic
def save_candidate_selection(*, notice_id, reviewer, expected_digest, selections, reason, confirm):
    _authorize(reviewer)
    if confirm is not True or not isinstance(reason, str) or not reason.strip() or len(reason) > 5000:
        raise ValidationError("A source-evidence acknowledgement and review reason are required.")
    if not isinstance(selections, list) or not 1 <= len(selections) <= 200:
        raise ValidationError("Select at least one candidate.")

    notice, rows, snapshot = _state(notice_id)
    if not snapshot["can_edit"] or not snapshot["digest"] or expected_digest != snapshot["digest"]:
        raise CandidateReviewConflict("The evidence or notice changed. Reload before selecting candidates.")

    offered = {item["key"]: item for item in snapshot["candidates"]}
    existing = {row.pk: row for row in rows}
    seen = set()
    replacements = set()
    actions = []
    for selection in selections:
        if not isinstance(selection, dict):
            raise ValidationError("Invalid candidate selection.")
        key = selection.get("candidate_key")
        replacement = selection.get("replace_entity_id")
        if not isinstance(key, str) or key not in offered or key in seen:
            raise ValidationError("Candidate is not available or was selected twice.")
        seen.add(key)
        candidate = offered[key]
        if replacement is None:
            if not candidate["allow_add"]:
                raise ValidationError("Choose the source-confirmed entity to correct.")
        elif (
            type(replacement) is not int
            or replacement not in candidate["replacement_ids"]
            or replacement in replacements
        ):
            raise ValidationError("Invalid or repeated replacement entity.")
        else:
            replacements.add(replacement)
        actions.append((candidate, replacement))

    changes = []
    for candidate, replacement in actions:
        if replacement is not None:
            old = existing[replacement]
            previous_value = old.value
            entity = correct_notice_entity(
                notice_id=notice.pk,
                entity_id=old.pk,
                reviewer=reviewer,
                expected_value=previous_value,
                new_value=candidate["value"],
                reason=reason.strip(),
            )
            operation = "CORRECTED_EXISTING"
        else:
            entity = NoticeEntity.objects.create(
                notice=notice,
                entity_type=candidate["entity_type"],
                value=candidate["value"],
                source_text=candidate["source_text"],
                confidence=Notice.Confidence.LOW,
            )
            previous_value = None
            operation = "ADDED_UNVERIFIED"
        changes.append({
            "entity_id": entity.pk,
            "entity_type": entity.entity_type,
            "operation": operation,
            "previous_value": previous_value,
            "value": entity.value,
            "context": candidate["context"],
            "evidence_id": snapshot["evidence_id"],
            "evidence_hash": snapshot["evidence_hash"],
        })

    ReviewHistory.objects.create(
        notice=notice,
        reviewed_by=reviewer,
        action=ReviewHistory.Action.CORRECTED,
        previous_status=notice.status,
        new_status=notice.status,
        comments=reason.strip(),
        changes={
            "operation": "OCR_CANDIDATE_SELECTION",
            "candidates": changes,
            "requires_property_verification": True,
            "verified": False,
            "eligible_for_alert": False,
        },
    )
    # Invalidate any approval form opened before these entity edits.
    Notice.objects.filter(pk=notice.pk).update(updated_at=timezone.now())
    return {"saved": len(changes), "requires_property_verification": True, "automatic_alert_allowed": False}
