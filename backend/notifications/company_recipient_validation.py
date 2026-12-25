"""Revalidate stored recipient consent without sending messages."""

from django.db import transaction

from companies.services.contact_consent import (
    revalidate_recipient,
)

from monitoring.models import CompanyAlert
from monitoring.services.alerts import generate_company_alert
from django.core.exceptions import ValidationError

from notifications.models import (
    CompanyAlertDelivery,
    CompanyAlertDeliveryHistory,
)


Delivery = CompanyAlertDelivery

SNAPSHOT_FIELDS = {
    "company_id",
    "contact_id",
    "consent_id",
    "consent_revision",
    "channel",
    "recipient_key",
    "recipient_address",
}


@transaction.atomic
def validate_pending_recipient(delivery_id):

    reference = Delivery.objects.select_related(
        "alert"
    ).get(pk=delivery_id)

    try:
        result = generate_company_alert(reference.alert.match_id)
        alert_valid = result["alert_id"] == reference.alert_id
    except ValidationError:
        alert_valid = False

    alert = CompanyAlert.objects.select_for_update().get(
        pk=reference.alert_id
    )

    snapshot = reference.recipient_snapshot

    eligible = (
        alert_valid
        and alert.status == CompanyAlert.Status.ACTIVE
        and isinstance(snapshot, dict)
        and set(snapshot) == SNAPSHOT_FIELDS
        and snapshot["company_id"] == alert.company_id
        and snapshot["channel"] == reference.channel
        and snapshot["recipient_key"] == reference.recipient_key
        and snapshot["recipient_address"]
        == reference.recipient_address
        and revalidate_recipient(**snapshot)
    )

    delivery = Delivery.objects.select_for_update().get(
        pk=delivery_id
    )

    if delivery.status not in [
        Delivery.Status.PENDING,
        Delivery.Status.RETRY_WAIT,
    ]:
        return False

    if not delivery.recipient_key.startswith("CONTACT:"):
        return False

    eligible = (
        eligible
        and delivery.alert_id == alert.pk
        and delivery.recipient_snapshot == snapshot
        and delivery.channel == reference.channel
        and delivery.recipient_key == reference.recipient_key
        and delivery.recipient_address == reference.recipient_address
        and delivery.message_snapshot == alert.message
    )

    if eligible:
        return True

    previous = delivery.status

    delivery.status = Delivery.Status.CANCELLED
    delivery.next_retry_at = None
    delivery.error_message = (
        "Recipient consent or alert snapshot is no longer valid."
    )

    delivery.save(update_fields=[
        "status",
        "next_retry_at",
        "error_message",
        "updated_at",
    ])

    CompanyAlertDeliveryHistory.objects.create(
        delivery=delivery,
        action="RECIPIENT_INVALIDATED",
        previous_status=previous,
        new_status=delivery.status,
        remarks=delivery.error_message,
    )

    return False
