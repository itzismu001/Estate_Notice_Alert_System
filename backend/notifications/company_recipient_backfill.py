"""Resolve alerts awaiting eligible company contacts."""

from django.utils import timezone

from notifications.models import CompanyAlertDelivery
from notifications.company_recipient_resolution import (
    resolve_company_alert_recipients,
)


def resolve_waiting_recipients(*, limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    waiting = CompanyAlertDelivery.objects.filter(
        status="WAITING_CONTACT",
        recipient_key="UNASSIGNED",
        alert__status="ACTIVE",
    )

    rows = list(
        waiting.order_by(
            "updated_at", "pk"
        ).values_list("pk", "alert_id")[:limit]
    )

    created = 0
    errors = []
    processed = set()

    for delivery_id, alert_id in rows:

        try:
            if alert_id not in processed:

                result = resolve_company_alert_recipients(
                    alert_id
                )

                created += result["created"]
                processed.add(alert_id)

        except Exception as exc:
            errors.append({
                "alert_id": alert_id,
                "error": type(exc).__name__,
            })

        finally:
            waiting.filter(pk=delivery_id).update(
                updated_at=timezone.now()
            )

    return {
        "status": "PARTIAL" if errors else "COMPLETED",
        "checked": len(rows),
        "created": created,
        "errors": errors,
        "external_delivery": False,
    }
