from monitoring.models import MonitoringRun
from monitoring.services.scheduler import create_due_monitoring_runs
from monitoring.services.pipeline import run_monitoring_pipeline


def execute_scheduled_monitoring():
    scheduling = create_due_monitoring_runs()

    run_ids = list(
        MonitoringRun.objects.filter(
            status__in=["PENDING", "RUNNING"]
        ).order_by(
            "monitoring_date", "pk"
        ).values_list("pk", flat=True)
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
