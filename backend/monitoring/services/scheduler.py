from zoneinfo import ZoneInfo

from django.utils import timezone

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
)

from monitoring.services.orchestration import (
    create_monitoring_run,
)


def get_due_monitoring_schedules(now=None):
    """
    Find enabled monitoring schedules whose local
    execution time has been reached.
    """

    now = now or timezone.now()

    if timezone.is_naive(now):
        raise ValueError(
            "Scheduler requires a timezone-aware datetime."
        )

    due_schedules = []

    schedules = MonitoringSchedule.objects.filter(
        is_enabled=True,
    ).order_by("id")

    for schedule in schedules:

        local_now = now.astimezone(
            ZoneInfo(schedule.timezone)
        )

        local_date = local_now.date()

        local_time = local_now.time()

        if local_time < schedule.monitoring_time:
            continue

        already_created = MonitoringRun.objects.filter(
            schedule=schedule,
            monitoring_date=local_date,
        ).exists()

        if already_created:
            continue

        due_schedules.append({
            "schedule_id": schedule.id,
            "monitoring_date": local_date,
        })

    return due_schedules


def create_due_monitoring_runs(now=None):
    """
    Create daily monitoring runs without duplicates.

    This function does not execute matching or send alerts.
    """

    due_schedules = get_due_monitoring_schedules(
        now=now,
    )

    created_runs = []
    existing_runs = []
    errors = []

    for item in due_schedules:

        try:

            run, created = create_monitoring_run(
                schedule_id=item["schedule_id"],
                monitoring_date=item["monitoring_date"],
            )

            if created:
                created_runs.append(run.id)
            else:
                existing_runs.append(run.id)

        except (
            ValueError,
            MonitoringSchedule.DoesNotExist,
        ) as error:

            errors.append({
                "schedule_id": item["schedule_id"],
                "error": str(error),
            })

    return {
        "due_schedules": len(due_schedules),
        "created_runs": created_runs,
        "existing_runs": existing_runs,
        "errors": errors,
    }
