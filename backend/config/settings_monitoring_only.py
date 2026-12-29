from .settings_phase1_monitoring import *
from celery.schedules import crontab


CELERY_TASK_DEFAULT_QUEUE = "estate_monitoring_only"
CELERY_TASK_DEFAULT_EXCHANGE = "estate_monitoring_only"
CELERY_TASK_DEFAULT_ROUTING_KEY = "estate_monitoring_only"

MONITORING_AUTOMATIC_RECOVERY_ENABLED = False
MONITORING_REEVALUATION_ENABLED = False

WHATSAPP_DELIVERY_ENABLED = False
COMPANY_CONTACT_MOCK_ENABLED = False
COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED = False
COMPANY_RECIPIENT_MAINTENANCE_ENABLED = False

COMPANY_EMAIL_DELIVERY_ENABLED = False
COMPANY_EMAIL_AUTOMATION_ENABLED = False
COMPANY_EMAIL_WEBHOOK_ENABLED = False

COMPANY_TEST_NOTIFICATION_ENABLED = False
COMPANY_TEST_EMAIL_ENABLED = False
COMPANY_TEST_WHATSAPP_ENABLED = False
COMPANY_TEST_NOTIFICATION_AUTOMATION_ENABLED = False


CELERY_BEAT_SCHEDULE = {
    "monitoring-only-schedules": {
        "task": "monitoring.execute_scheduled_monitoring",
        "schedule": crontab(minute="*"),
        "options": {
            "queue": "estate_monitoring_only",
            "expires": 55,
        },
    },
}

CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_ENABLE_UTC = True


# Bounded monitoring execution.
MONITORING_RUN_BATCH_SIZE = 10
MONITORING_RESULT_BATCH_SIZE = 50

# Recovery remains read-only until validation is completed.
MONITORING_STALE_RECOVERY_ENABLED = False
MONITORING_STALE_RESULT_MINUTES = 30

CELERY_BEAT_SCHEDULE["monitoring-only-recovery"] = {
    "task": "monitoring.recover_stale_results",
    "schedule": crontab(minute="*/5"),
    "options": {
        "queue": "estate_monitoring_only",
        "expires": 240,
    },
}


# Periodic internal alert validation.
MONITORING_ALERT_VALIDATION_ENABLED = False
MONITORING_ALERT_VALIDATION_BATCH_SIZE = 100

CELERY_BEAT_SCHEDULE["monitoring-only-alert-validation"] = {
    "task": "monitoring.validate_active_alerts",
    "schedule": crontab(minute="*/5"),
    "options": {
        "queue": "estate_monitoring_only",
        "expires": 240,
    },
}
