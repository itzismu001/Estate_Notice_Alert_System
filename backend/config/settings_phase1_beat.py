from .settings_phase1_monitoring import *
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    "phase1-create-monitoring-runs": {
        "task": "monitoring.execute_scheduled_monitoring",
        "schedule": crontab(minute="*"),
        "options": {
            "queue": "estate_phase1_monitoring",
            "expires": 55,
        },
    },
}

CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_ENABLE_UTC = True


CELERY_BEAT_SCHEDULE["phase1-recovery-preview"] = {
    "task": "monitoring.coordinate_recovery",
    "schedule": crontab(minute="*/5"),
    "options": {
        "queue": "estate_phase1_monitoring",
        "expires": 240,
    },
}


CELERY_BEAT_SCHEDULE["phase1-newspaper-collection"] = {
    "task": "collection.run_configured_scheduled_collections",
    "schedule": crontab(minute="*"),
    "options": {
        "queue": "estate_phase1_monitoring",
        "expires": 55,
    },
}


CELERY_BEAT_SCHEDULE["phase1-validate-alerts"] = {
    "task": "monitoring.validate_active_alerts",
    "schedule": crontab(minute="*/10"),
    "options": {
        "queue": "estate_phase1_monitoring",
        "expires": 540,
    },
}


CELERY_BEAT_SCHEDULE["phase1-monitoring-reevaluation"] = {
    "task": "monitoring.execute_periodic_reevaluation",
    "schedule": crontab(minute="*/5"),
    "options": {
        "queue": "estate_phase1_monitoring",
        "expires": 240,
    },
}


CELERY_BEAT_SCHEDULE["phase1-mock-delivery-retries"] = {
    "task": "notifications.execute_due_mock_deliveries",
    "schedule": crontab(minute="*"),
    "options": {
        "queue": "estate_phase1_monitoring",
        "expires": 55,
    },
}


CELERY_BEAT_SCHEDULE["phase1-recipient-maintenance"] = {
    "task": "notifications.execute_recipient_maintenance",
    "schedule": crontab(minute="*/5"),
    "options": {
        "queue": "estate_phase1_monitoring",
        "expires": 240,
    },
}
