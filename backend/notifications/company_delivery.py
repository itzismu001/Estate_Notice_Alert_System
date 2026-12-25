"""Persistent delivery queue for confirmed company alerts."""

from django.core.exceptions import ValidationError
from django.db import transaction

from monitoring.models import CompanyAlert
from monitoring.services.alerts import generate_company_alert

from notifications.models import (
    CompanyAlertDelivery,
    CompanyAlertDeliveryHistory,
)


@transaction.atomic
def queue_company_alert(
    alert_id,
    channel=CompanyAlertDelivery.Channel.WHATSAPP,
):
    if channel not in CompanyAlertDelivery.Channel.values:
        raise ValidationError("Unsupported delivery channel")

    reference = CompanyAlert.objects.get(pk=alert_id)

    # Recheck authoritative administrator confirmation.
    result = generate_company_alert(reference.match_id)

    if result["alert_id"] != alert_id:
        raise ValidationError("Alert identity mismatch")

    alert = CompanyAlert.objects.select_for_update().get(
        pk=alert_id
    )

    if alert.status != CompanyAlert.Status.ACTIVE:
        raise ValidationError("Alert is not active")

    delivery, created = (
        CompanyAlertDelivery.objects.get_or_create(
            alert=alert,
            channel=channel,
            recipient_key="UNASSIGNED",
            defaults={
                "message_snapshot": alert.message,
                "status": (
                    CompanyAlertDelivery.Status.WAITING_CONTACT
                ),
            },
        )
    )

    if created:
        CompanyAlertDeliveryHistory.objects.create(
            delivery=delivery,
            action="QUEUED",
            new_status=delivery.status,
            remarks=(
                "Administrator-confirmed alert queued. "
                "Verified company contact integration pending."
            ),
        )

    return {
        "delivery_id": delivery.pk,
        "alert_id": alert.pk,
        "status": delivery.status,
        "created": created,
        "external_delivery": False,
    }
