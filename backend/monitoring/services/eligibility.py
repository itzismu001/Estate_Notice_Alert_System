from django.db import transaction

from properties.services.access import (
    get_monitorable_properties,
)

from monitoring.models import (
    MonitoringRun,
    MonitoringResult,
)


def get_eligible_properties():
    """
    Reuse the central property eligibility service.
    """

    return get_monitorable_properties()


@transaction.atomic
def initialize_property_results(run_id):
    """
    Create monitoring results for eligible properties.

    Existing results must not be duplicated or reset.
    """

    run = (
        MonitoringRun.objects
        .select_for_update()
        .get(pk=run_id)
    )

    if run.status not in (
        MonitoringRun.Status.PENDING,
        MonitoringRun.Status.RUNNING,
    ):
        raise ValueError(
            "Cannot initialize a finished monitoring run."
        )

    if run.properties_initialized or run.results.exists():
        return run.results.all()

    properties = list(
        get_eligible_properties()
    )

    MonitoringResult.objects.bulk_create([
        MonitoringResult(
            monitoring_run=run,
            property=property,
            status=MonitoringResult.Status.PENDING,
            coverage_status=(
                MonitoringResult.Coverage.UNKNOWN
            ),
        )
        for property in properties
    ])

    run.total_properties = len(properties)
    run.properties_initialized = True
    run.properties_initialized = True

    run.save(
        update_fields=[
            "total_properties",
            "properties_initialized",
            "properties_initialized",
            "updated_at",
        ]
    )

    return run.results.all()


def is_property_still_eligible(property_id):
    """
    Recheck eligibility before matching.
    """

    return get_eligible_properties().filter(
        pk=property_id,
    ).exists()
