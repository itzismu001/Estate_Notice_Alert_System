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
from monitoring.services.execution import execute_monitoring_run


@shared_task(name="monitoring.execute_monitoring_run")
def execute_monitoring_run_task(run_id):
    return execute_monitoring_run(run_id)
