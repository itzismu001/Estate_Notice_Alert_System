from django.db import transaction
from django.utils import timezone

from monitoring.models import AlertValidationState
from monitoring.services.alert_validation import (
    validate_active_alerts,
)


@transaction.atomic
def execute_periodic_alert_validation(*, limit=100):

    if not 1 <= limit <= 500:
        raise ValueError("Invalid alert validation batch size.")

    state, _ = AlertValidationState.objects.get_or_create(
        key="company-alerts"
    )

    state = (
        AlertValidationState.objects
        .select_for_update(skip_locked=True)
        .filter(pk=state.pk)
        .first()
    )

    if state is None:
        return {
            "status": "SKIPPED_BUSY",
            "external_delivery": False,
        }

    report = validate_active_alerts(
        limit=limit,
        after_id=state.cursor,
    )

    if report["has_more"]:
        state.cursor = report["next_cursor"]
    else:
        state.cursor = 0
        state.completed_cycles += 1

    report["saved_cursor"] = state.cursor
    report["completed_cycles"] = state.completed_cycles
    report["external_delivery"] = False

    state.last_report = report
    state.last_checked_at = timezone.now()

    state.save(update_fields=[
        "cursor",
        "completed_cycles",
        "last_report",
        "last_checked_at",
        "updated_at",
    ])

    return report
