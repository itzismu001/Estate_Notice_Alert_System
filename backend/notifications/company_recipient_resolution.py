"""Resolve administrator-confirmed alerts to consented contacts."""

from django.core.exceptions import ValidationError
from django.db import transaction

from companies.services.contact_consent import (
    get_eligible_recipients,
    revalidate_recipient,
)

from monitoring.models import CompanyAlert
from monitoring.services.alerts import generate_company_alert

from notifications.models import (
    CompanyAlertDelivery,
    CompanyAlertDeliveryHistory,
)


Delivery = CompanyAlertDelivery


@transaction.atomic
def resolve_company_alert_recipients(alert_id):

    reference = CompanyAlert.objects.get(pk=alert_id)

    result = generate_company_alert(reference.match_id)

    if result["alert_id"] != alert_id:
        raise ValidationError("Alert identity mismatch")

    alert = CompanyAlert.objects.select_for_update().get(
        pk=alert_id
    )

    if alert.status != CompanyAlert.Status.ACTIVE:
        raise ValidationError("Alert is not active")

    recipients = get_eligible_recipients(alert.company_id)

    created_ids = []
    existing_ids = []
    resolved_channels = set()

    for snapshot in recipients:

        if snapshot["company_id"] != alert.company_id:
            continue

        if not revalidate_recipient(**snapshot):
            continue

        delivery, created = Delivery.objects.get_or_create(
            alert=alert,
            channel=snapshot["channel"],
            recipient_key=snapshot["recipient_key"],
            defaults={
                "recipient_address": snapshot["recipient_address"],
                "recipient_snapshot": snapshot,
                "message_snapshot": alert.message,
                "status": Delivery.Status.PENDING,
            },
        )

        resolved_channels.add(snapshot["channel"])

        if created:

            CompanyAlertDeliveryHistory.objects.create(
                delivery=delivery,
                action="RECIPIENT_RESOLVED",
                new_status=delivery.status,
                remarks="Verified recipient snapshot recorded.",
            )

            created_ids.append(delivery.pk)

        else:
            existing_ids.append(delivery.pk)

    placeholders = Delivery.objects.select_for_update().filter(
        alert=alert,
        channel__in=resolved_channels,
        recipient_key="UNASSIGNED",
        status=Delivery.Status.WAITING_CONTACT,
    )

    for delivery in placeholders:

        delivery.status = Delivery.Status.CANCELLED

        delivery.save(update_fields=[
            "status",
            "updated_at",
        ])

        CompanyAlertDeliveryHistory.objects.create(
            delivery=delivery,
            action="RECIPIENT_RESOLVED",
            previous_status=Delivery.Status.WAITING_CONTACT,
            new_status=Delivery.Status.CANCELLED,
            remarks="Replaced by contact-specific delivery records.",
        )

    return {
        "alert_id": alert.pk,
        "created": len(created_ids),
        "existing": len(existing_ids),
        "created_ids": created_ids,
        "existing_ids": existing_ids,
        "external_delivery": False,
    }
