"""Persistent status updates for controlled test notifications."""

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from notifications.models import CompanyAlertDelivery
from notifications.company_delivery_execution import record_transition

Delivery = CompanyAlertDelivery


@transaction.atomic
def update_test_delivery_status(*, channel, message_id, event):

    if settings.SETTINGS_MODULE not in {
        "config.settings_notification_test",
        "config.settings_notification_webhook",
    }:
        return False

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        if cursor.fetchone()[0] != "estate_notice_notification_test":
            return False

    enabled = {
        "WHATSAPP": getattr(
            settings, "COMPANY_TEST_WHATSAPP_WEBHOOK_ENABLED", False
        ),
        "EMAIL": getattr(
            settings, "COMPANY_TEST_EMAIL_WEBHOOK_ENABLED", False
        ),
    }

    if not enabled.get(channel):
        return False

    if not isinstance(message_id, str) or not message_id:
        return False

    if event not in {"SENT", "DELIVERED", "FAILED"}:
        return False

    matches = list(
        Delivery.objects.select_for_update().filter(
            channel=channel,
            provider_message_id=message_id,
            alert_id__in=settings.COMPANY_TEST_ALERT_IDS,
            recipient_key__startswith="CONTACT:",
        )[:2]
    )

    if len(matches) != 1:
        return False

    delivery = matches[0]

    recipients = {
        "EMAIL": settings.COMPANY_TEST_EMAIL_RECIPIENTS,
        "WHATSAPP": settings.COMPANY_TEST_WHATSAPP_RECIPIENTS,
    }

    if delivery.recipient_address not in recipients.get(channel, ()):
        return False

    if not delivery.alert.company.name.startswith(
        "ESTATEGUARD-SYNTHETIC-"
    ):
        return False

    if not delivery.history.filter(
        action="TEST_PROVIDER_ACCEPTED"
    ).exists():
        return False

    if delivery.status == event:
        return True

    if delivery.status == "DELIVERED":
        return True

    if delivery.status not in {"SENT", "FAILED"}:
        return False

    if event == "SENT":
        return True

    if event == "DELIVERED":
        delivery.delivered_at = timezone.now()
        delivery.error_message = ""

    elif event == "FAILED":
        delivery.error_message = "Provider reported delivery failure."

    delivery.next_retry_at = None

    record_transition(
        delivery,
        event,
        "TEST_WEBHOOK_UPDATE",
        f"{channel} authenticated provider status: {event}",
    )

    return True
