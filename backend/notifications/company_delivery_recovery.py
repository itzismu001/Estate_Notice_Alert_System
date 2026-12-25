"""Conservative recovery for persistent company deliveries."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from notifications.models import CompanyAlertDelivery

from notifications.company_delivery_execution import (
    record_transition,
)


@transaction.atomic
def record_delivery_failure(
    delivery_id,
    *,
    expected_attempt,
    definitely_not_sent=False,
):
    delivery = (
        CompanyAlertDelivery.objects
        .select_for_update()
        .get(pk=delivery_id)
    )

    if (
        delivery.status != "SUBMITTING"
        or delivery.attempt_count != expected_attempt
    ):
        return delivery.status

    delivery.next_retry_at = None

    if not definitely_not_sent:
        delivery.error_message = (
            "Provider outcome unknown. Manual review required."
        )

        record_transition(
            delivery, "UNKNOWN", "OUTCOME_UNKNOWN"
        )

    elif delivery.attempt_count >= delivery.max_attempts:
        delivery.error_message = "Delivery retry limit reached"

        record_transition(
            delivery, "FAILED", "RETRY_EXHAUSTED"
        )

    else:
        delay = min(
            30 * 2 ** max(delivery.attempt_count - 1, 0),
            900,
        )

        delivery.next_retry_at = (
            timezone.now() + timedelta(seconds=delay)
        )

        delivery.error_message = (
            "Confirmed unsuccessful submission"
        )

        record_transition(
            delivery, "RETRY_WAIT", "RETRY_SCHEDULED"
        )

    return delivery.status


def recover_company_deliveries(*, apply=False, limit=100):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Limit must be between 1 and 1000")

    cutoff = timezone.now() - timedelta(minutes=5)

    interrupted = list(
        CompanyAlertDelivery.objects.filter(
            status="SUBMITTING",
            updated_at__lte=cutoff,
        ).order_by("updated_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )

    recovered = 0

    if apply:
        for delivery_id in interrupted:
            with transaction.atomic():
                delivery = (
                    CompanyAlertDelivery.objects
                    .select_for_update()
                    .get(pk=delivery_id)
                )

                if (
                    delivery.status != "SUBMITTING"
                    or delivery.updated_at > cutoff
                ):
                    continue

                delivery.next_retry_at = None
                delivery.error_message = (
                    "Interrupted submission. "
                    "Provider outcome unknown."
                )

                record_transition(
                    delivery,
                    "UNKNOWN",
                    "INTERRUPTED_SUBMISSION",
                    "Automatic resubmission prohibited.",
                )

                recovered += 1

    return {
        "dry_run": not apply,
        "selected": len(interrupted),
        "recovered": recovered,
        "delivery_ids": interrupted,
        "automatic_resubmission": False,
    }
