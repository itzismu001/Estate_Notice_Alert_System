from datetime import timedelta

from django.utils import timezone

from monitoring.models import MonitoringRun
from monitoring.services.stale_recovery import recover_stale_run


def recover_monitoring_run(run_id):
    run = MonitoringRun.objects.filter(pk=run_id).first()

    if run is None or run.status != "RUNNING":
        return {
            "status": "BLOCKED",
            "reason": "Only active runs can be recovered",
        }

    outcome = recover_stale_run(
        run_id,
        cutoff=timezone.now() - timedelta(minutes=30),
        apply=True,
    )

    if outcome["status"] in ("BUSY", "SKIPPED"):
        return outcome

    return {
        "run_id": run_id,
        "status": "READY",
        "recovered_results": outcome["recovered"],
        "pending_results": run.results.filter(
            status__in=["PENDING", "MATCHING_PENDING"]
        ).count(),
        "automatic_alert_allowed": False,
    }
