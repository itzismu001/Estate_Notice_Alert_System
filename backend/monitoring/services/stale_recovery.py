from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from monitoring.models import MonitoringRun, MonitoringResult


@transaction.atomic
def recover_stale_run(run_id, *, cutoff, apply=False):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_xact_lock(%s, %s)",
            [817241, run_id],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {
            "run_id": run_id,
            "status": "BUSY",
            "recovered": 0,
        }

    run = (
        MonitoringRun.objects
        .select_for_update(skip_locked=True)
        .filter(pk=run_id, status="RUNNING")
        .first()
    )

    if run is None:
        return {
            "run_id": run_id,
            "status": "SKIPPED",
            "recovered": 0,
        }

    stale_results = MonitoringResult.objects.filter(
        monitoring_run=run,
        status="RUNNING",
        updated_at__lte=cutoff,
    )

    count = stale_results.count()
    recovered = 0

    if apply and count:
        recovered = stale_results.update(
            status="MATCHING_PENDING",
            error_message="Interrupted monitoring recovered.",
            processed_at=None,
            updated_at=timezone.now(),
        )

    return {
        "run_id": run_id,
        "status": "READY" if count else "NO_STALE_RESULTS",
        "stale_results": count,
        "recovered": recovered,
        "dry_run": not apply,
        "automatic_alert_allowed": False,
    }


def recover_stale_monitoring_runs(
    *,
    apply=False,
    limit=50,
    stale_minutes=30,
    run_id=None,
):
    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL is required.")

    if not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")

    if not 30 <= stale_minutes <= 1440:
        raise ValueError(
            "Stale threshold must be between 30 and 1440 minutes."
        )

    cutoff = timezone.now() - timedelta(
        minutes=stale_minutes
    )

    candidates = MonitoringRun.objects.filter(
        status="RUNNING",
        results__status="RUNNING",
        results__updated_at__lte=cutoff,
    )

    if run_id is not None:
        candidates = candidates.filter(pk=run_id)

    run_ids = list(
        candidates.order_by("pk")
        .values_list("pk", flat=True)
        .distinct()[:limit]
    )

    outcomes = []
    errors = []

    for candidate_id in run_ids:
        try:
            outcomes.append(
                recover_stale_run(
                    candidate_id,
                    cutoff=cutoff,
                    apply=apply,
                )
            )
        except Exception as exc:
            errors.append({
                "run_id": candidate_id,
                "error": type(exc).__name__,
            })

    return {
        "status": "PARTIAL" if errors else "COMPLETED",
        "dry_run": not apply,
        "stale_minutes": stale_minutes,
        "runs_checked": len(run_ids),
        "recovered_results": sum(
            item["recovered"] for item in outcomes
        ),
        "outcomes": outcomes,
        "errors": errors,
        "automatic_alert_allowed": False,
    }
