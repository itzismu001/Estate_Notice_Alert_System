from django.db import connection

from monitoring.models import MonitoringRun

from monitoring.services.reevaluation import (
    discover_reevaluations,
    execute_pending_reevaluations,
)


def execute_periodic_reevaluation(*, limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL required")

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s)",
            [817240122],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {
            "status": "SKIPPED",
            "reason": "Re-evaluation already running",
            "automatic_alert_allowed": False,
        }

    try:
        runs = MonitoringRun.objects.filter(
            status__in=["COMPLETED", "PARTIAL", "FAILED"],
            sources_initialized=True,
            properties_initialized=True,
        ).order_by("monitoring_date", "pk")

        created = 0
        errors = []

        for run in runs.iterator():

            if created >= limit:
                break

            try:
                result = discover_reevaluations(
                    run_id=run.pk,
                    limit=limit - created,
                )
                created += result["created"]

            except Exception as exc:
                errors.append({
                    "run_id": run.pk,
                    "error": str(exc)[:2000],
                })

        execution = execute_pending_reevaluations(
            limit=limit
        )

        return {
            "status": (
                "PARTIAL"
                if errors or execution["errors"]
                else "COMPLETED"
            ),
            "created": created,
            "execution": execution,
            "errors": errors,
            "automatic_alert_allowed": False,
        }

    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(%s)",
                [817240122],
            )
