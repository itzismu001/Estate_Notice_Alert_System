from django.db import transaction
from django.utils import timezone

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
    MonitoringResult,
)

from monitoring.services.coverage import (
    initialize_expected_sources,
    refresh_run_document_coverage,
    calculate_run_coverage,
)

from monitoring.services.eligibility import (
    initialize_property_results,
    is_property_still_eligible,
)

from monitoring.services.notice_selection import (
    get_monitorable_notices,
)


@transaction.atomic
def create_monitoring_run(schedule_id, monitoring_date):
    """
    Create or retrieve a daily monitoring run.
    """

    schedule = (
        MonitoringSchedule.objects
        .select_for_update()
        .get(pk=schedule_id)
    )

    if not schedule.is_enabled:
        raise ValueError(
            "Monitoring schedule is disabled."
        )

    run, created = MonitoringRun.objects.get_or_create(
        schedule=schedule,
        monitoring_date=monitoring_date,
        defaults={
            "status": MonitoringRun.Status.PENDING,
        },
    )

    return run, created


@transaction.atomic
def prepare_monitoring_run(run_id):
    """
    Prepare newspaper coverage and property results.

    This stage does not execute the matching algorithm
    or generate company alerts.
    """

    run = (
        MonitoringRun.objects
        .select_for_update()
        .get(pk=run_id)
    )

    if run.status not in [
        MonitoringRun.Status.PENDING,
        MonitoringRun.Status.RUNNING,
    ]:
        raise ValueError(
            "Cannot prepare a finished monitoring run."
        )

    run.status = MonitoringRun.Status.RUNNING

    if run.started_at is None:
        run.started_at = timezone.now()

    run.save(
        update_fields=[
            "status",
            "started_at",
            "updated_at",
        ]
    )

    initialize_expected_sources(run.id)

    refresh_run_document_coverage(run.id)

    initialize_property_results(run.id)

    run.refresh_from_db()

    coverage = calculate_run_coverage(run)

    available_notices = get_monitorable_notices(
        run
    ).count()

    for result in run.results.all():

        if result.status not in [
            MonitoringResult.Status.PENDING,
            MonitoringResult.Status.MATCHING_PENDING,
        ]:
            continue

        result.coverage_status = coverage

        if not is_property_still_eligible(
            result.property_id
        ):

            result.status = (
                MonitoringResult.Status.SKIPPED
            )

            result.result_summary = (
                "Property is no longer eligible "
                "for monitoring."
            )

        else:

            result.status = (
                MonitoringResult.Status.MATCHING_PENDING
            )

            result.result_summary = (
                "Monitoring preparation completed. "
                "Matching has not been executed."
            )

        result.save(
            update_fields=[
                "status",
                "coverage_status",
                "result_summary",
                "updated_at",
            ]
        )

    return {
        "run_id": run.id,
        "status": run.status,
        "coverage": coverage,
        "expected_sources": run.expected_sources,
        "total_documents": run.total_documents,
        "completed_documents": run.completed_documents,
        "failed_documents": run.failed_documents,
        "total_properties": run.total_properties,
        "available_notices": available_notices,
        "matching_pending": run.results.filter(
            status=(
                MonitoringResult.Status.MATCHING_PENDING
            )
        ).count(),
        "skipped_properties": run.results.filter(
            status=MonitoringResult.Status.SKIPPED
        ).count(),
    }
