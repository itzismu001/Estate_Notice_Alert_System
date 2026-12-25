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


def validate_active_alerts():
    alert_ids = list(
        CompanyAlert.objects.filter(
            status="ACTIVE"
        ).values_list("pk", flat=True)
    )

    valid = 0
    withdrawn = 0

    for alert_id in alert_ids:
        if validate_company_alert(alert_id):
            valid += 1
        else:
            withdrawn += 1

    return {
        "checked": len(alert_ids),
        "valid": valid,
        "withdrawn": withdrawn,
    }
