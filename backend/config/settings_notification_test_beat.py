"""Optional scheduler for controlled notification testing."""

from .settings_notification_test import *

from datetime import timedelta

CELERY_BEAT_SCHEDULE = {}

if (
    COMPANY_TEST_NOTIFICATION_ENABLED
    and COMPANY_TEST_NOTIFICATION_AUTOMATION_ENABLED
):
    CELERY_BEAT_SCHEDULE = {
        "company-test-notifications": {
            "task": "notifications.execute_due_test_deliveries",
            "schedule": timedelta(minutes=1),
            "options": {
                "queue": "estate_notification_test",
                "expires": 55,
            },
        },
    }
