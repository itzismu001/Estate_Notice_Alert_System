from django.db import transaction

from notices.models import (
    Notice,
    NoticeEntity,
    ReviewHistory,
)


class EntityCorrectionConflict(Exception):
    pass


@transaction.atomic
def correct_notice_entity(
    *,
    notice_id,
    entity_id,
    reviewer,
    new_value,
    reason,
    expected_value,
):
    """
    Correct an extracted entity while preserving
    original OCR evidence and audit history.
    """

    if (
        not reviewer.is_authenticated
        or not reviewer.is_staff
        or not reviewer.is_active
    ):
        raise PermissionError(
            "Administrator access is required."
        )

    if not isinstance(new_value, str):
        raise ValueError("Entity value must be a string.")

    if not isinstance(reason, str):
        raise ValueError("Correction reason must be a string.")

    if not isinstance(expected_value, str):
        raise ValueError("Expected value must be a string.")

    new_value = new_value.strip()
    reason = reason.strip()

    if not new_value:
        raise ValueError("Entity value cannot be empty.")

    if len(new_value) > 2000:
        raise ValueError("Entity value is too long.")

    if not reason:
        raise ValueError("Correction reason is required.")

    if len(reason) > 5000:
        raise ValueError("Correction reason is too long.")

    notice = Notice.objects.select_for_update().get(
        pk=notice_id
    )

    if notice.status != Notice.Status.NEEDS_REVIEW:
        raise EntityCorrectionConflict(
            "Only notices awaiting review can be corrected."
        )

    entity = NoticeEntity.objects.select_for_update().get(
        pk=entity_id,
        notice=notice,
    )

    if entity.value != expected_value:
        raise EntityCorrectionConflict(
            "Entity has changed. Reload before correcting."
        )

    old_value = entity.value
    old_confidence = entity.confidence

    if old_value == new_value:
        raise ValueError("The corrected value is unchanged.")

    entity.value = new_value

    # A manual correction is not independent
    # verification of property ownership.
    entity.confidence = Notice.Confidence.LOW

    entity.save(
        update_fields=[
            "value",
            "confidence",
            "updated_at",
        ]
    )

    ReviewHistory.objects.create(
        notice=notice,
        reviewed_by=reviewer,
        action=ReviewHistory.Action.CORRECTED,
        previous_status=notice.status,
        new_status=notice.status,
        comments=reason,
        changes={
            "entity_id": entity.id,
            "entity_type": entity.entity_type,
            "previous_value": old_value,
            "new_value": new_value,
            "previous_confidence": old_confidence,
            "new_confidence": entity.confidence,
            "source_text_preserved": True,
            "requires_property_verification": True,
        },
    )

    return entity
