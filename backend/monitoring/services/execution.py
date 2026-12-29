from django.conf import settings
from django.db import transaction
from monitoring.services.finalization import finalize_monitoring_run
from django.utils import timezone

from monitoring.models import (
    MonitoringRun,
    MonitoringResult,
)

from monitoring.services.coverage import calculate_run_coverage
from monitoring.services.eligibility import is_property_still_eligible
from monitoring.services.notice_selection import get_monitorable_notices
from monitoring.services.matching_persistence import persist_monitoring_candidate


@transaction.atomic
def execute_monitoring_result(result_id):
    run_id = MonitoringResult.objects.values_list(
        "monitoring_run_id", flat=True
    ).get(pk=result_id)

    run = MonitoringRun.objects.select_for_update().get(pk=run_id)

    result = MonitoringResult.objects.select_for_update().get(
        pk=result_id
    )

    if run.status != "RUNNING":
        return {"status": "BLOCKED", "reason": "Run is not active"}

    if result.status not in ("MATCHING_PENDING", "PENDING"):
        return {"status": result.status, "result_id": result.pk}

    if not is_property_still_eligible(result.property_id):
        result.status = "SKIPPED"
        result.result_summary = "Property is no longer eligible"
        result.processed_at = timezone.now()
        result.save()

        return {"status": "SKIPPED", "result_id": result.pk}

    coverage = calculate_run_coverage(run)

    if coverage != "COMPLETE":
        return {
            "result_id": result.pk,
            "status": "WAITING_FOR_DOCUMENTS",
            "coverage": coverage,
            "automatic_alert_allowed": False,
        }

    result.status = "RUNNING"
    result.coverage_status = coverage
    result.save()

    notices = list(get_monitorable_notices(run))

    match_ids = []
    unresolved = 0
    checked = 0

    for notice in notices:
        outcome = persist_monitoring_candidate(
            property=result.property,
            notice=notice,
        )

        checked += 1

        if outcome["status"] == "CREATED":
            match_ids.append(outcome["match_id"])

        elif outcome["status"] != "SKIPPED":
            unresolved += 1

    result.matches.set(match_ids)

    result.notices_checked = checked
    result.candidate_count = len(match_ids)
    result.processed_at = timezone.now()

    if match_ids:
        result.status = "CANDIDATES_FOUND"

    else:
        result.status = "INCOMPLETE"

    result.result_summary = (
        f"Notices checked: {checked}; "
        f"New candidates: {len(match_ids)}; "
        f"Unresolved notices: {unresolved}. "
        "Results require verification and do not establish legal clearance."
    )

    result.save()

    return {
        "result_id": result.pk,
        "status": result.status,
        "notices_checked": checked,
        "candidate_count": len(match_ids),
        "unresolved": unresolved,
        "automatic_alert_allowed": False,
    }


def _execute_monitoring_run(run_id):
    run = MonitoringRun.objects.get(pk=run_id)

    if run.status != "RUNNING":
        return {"status": "BLOCKED", "run_id": run_id}

    coverage = calculate_run_coverage(run)

    if coverage != "COMPLETE":
        return {
            "run_id": run_id,
            "status": "WAITING_FOR_DOCUMENTS",
            "coverage": coverage,
            "processed": 0,
            "errors": [],
            "automatic_alert_allowed": False,
        }

    result_ids = list(
        run.results.filter(
            status__in=["PENDING", "MATCHING_PENDING"]
        ).order_by("pk").values_list("pk", flat=True)[
            :max(1, min(500, getattr(
                settings, "MONITORING_RESULT_BATCH_SIZE", 50
            )))
        ]
    )

    outcomes = []
    errors = []

    for result_id in result_ids:
        try:
            outcomes.append(
                execute_monitoring_result(result_id)
            )

        except Exception as exc:
            errors.append({
                "result_id": result_id,
                "error": type(exc).__name__,
            })

    finalization = finalize_monitoring_run(run_id)

    return {
        "finalization": finalization,
        "run_id": run_id,
        "processed": len(outcomes),
        "errors": errors,
        "results": outcomes,
        "automatic_alert_allowed": False,
    }



def execute_monitoring_run(run_id):
    from django.db import connection

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL required.")

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s, %s)",
            [817241, run_id],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {
            "run_id": run_id,
            "status": "SKIPPED",
            "reason": "Monitoring already running",
            "processed": 0,
            "errors": [],
            "automatic_alert_allowed": False,
        }

    try:
        return _execute_monitoring_run(run_id)
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(%s, %s)",
                [817241, run_id],
            )
