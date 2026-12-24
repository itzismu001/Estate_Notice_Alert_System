from .settings_phase1_monitoring import *
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    "phase1-create-monitoring-runs": {
        "task": "monitoring.run_due_monitoring_schedules",
        "schedule": crontab(minute="*"),
        "options": {
            "queue": "estate_phase1_monitoring",
            "expires": 55,
        },
    },
}

CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_ENABLE_UTC = True
