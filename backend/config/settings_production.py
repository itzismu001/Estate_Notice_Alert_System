import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from celery.schedules import crontab

from .settings import *


# Production security requirements.
if DEBUG:
    raise ImproperlyConfigured(
        "DEBUG must be disabled."
    )

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("REPLACE_"):
    raise ImproperlyConfigured(
        "Configure a secure production secret key."
    )

if not ALLOWED_HOSTS or any(
    host.startswith(".") or "*" in host
    for host in ALLOWED_HOSTS
):
    raise ImproperlyConfigured(
        "Exact production hosts are required."
    )

if not all([
    SECURE_SSL_REDIRECT,
    SESSION_COOKIE_SECURE,
    CSRF_COOKIE_SECURE,
]):
    raise ImproperlyConfigured(
        "Production HTTPS security is required."
    )


# Persistent storage.
MEDIA_ROOT = Path(os.getenv(
    "ESTATEGUARD_MEDIA_ROOT",
    "/var/lib/estateguard/media",
))

STATIC_ROOT = Path(os.getenv(
    "ESTATEGUARD_STATIC_ROOT",
    "/var/lib/estateguard/static",
))

STATIC_URL = "/static/"

if not MEDIA_ROOT.is_absolute() or not STATIC_ROOT.is_absolute():
    raise ImproperlyConfigured(
        "Absolute storage paths are required."
    )

if (
    MEDIA_ROOT.resolve().is_relative_to(STATIC_ROOT.resolve())
    or STATIC_ROOT.resolve().is_relative_to(MEDIA_ROOT.resolve())
):
    raise ImproperlyConfigured(
        "Static and private media storage must be separate."
    )


# Prevent accidental use of development databases.
if DATABASES["default"]["NAME"] in {
    "estate_notice_db",
    "estate_notice_phase1_monitoring",
    "test_estate_notice_phase1_monitoring",
}:
    raise ImproperlyConfigured(
        "Use a dedicated deployment database."
    )


# Phase 1 notification safety.
if WHATSAPP_DELIVERY_ENABLED:
    raise ImproperlyConfigured(
        "Real WhatsApp delivery is prohibited in Phase 1."
    )

WHATSAPP_DELIVERY_ENABLED = False
WHATSAPP_USE_MOCK_PROVIDER = False
WHATSAPP_ACCESS_TOKEN = ""
WHATSAPP_PHONE_NUMBER_ID = ""
WHATSAPP_APP_SECRET = ""
WHATSAPP_WEBHOOK_VERIFY_TOKEN = ""

COMPANY_CONTACT_MOCK_ENABLED = False
COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED = False
MONITORING_AUTOMATIC_RECOVERY_ENABLED = False

MONITORING_TIMEOUT_HOURS = 6

MONITORING_REEVALUATION_ENABLED = env_bool(
    "MONITORING_REEVALUATION_ENABLED", False
)

COMPANY_RECIPIENT_MAINTENANCE_ENABLED = env_bool(
    "COMPANY_RECIPIENT_MAINTENANCE_ENABLED", False
)


# Dedicated deployment queue.
CELERY_TASK_DEFAULT_QUEUE = "estateguard"
CELERY_TASK_DEFAULT_EXCHANGE = "estateguard"
CELERY_TASK_DEFAULT_ROUTING_KEY = "estateguard"

CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_ENABLE_UTC = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True


# Scheduling requires explicit activation.
CELERY_BEAT_SCHEDULE = {}

if env_bool("ESTATEGUARD_SCHEDULER_ENABLED", False):

    schedules = [
        (
            "monitoring-runs",
            "monitoring.execute_scheduled_monitoring",
            "*", 55,
        ),
        (
            "newspaper-collection",
            "collection.run_configured_scheduled_collections",
            "*", 55,
        ),
        (
            "recovery-preview",
            "monitoring.coordinate_recovery",
            "*/5", 240,
        ),
        (
            "validate-alerts",
            "monitoring.validate_active_alerts",
            "*/10", 540,
        ),
    ]

    if MONITORING_REEVALUATION_ENABLED:
        schedules.append((
            "monitoring-reevaluation",
            "monitoring.execute_periodic_reevaluation",
            "*/5", 240,
        ))

    if COMPANY_RECIPIENT_MAINTENANCE_ENABLED:
        schedules.append((
            "recipient-maintenance",
            "notifications.execute_recipient_maintenance",
            "*/5", 240,
        ))

    for name, task, minute, expires in schedules:
        CELERY_BEAT_SCHEDULE[name] = {
            "task": task,
            "schedule": crontab(minute=minute),
            "options": {
                "queue": "estateguard",
                "expires": expires,
            },
        }
