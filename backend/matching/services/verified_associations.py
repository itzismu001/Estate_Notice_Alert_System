"""Internal review and monitoring services. Do not accept reviewer IDs from clients."""
import hashlib
import json
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from matching.models import ScheduleAssociationReview as Review
from matching.services.evidence_association import AssociationRequired, group_property_evidence
from notices.models import Notice, NoticeEntity


def _authorize(user):
    if not (user.is_authenticated and user.is_active and user.is_staff
            and user.has_perm("matching.verify_schedule_associations")):
        raise PermissionDenied


def _state(notice_id):
    notice = Notice.objects.select_for_update().get(pk=notice_id)
    rows = list(NoticeEntity.objects.select_for_update().filter(
        notice=notice).order_by("pk"))
    data = [notice.pk, notice.status, notice.notice_text, notice.updated_at.isoformat(),
            [[e.pk, e.entity_type, e.value, e.source_text, e.confidence, e.updated_at.isoformat()]
             for e in rows]]
    if any(e.entity_type == "OWNER" for e in rows):
        data.append("owner-context-review-v1")
    digest = hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()
    last = Review.objects.filter(notice=notice).order_by("-pk").first()
    return notice, rows, digest, last


def _validate(notice, rows, links):
    if not isinstance(links, (list, tuple)):
        raise ValidationError("Expected a list of assignments.")
    for pair in links:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValidationError("Expected [entity_id, schedule_key].")
        pk, key = pair
        if (type(pk) is not int or not isinstance(key, str) or not 1 <= len(key) <= 64
                or key != key.strip() or not key.isprintable()):
            raise ValidationError("Invalid assignment.")
    try:
        group_property_evidence(notice.pk, rows, links)
    except AssociationRequired as exc:
        raise ValidationError(str(exc)) from exc
    return sorted([pk, key] for pk, key in links)


@transaction.atomic
def review_snapshot(*, notice_id, reviewer):
    _authorize(reviewer)
    notice, rows, digest, last = _state(notice_id)
    return {"notice": notice, "entities": rows, "digest": digest,
            "revision": last.pk if last else 0}


@transaction.atomic
def record_review(*, notice_id, reviewer, expected_digest, expected_revision,
                  decision, assignments, reason, reviewed_owner_ids=()):
    """Use the digest and revision shown to the reviewer. Never auto-submit hints."""
    _authorize(reviewer)
    notice, rows, digest, last = _state(notice_id)
    if expected_digest != digest or expected_revision != (last.pk if last else 0):
        raise ValidationError("Evidence or review changed. Reload and review again.")
    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError("A review reason is required.")
    if decision == "VERIFIED":
        if notice.status != "APPROVED":
            raise ValidationError("Notice must be approved.")
        links = _validate(notice, rows, assignments)

        owners = [
            e for e in rows
            if e.entity_type == "OWNER"
        ]

        if owners:

            if (
                not isinstance(reviewed_owner_ids, (list, tuple))
                or any(type(pk) is not int for pk in reviewed_owner_ids)
                or sorted(reviewed_owner_ids) != sorted(e.pk for e in owners)
            ):
                raise ValidationError(
                    "Check each owner reference against the source."
                )

            from .notice_entity_adapter import convert_identifier

            sections = dict(links)

            anchored = {
                sections[e.pk]
                for e in rows
                if convert_identifier(e)
            }

            if any(
                sections[e.pk] not in anchored
                or not any(c.isalpha() for c in e.value)
                for e in owners
            ):
                raise ValidationError(
                    "Each readable owner reference needs a schedule with an identifier."
                )

            reason = (
                "Owner references checked for schedule context only "
                + str(sorted(reviewed_owner_ids))
                + " | "
                + reason
            )
    elif decision == "REVOKED" and last and last.decision == "VERIFIED" and assignments == []:
        links = []
    else:
        raise ValidationError("Invalid review transition.")
    return Review.objects.create(notice=notice, reviewer=reviewer, decision=decision,
                                 evidence_digest=digest, assignments=links, reason=reason.strip())


def _current(notice, rows, digest, last):
    if (notice.status != "APPROVED" or not last or last.decision != "VERIFIED"
            or digest != last.evidence_digest):
        return []
    try:
        return [tuple(pair) for pair in _validate(notice, rows, last.assignments)]
    except ValidationError:
        return []


@transaction.atomic
def get_verified_associations(*, notice_id):
    """Internal preview. Use persist_verified_match for transactional writes."""
    return _current(*_state(notice_id))


@transaction.atomic
def persist_verified_match(*, property_id, notice_id):
    """Monitoring entry point. Caller must supply an authorized, eligible property."""
    from companies.models import Company
    from properties.models import Property
    from matching.services.match_persistence import persist_property_match

    # Same lock order as the existing match writer.
    prop = Property.objects.select_for_update().get(pk=property_id)
    Company.objects.select_for_update().get(pk=prop.company_id)
    state = _state(notice_id)
    links = _current(*state)
    if not links:
        return dict(status="MANUAL_REVIEW", match_id=None, automatic_alert_allowed=False,
                    reason="Current verified associations required")
    result = persist_property_match(property_id=property_id, notice_id=notice_id,
                                    verified_associations=links)
    if result["status"] == "CREATED":
        result["association_revision"] = state[-1].pk
    return result
