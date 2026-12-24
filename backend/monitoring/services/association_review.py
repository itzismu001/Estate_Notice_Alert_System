from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from notices.models import Notice, NoticeEntity

from monitoring.models import (
    NoticeAssociationReview,
    NoticeScheduleAssignment,
    NoticeAssociationHistory,
)

from monitoring.services.association_fingerprint import (
    build_notice_evidence_snapshot,
    calculate_evidence_fingerprint,
)


def require_association_permission(administrator):
    if not (
        administrator
        and administrator.is_authenticated
        and administrator.pk
    ):
        raise PermissionDenied(
            "Authentication required."
        )

    user = get_user_model().objects.filter(
        pk=administrator.pk,
        is_active=True,
        is_staff=True,
    ).first()

    if not user or not user.has_perm(
        "monitoring.verify_notice_associations"
    ):
        raise PermissionDenied(
            "Association verification permission required."
        )

    return user


def validate_assignments(entities, assignments):
    expected_ids = {entity.pk for entity in entities}

    if not expected_ids:
        raise ValidationError(
            "Notice contains no extracted entities."
        )

    if not isinstance(assignments, (list, tuple)):
        raise ValidationError(
            "Assignments must be a list of entity and schedule pairs."
        )

    validated = {}

    for item in assignments:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValidationError(
                "Invalid assignment format."
            )

        entity_id, schedule_key = item

        if type(entity_id) is not int:
            raise ValidationError(
                "Invalid entity ID."
            )

        if entity_id not in expected_ids:
            raise ValidationError(
                "Unknown or foreign notice entity."
            )

        if entity_id in validated:
            raise ValidationError(
                "Duplicate entity assignment."
            )

        if not isinstance(schedule_key, str):
            raise ValidationError(
                "Invalid schedule key."
            )

        schedule_key = schedule_key.strip()

        if not schedule_key or len(schedule_key) > 100:
            raise ValidationError(
                "Invalid schedule key length."
            )

        validated[entity_id] = schedule_key

    if set(validated) != expected_ids:
        raise ValidationError(
            "Every notice entity must be assigned."
        )

    return validated


@transaction.atomic
def approve_notice_associations(
    *,
    notice_id,
    assignments,
    administrator,
    expected_fingerprint,
    remarks="",
):
    administrator = require_association_permission(
        administrator
    )

    notice = Notice.objects.select_for_update().get(
        pk=notice_id
    )

    if notice.status != Notice.Status.APPROVED:
        raise ValidationError(
            "Notice must be approved before association verification."
        )

    entities = list(
        NoticeEntity.objects.select_for_update()
        .filter(notice_id=notice.pk)
        .order_by("pk")
    )

    validated = validate_assignments(
        entities,
        assignments,
    )

    snapshot = build_notice_evidence_snapshot(
        notice.pk
    )

    fingerprint = calculate_evidence_fingerprint(
        snapshot
    )

    if fingerprint != expected_fingerprint:
        raise ValidationError(
            "Notice evidence changed. Review it again."
        )

    snapshot["assignments"] = [
        {
            "entity_id": entity_id,
            "schedule_key": validated[entity_id],
        }
        for entity_id in sorted(validated)
    ]

    existing = (
        NoticeAssociationReview.objects
        .select_for_update()
        .filter(
            notice=notice,
            status=NoticeAssociationReview.Status.APPROVED,
        )
        .first()
    )

    if existing:
        if (
            existing.evidence_fingerprint == fingerprint
            and existing.evidence_snapshot == snapshot
            and dict(
                existing.assignments.values_list(
                    "entity_id_snapshot",
                    "schedule_key",
                )
            ) == validated
        ):
            return existing

        existing.status = (
            NoticeAssociationReview.Status.SUPERSEDED
        )

        existing.save(
            update_fields=["status", "updated_at"]
        )

        NoticeAssociationHistory.objects.create(
            review=existing,
            administrator=administrator,
            action="SUPERSEDED",
            previous_status="APPROVED",
            new_status="SUPERSEDED",
            remarks="Replaced by a new association review.",
            snapshot=existing.evidence_snapshot,
        )

    latest_version = (
        NoticeAssociationReview.objects
        .filter(notice=notice)
        .aggregate(latest=Max("version"))["latest"]
        or 0
    )

    review = NoticeAssociationReview.objects.create(
        notice=notice,
        version=latest_version + 1,
        status=NoticeAssociationReview.Status.APPROVED,
        evidence_fingerprint=fingerprint,
        evidence_snapshot=snapshot,
        reviewed_by=administrator,
        reviewed_at=timezone.now(),
        remarks=remarks,
    )

    for entity in entities:
        assignment = NoticeScheduleAssignment(
            review=review,
            entity=entity,
            entity_id_snapshot=entity.pk,
            schedule_key=validated[entity.pk],
            entity_type_snapshot=entity.entity_type,
            entity_value_snapshot=entity.value,
            confidence_snapshot=entity.confidence,
            source_text_snapshot=entity.source_text,
        )

        assignment.full_clean()
        assignment.save()

    NoticeAssociationHistory.objects.create(
        review=review,
        administrator=administrator,
        action="APPROVED",
        previous_status="",
        new_status="APPROVED",
        remarks=remarks,
        snapshot=snapshot,
    )

    return review
