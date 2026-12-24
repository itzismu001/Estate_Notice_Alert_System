from django.db import transaction

from monitoring.models import MonitoringRun


@transaction.atomic
def recover_monitoring_run(run_id):
    run = MonitoringRun.objects.select_for_update().get(
        pk=run_id
    )

    if run.status != "RUNNING":
        return {
            "status": "BLOCKED",
            "reason": "Only active runs can be recovered",
        }

    recovered = run.results.filter(
        status="RUNNING"
    ).update(
        status="MATCHING_PENDING",
        error_message="Interrupted execution recovered",
        processed_at=None,
    )

    pending = run.results.filter(
        status__in=["PENDING", "MATCHING_PENDING"]
    ).count()

    return {
        "run_id": run.pk,
        "status": "READY",
        "recovered_results": recovered,
        "pending_results": pending,
        "automatic_alert_allowed": False,
    }
