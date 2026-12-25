"""Reconcile pending contact deliveries without external sending."""

from django.utils import timezone
from notifications.models import CompanyAlertDelivery
from notifications.company_recipient_validation import (
    validate_pending_recipient,
)


def reconcile_pending_recipients(*, limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    ids = list(
        CompanyAlertDelivery.objects.filter(
            recipient_key__startswith="CONTACT:",
            status__in=["PENDING", "RETRY_WAIT"],
        ).order_by(
            "updated_at", "pk"
        ).values_list("pk", flat=True)[:limit]
    )

    valid = 0
    cancelled = 0
    errors = []

    for delivery_id in ids:

        try:
            eligible = validate_pending_recipient(delivery_id)

            if eligible:
                valid += 1

                CompanyAlertDelivery.objects.filter(
                    pk=delivery_id,
                    status__in=["PENDING", "RETRY_WAIT"],
                ).update(
                    updated_at=timezone.now()
                )

            elif CompanyAlertDelivery.objects.filter(
                pk=delivery_id,
                status="CANCELLED",
            ).exists():
                cancelled += 1

        except Exception as exc:
            errors.append({
                "delivery_id": delivery_id,
                "error": type(exc).__name__,
            })

    return {
        "status": "PARTIAL" if errors else "COMPLETED",
        "checked": len(ids),
        "valid": valid,
        "cancelled": cancelled,
        "errors": errors,
        "external_delivery": False,
    }
