import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *

PHASE1_ROOT = (
    Path.home()
    / ".local"
    / "share"
    / "estate-phase1-monitoring"
)

MEDIA_ROOT = PHASE1_ROOT / "media"

CELERY_BROKER_URL = "redis://127.0.0.1:6390/0"

CELERY_RESULT_BACKEND = "redis://127.0.0.1:6390/1"

CELERY_TASK_DEFAULT_QUEUE = "estate_phase1_monitoring"

CELERY_TASK_DEFAULT_EXCHANGE = "estate_phase1_monitoring"

CELERY_TASK_DEFAULT_ROUTING_KEY = "estate_phase1_monitoring"

# Prevent accidental use of the original database.
if DATABASES["default"]["NAME"] != "estate_notice_phase1_monitoring":
    raise ImproperlyConfigured(
        "Phase 1 monitoring requires its isolated database."
    )

# Keep scheduled tasks disabled during initial validation.
CELERY_BEAT_SCHEDULE = {}

# Local development notification safety.
WHATSAPP_DELIVERY_ENABLED = False
WHATSAPP_USE_MOCK_PROVIDER = True

WHATSAPP_ACCESS_TOKEN = ""
WHATSAPP_PHONE_NUMBER_ID = ""

# Dedicated regression test database.
DATABASES["default"]["TEST"] = {
    "NAME": "test_estate_notice_phase1_monitoring",
}

# Local notification safety
WHATSAPP_DELIVERY_ENABLED = False
WHATSAPP_USE_MOCK_PROVIDER = True
WHATSAPP_ACCESS_TOKEN = ""
WHATSAPP_PHONE_NUMBER_ID = ""

DATABASES["default"]["TEST"] = {
    "NAME": "test_estate_notice_phase1_monitoring",
}

# Local HTTP development configuration.
# Production security settings remain unchanged.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False


# Recovery remains in preview mode until explicitly enabled.
MONITORING_AUTOMATIC_RECOVERY_ENABLED = False


MONITORING_TIMEOUT_HOURS = 6


MONITORING_REEVALUATION_ENABLED = False


COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED = False


COMPANY_RECIPIENT_MAINTENANCE_ENABLED = False


# Contact-specific simulation only.
COMPANY_CONTACT_MOCK_ENABLED = False
