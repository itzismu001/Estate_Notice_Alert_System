from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from monitoring.models import MonitoringRun
from monitoring.services.coverage import (
    refresh_run_document_coverage,
    calculate_run_coverage,
)
from monitoring.services.finalization import finalize_monitoring_run


@transaction.atomic
def expire_monitoring_run(run_id):
    run = MonitoringRun.objects.select_for_update().get(pk=run_id)

    if run.status != "RUNNING" or not run.started_at:
        return {"status": "SKIPPED"}

    hours = getattr(settings, "MONITORING_TIMEOUT_HOURS", 6)

    now = timezone.now()

    if now < run.started_at + timedelta(hours=hours):
        return {"status": "WAITING"}

    refresh_run_document_coverage(run.pk)

    if calculate_run_coverage(run) == "COMPLETE":
        return {"status": "READY"}

    run.documents.filter(
        document__isnull=True,
        status="PENDING",
    ).update(
        status="UNAVAILABLE",
        error_message="Newspaper unavailable within monitoring deadline.",
        updated_at=now,
    )

    coverage = calculate_run_coverage(run)

    updated = run.results.filter(
        status__in=["PENDING", "MATCHING_PENDING", "RUNNING"]
    ).update(
        status="INCOMPLETE",
        coverage_status=coverage,
        result_summary=(
            "Monitoring deadline exceeded. Newspaper coverage "
            "is incomplete. This does not establish legal clearance."
        ),
        processed_at=now,
        updated_at=now,
    )

    run.error_message = "Monitoring deadline exceeded."
    run.save(update_fields=["error_message", "updated_at"])

    finalization = finalize_monitoring_run(run.pk)

    run.refresh_from_db()

    return {
        "status": run.status,
        "run_id": run.pk,
        "expired": True,
        "coverage": coverage,
        "incomplete_results": updated,
        "finalization": finalization,
        "automatic_alert_allowed": False,
    }
