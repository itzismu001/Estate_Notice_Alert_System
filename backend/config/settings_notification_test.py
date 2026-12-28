"""Isolated EstateGuard notification testing environment."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *


EXPECTED_DATABASE = "estate_notice_notification_test"

if DATABASES["default"]["NAME"] != EXPECTED_DATABASE:
    raise ImproperlyConfigured(
        "Notification testing requires the isolated test database."
    )

DATABASES["default"]["TEST"] = {
    "NAME": "test_estate_notice_notification_test"
}

DEBUG = False

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

MEDIA_ROOT = (
    Path.home()
    / ".local/share/estate-notification-test/media"
)

CELERY_BROKER_URL = "redis://127.0.0.1:6391/0"
CELERY_RESULT_BACKEND = "redis://127.0.0.1:6391/1"

CELERY_TASK_DEFAULT_QUEUE = "estate_notification_test"
CELERY_TASK_ROUTES = {}
CELERY_BEAT_SCHEDULE = {}

CELERY_WORKER_PREFETCH_MULTIPLIER = 1

# Legacy notification providers remain disabled.
WHATSAPP_DELIVERY_ENABLED = False
WHATSAPP_USE_MOCK_PROVIDER = False

WHATSAPP_ACCESS_TOKEN = ""
WHATSAPP_PHONE_NUMBER_ID = ""
WHATSAPP_APP_SECRET = ""
WHATSAPP_WEBHOOK_VERIFY_TOKEN = ""

EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"

# Existing automation remains disabled.
MONITORING_AUTOMATIC_RECOVERY_ENABLED = False
MONITORING_REEVALUATION_ENABLED = False
COMPANY_RECIPIENT_MAINTENANCE_ENABLED = False
COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED = False
COMPANY_CONTACT_MOCK_ENABLED = False

# New test-only providers: disabled until explicitly implemented.
COMPANY_TEST_NOTIFICATION_ENABLED = os.getenv("COMPANY_TEST_NOTIFICATION_ENABLED", "false").lower() == "true"
COMPANY_TEST_WHATSAPP_ENABLED = os.getenv("COMPANY_TEST_WHATSAPP_ENABLED", "false").lower() == "true"
COMPANY_TEST_EMAIL_ENABLED = os.getenv("COMPANY_TEST_EMAIL_ENABLED", "false").lower() == "true"
COMPANY_TEST_NOTIFICATION_AUTOMATION_ENABLED = os.getenv("COMPANY_TEST_NOTIFICATION_AUTOMATION_ENABLED", "false").lower() == "true"

COMPANY_TEST_WHATSAPP_RECIPIENTS = tuple(
    value.strip()
    for value in os.getenv("COMPANY_TEST_WHATSAPP_RECIPIENTS", "").split(",")
    if value.strip()
)
COMPANY_TEST_EMAIL_RECIPIENTS = tuple(
    value.strip()
    for value in os.getenv("COMPANY_TEST_EMAIL_RECIPIENTS", "").split(",")
    if value.strip()
)
COMPANY_TEST_ALERT_IDS = tuple(
    int(value.strip())
    for value in os.getenv(
        "COMPANY_TEST_ALERT_IDS", ""
    ).split(",")
    if value.strip()
)

COMPANY_TEST_META_ACCESS_TOKEN = os.getenv("COMPANY_TEST_META_ACCESS_TOKEN", "")
COMPANY_TEST_META_PHONE_NUMBER_ID = os.getenv("COMPANY_TEST_META_PHONE_NUMBER_ID", "")
COMPANY_TEST_META_APP_SECRET = os.getenv("COMPANY_TEST_META_APP_SECRET", "")
COMPANY_TEST_META_WEBHOOK_VERIFY_TOKEN = os.getenv("COMPANY_TEST_META_WEBHOOK_VERIFY_TOKEN", "")

COMPANY_TEST_RESEND_API_KEY = os.getenv("COMPANY_TEST_RESEND_API_KEY", "")
COMPANY_TEST_RESEND_WEBHOOK_SECRET = os.getenv("COMPANY_TEST_RESEND_WEBHOOK_SECRET", "")

COMPANY_TEST_META_API_VERSION = os.getenv(
    "COMPANY_TEST_META_API_VERSION", ""
)

COMPANY_TEST_META_TEMPLATE_NAME = os.getenv(
    "COMPANY_TEST_META_TEMPLATE_NAME", ""
)

COMPANY_TEST_META_TEMPLATE_LANGUAGE = os.getenv(
    "COMPANY_TEST_META_TEMPLATE_LANGUAGE", "en_US"
)

COMPANY_TEST_RESEND_FROM_EMAIL = os.getenv(
    "COMPANY_TEST_RESEND_FROM_EMAIL", ""
)

# Independent inbound webhook controls.
COMPANY_TEST_EMAIL_WEBHOOK_ENABLED = (
    os.getenv("COMPANY_TEST_EMAIL_WEBHOOK_ENABLED", "false").lower()
    == "true"
)

COMPANY_TEST_WHATSAPP_WEBHOOK_ENABLED = (
    os.getenv("COMPANY_TEST_WHATSAPP_WEBHOOK_ENABLED", "false").lower()
    == "true"
)
