from django.conf import settings
from monitoring.models import MonitoringRun
from monitoring.services.scheduler import create_due_monitoring_runs
from monitoring.services.pipeline import run_monitoring_pipeline


def _execute_scheduled_monitoring():
    scheduling = create_due_monitoring_runs()

    run_ids = list(
        MonitoringRun.objects.filter(
            status__in=["PENDING", "RUNNING"]
        ).order_by(
            "monitoring_date", "pk"
        ).values_list("pk", flat=True)[
            :max(1, min(100, getattr(
                settings, "MONITORING_RUN_BATCH_SIZE", 10
            )))
        ]
    )

    outcomes = []
    errors = []

    for run_id in run_ids:
        try:
            outcomes.append(
                run_monitoring_pipeline(run_id)
            )

        except Exception as exc:
            errors.append({
                "run_id": run_id,
                "error": str(exc),
            })

    return {
        "scheduling": scheduling,
        "runs_checked": len(run_ids),
        "outcomes": outcomes,
        "errors": errors,
        "automatic_alert_allowed": False,
    }


def execute_scheduled_monitoring():
    from django.db import connection

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL required.")

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [817240121])
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {
            "status": "SKIPPED",
            "reason": "Monitoring already running",
            "automatic_alert_allowed": False,
        }

    try:
        return _execute_scheduled_monitoring()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [817240121])
