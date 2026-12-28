"""Fail-closed safety checks for external notification testing."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection


def require_test_delivery(*, channel, recipient, alert_id):

    if (
        settings.SETTINGS_MODULE
        != "config.settings_notification_test"
        or connection.settings_dict["NAME"]
        != "estate_notice_notification_test"
    ):
        raise ValidationError(
            "External test delivery requires isolated settings."
        )

    if not settings.COMPANY_TEST_NOTIFICATION_ENABLED:
        raise ValidationError("Test notification delivery is disabled.")

    if settings.WHATSAPP_DELIVERY_ENABLED:
        raise ValidationError("Legacy delivery must remain disabled.")

    if alert_id not in settings.COMPANY_TEST_ALERT_IDS:
        raise ValidationError("Alert is not allowlisted.")

    if channel == "WHATSAPP":
        enabled = settings.COMPANY_TEST_WHATSAPP_ENABLED
        recipients = settings.COMPANY_TEST_WHATSAPP_RECIPIENTS

    elif channel == "EMAIL":
        enabled = settings.COMPANY_TEST_EMAIL_ENABLED
        recipients = settings.COMPANY_TEST_EMAIL_RECIPIENTS

    else:
        raise ValidationError("Unsupported channel.")

    if not enabled:
        raise ValidationError("Test channel is disabled.")

    if not recipient or recipient not in recipients:
        raise ValidationError("Recipient is not allowlisted.")
