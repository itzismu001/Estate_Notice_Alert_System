from django.core.exceptions import ValidationError
from django.db import transaction

from monitoring.models import CompanyAlert, AlertHistory
from monitoring.services.alerts import generate_company_alert


@transaction.atomic
def validate_company_alert(alert_id):
    alert = CompanyAlert.objects.get(pk=alert_id)

    if alert.status != "ACTIVE":
        return False

    try:
        generate_company_alert(alert.match_id)

    except ValidationError as exc:
        alert = CompanyAlert.objects.select_for_update().get(
            pk=alert_id
        )

        if alert.status == "ACTIVE":
            from notifications.models import (
                CompanyAlertDelivery,
                CompanyAlertDeliveryHistory,
            )

            deliveries = (
                CompanyAlertDelivery.objects
                .select_for_update()
                .filter(
                    alert=alert,
                    status__in=[
                        "WAITING_CONTACT",
                        "PENDING",
                        "RETRY_WAIT",
                    ],
                )
            )

            for delivery in deliveries:
                previous = delivery.status
                delivery.status = "CANCELLED"
                delivery.next_retry_at = None
                delivery.error_message = "Source alert withdrawn"

                delivery.save(update_fields=[
                    "status",
                    "next_retry_at",
                    "error_message",
                    "updated_at",
                ])

                CompanyAlertDeliveryHistory.objects.create(
                    delivery=delivery,
                    action="CANCELLED",
                    previous_status=previous,
                    new_status="CANCELLED",
                    remarks="Source alert withdrawn",
                )

            alert.status = "WITHDRAWN"
            alert.save(
                update_fields=["status", "updated_at"]
            )

            AlertHistory.objects.create(
                alert=alert,
                action="WITHDRAWN",
                remarks=(
                    "Alert withdrawn: "
                    + "; ".join(exc.messages)
                ),
            )

        return False

    return True


def validate_active_alerts(*, limit=None, after_id=0):
    if limit is not None and not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500.")

    if after_id < 0:
        raise ValueError("Invalid alert cursor.")

    queryset = CompanyAlert.objects.filter(
        status="ACTIVE",
        pk__gt=after_id,
    ).order_by("pk").values_list("pk", flat=True)

    if limit is not None:
        queryset = queryset[:limit]

    checked = 0
    valid = 0
    withdrawn = 0
    errors = []
    last_id = after_id

    for alert_id in queryset.iterator(chunk_size=100):
        checked += 1
        last_id = alert_id

        try:
            from django.db import transaction

            with transaction.atomic():
                is_valid = validate_company_alert(alert_id)

            if is_valid:
                valid += 1
            else:
                withdrawn += 1

        except Exception as exc:
            errors.append({
                "alert_id": alert_id,
                "error": type(exc).__name__,
            })

    has_more = CompanyAlert.objects.filter(
        status="ACTIVE",
        pk__gt=last_id,
    ).exists()

    return {
        "status": "PARTIAL" if errors else "COMPLETED",
        "checked": checked,
        "valid": valid,
        "withdrawn": withdrawn,
        "failed": len(errors),
        "errors": errors,
        "has_more": has_more,
        "next_cursor": last_id if has_more else None,
    }
