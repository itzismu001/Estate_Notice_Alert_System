from celery import shared_task

from monitoring.services.scheduler import (
    create_due_monitoring_runs,
)

from monitoring.services.orchestration import (
    prepare_monitoring_run,
)


@shared_task(
    name="monitoring.run_due_monitoring_schedules"
)
def run_due_monitoring_schedules():

    """
    Create monitoring runs for due schedules.
    """

    return create_due_monitoring_runs()


@shared_task(
    name="monitoring.prepare_monitoring_run"
)
def prepare_monitoring_run_task(run_id):

    """
    Prepare newspaper coverage and property results.

    Matching execution will be integrated separately.
    """

    return prepare_monitoring_run(run_id)


from celery import shared_task


@shared_task(name="monitoring.execute_monitoring_run")
def execute_monitoring_run_task(run_id):
    from monitoring.services.pipeline import (
        run_monitoring_pipeline,
    )

    return run_monitoring_pipeline(run_id)


from monitoring.services.pipeline import run_monitoring_pipeline
from monitoring.services.automation import execute_scheduled_monitoring


@shared_task(name="monitoring.run_monitoring_pipeline")
def run_monitoring_pipeline_task(run_id):
    return run_monitoring_pipeline(run_id)


@shared_task(name="monitoring.execute_scheduled_monitoring")
def execute_scheduled_monitoring_task():
    return execute_scheduled_monitoring()




@shared_task(name="monitoring.validate_active_alerts")
def validate_active_alerts_task():
    from django.conf import settings
    from monitoring.services.alert_automation import (
        execute_periodic_alert_validation,
    )

    if not getattr(
        settings,
        "MONITORING_ALERT_VALIDATION_ENABLED",
        False,
    ):
        return {
            "status": "DISABLED",
            "external_delivery": False,
        }

    return execute_periodic_alert_validation(
        limit=getattr(
            settings,
            "MONITORING_ALERT_VALIDATION_BATCH_SIZE",
            100,
        )
    )


from celery import shared_task


@shared_task(name="monitoring.coordinate_recovery")
def coordinate_recovery_task():
    from django.conf import settings
    from monitoring.services.recovery_coordinator import coordinate_recovery

    return coordinate_recovery(
        apply=getattr(
            settings,
            "MONITORING_AUTOMATIC_RECOVERY_ENABLED",
            False,
        )
    )


@shared_task(
    name="monitoring.execute_periodic_reevaluation",
    acks_late=True,
    reject_on_worker_lost=True,
)
def execute_periodic_reevaluation_task():

    from django.conf import settings
    from monitoring.services.reevaluation_automation import (
        execute_periodic_reevaluation,
    )

    if not getattr(
        settings,
        "MONITORING_REEVALUATION_ENABLED",
        False,
    ):
        return {
            "status": "DISABLED",
            "automatic_alert_allowed": False,
        }

    return execute_periodic_reevaluation(limit=100)


@shared_task(
    name="monitoring.recover_stale_results",
    acks_late=True,
    reject_on_worker_lost=True,
)
def recover_stale_results_task():
    from django.conf import settings
    from monitoring.services.stale_recovery import (
        recover_stale_monitoring_runs,
    )

    return recover_stale_monitoring_runs(
        apply=getattr(
            settings,
            "MONITORING_STALE_RECOVERY_ENABLED",
            False,
        ),
        limit=50,
        stale_minutes=getattr(
            settings,
            "MONITORING_STALE_RESULT_MINUTES",
            30,
        ),
    )
