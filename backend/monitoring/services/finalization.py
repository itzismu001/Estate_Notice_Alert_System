from django.db import transaction
from django.utils import timezone

from monitoring.models import MonitoringRun
from monitoring.services.coverage import calculate_run_coverage


@transaction.atomic
def finalize_monitoring_run(run_id):
    run = MonitoringRun.objects.select_for_update().get(
        pk=run_id
    )

    if run.status != "RUNNING":
        return {
            "run_id": run.pk,
            "status": run.status,
        }

    results = run.results.all()

    pending = results.filter(
        status__in=[
            "PENDING",
            "RUNNING",
            "MATCHING_PENDING",
        ]
    ).count()

    run.total_properties = results.count()

    run.processed_properties = results.exclude(
        status__in=[
            "PENDING",
            "RUNNING",
            "MATCHING_PENDING",
        ]
    ).count()

    run.total_candidates = results.filter(
        matches__isnull=False
    ).values("matches").distinct().count()

    run.total_documents = run.documents.filter(
        document__isnull=False,
    ).count()

    run.completed_documents = run.documents.filter(
        status="COMPLETED"
    ).count()

    run.failed_documents = run.documents.filter(
        status="FAILED"
    ).count()

    coverage = calculate_run_coverage(run)

    if pending:
        run.save()

        return {
            "run_id": run.pk,
            "status": "RUNNING",
            "pending_results": pending,
        }

    incomplete = results.filter(
        status__in=["INCOMPLETE", "FAILED", "SKIPPED"]
    ).exists()

    if not run.sources_initialized or not run.properties_initialized:
        run.status = "FAILED"
        run.error_message = "Monitoring initialization incomplete"

    elif coverage == "UNAVAILABLE":
        run.status = "FAILED"
        run.error_message = "Newspaper coverage unavailable"

    elif (
        coverage != "COMPLETE"
        or incomplete
        or run.total_properties == 0
        or results.filter(status="CANDIDATES_FOUND").exists()
    ):
        run.status = "PARTIAL"
        run.error_message = "Monitoring coverage or evaluation incomplete"

    else:
        run.status = "COMPLETED"
        run.error_message = ""

    run.completed_at = timezone.now()
    run.save()

    return {
        "run_id": run.pk,
        "status": run.status,
        "coverage": coverage,
        "total_properties": run.total_properties,
        "processed_properties": run.processed_properties,
        "total_candidates": run.total_candidates,
        "automatic_alert_allowed": False,
    }
