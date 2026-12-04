import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from collection.models import CollectionDispatch, CollectionExecutionAttempt, CollectionRun
from collection.services.collection_dispatch_requests import create_collection_dispatch
from collection.services.collection_retry import get_collection_retry_state


logger = logging.getLogger(__name__)
MIN_STALE_SECONDS = 300
DEFAULT_STALE_SECONDS = 300
DEFAULT_LIMIT = 50


def _validate(stale_seconds, limit):
    if type(stale_seconds) is not int or stale_seconds < MIN_STALE_SECONDS:
        raise ValueError("Stale threshold must be at least 300 seconds.")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Limit must be between 1 and 1000.")


def get_abandoned_collection_attempts(*, stale_seconds=DEFAULT_STALE_SECONDS, limit=DEFAULT_LIMIT):
    _validate(stale_seconds, limit)
    cutoff = timezone.now() - timedelta(seconds=stale_seconds)
    return list(
        CollectionExecutionAttempt.objects.filter(
            status=CollectionExecutionAttempt.Status.RUNNING,
            heartbeat_enabled=True,
            heartbeat_at__lte=cutoff,
            collection_run__status=CollectionRun.Status.RUNNING,
            collection_run__execution_token__isnull=False,
            collection_run__ownership_revoked_at__isnull=True,
            collection_run__finished_at__isnull=True,
        ).select_related("collection_run").order_by("heartbeat_at", "id")[:limit]
    )


@transaction.atomic
def recover_abandoned_collection_attempt(run_id, attempt_id, execution_token, *, stale_seconds=DEFAULT_STALE_SECONDS, dry_run=True):
    _validate(stale_seconds, 1)
    run = CollectionRun.objects.select_for_update().filter(pk=run_id).first()
    attempt = CollectionExecutionAttempt.objects.select_for_update().filter(
        pk=attempt_id, collection_run_id=run_id,
    ).first()
    result = {
        "collection_run_id": run_id, "attempt_id": attempt_id,
        "dry_run": dry_run, "recovered": False,
        "dispatch_created": False, "worker_death_confirmed": False,
    }
    if run is None or attempt is None or run.execution_token != execution_token or attempt.execution_token != execution_token:
        result["reason"] = "execution_ownership_changed"
        return result
    if run.status != CollectionRun.Status.RUNNING or attempt.status != CollectionExecutionAttempt.Status.RUNNING:
        result["reason"] = "execution_not_running"
        return result
    latest = CollectionExecutionAttempt.objects.filter(collection_run=run).order_by("-retry_count", "-id").first()
    if latest is None or latest.pk != attempt.pk:
        result["reason"] = "not_latest_attempt"
        return result
    heartbeat = attempt.heartbeat_at or run.heartbeat_at
    if heartbeat is None or heartbeat > timezone.now() - timedelta(seconds=stale_seconds):
        result["reason"] = "heartbeat_fresh_or_missing"
        return result
    retry_state = get_collection_retry_state(run, assume_abandoned_attempt_id=attempt.id)
    result.update({
        "eligible": True, "retry_allowed": retry_state["allowed"],
        "retry_count": retry_state["retry_count"], "max_retries": retry_state["max_retries"],
        "reason": retry_state["reason"],
    })
    if dry_run:
        result["would_recover"] = True
        return result

    now = timezone.now()
    attempt.status = CollectionExecutionAttempt.Status.ABANDONED
    attempt.finished_at = now
    attempt.ownership_revoked_at = now
    attempt.error_message = "Heartbeat expired; ownership revoked. Worker death is unconfirmed."
    attempt.save(update_fields=["status", "finished_at", "ownership_revoked_at", "error_message", "updated_at"])

    run.ownership_revoked_at = now
    run.status = CollectionRun.Status.PENDING if retry_state["allowed"] else CollectionRun.Status.FAILED
    run.execution_token = None
    run.execution_started_at = None
    run.heartbeat_at = None
    run.heartbeat_enabled = False
    run.worker_hostname = ""
    run.celery_task_id = ""
    run.finished_at = None if retry_state["allowed"] else now
    run.error_message = "Previous collection execution was abandoned; ownership revoked."
    run.save(update_fields=[
        "ownership_revoked_at", "status", "execution_token", "execution_started_at",
        "heartbeat_at", "heartbeat_enabled", "worker_hostname", "celery_task_id",
        "finished_at", "error_message",
    ])

    if retry_state["allowed"]:
        dispatch, created = create_collection_dispatch(run.id)
        if not created or dispatch is None:
            raise RuntimeError("Could not create replacement dispatch; transaction rolled back.")
        result["dispatch_id"] = dispatch.id
        result["dispatch_created"] = True
    result["recovered"] = True
    result["ownership_revoked_at"] = now.isoformat()
    return result


def recover_abandoned_collections(*, stale_seconds=DEFAULT_STALE_SECONDS, limit=DEFAULT_LIMIT, dry_run=True):
    candidates = get_abandoned_collection_attempts(stale_seconds=stale_seconds, limit=limit)
    report = {"dry_run": dry_run, "stale_seconds": stale_seconds, "selected": len(candidates), "recovered": 0, "dispatches_created": 0, "skipped": 0, "errors": 0, "results": []}
    for attempt in candidates:
        try:
            result = recover_abandoned_collection_attempt(
                attempt.collection_run_id, attempt.id, attempt.execution_token,
                stale_seconds=stale_seconds, dry_run=dry_run,
            )
            report["recovered"] += bool(result.get("recovered"))
            report["dispatches_created"] += bool(result.get("dispatch_created"))
            report["skipped"] += not result.get("eligible", False)
            report["results"].append(result)
        except Exception as error:
            logger.error("Collection recovery failed for run %s (%s)", attempt.collection_run_id, type(error).__name__)
            report["errors"] += 1
            report["results"].append({"collection_run_id": attempt.collection_run_id, "reason": "recovery_failed"})
    return report


@transaction.atomic
def recover_interrupted_collection_dispatch(dispatch_id, *, stale_seconds=DEFAULT_STALE_SECONDS, dry_run=True):
    _validate(stale_seconds, 1)
    run_id = CollectionDispatch.objects.values_list("collection_run_id", flat=True).get(pk=dispatch_id)
    run = CollectionRun.objects.select_for_update().get(pk=run_id)
    dispatch = CollectionDispatch.objects.select_for_update().get(pk=dispatch_id)
    result = {"dispatch_id": dispatch.id, "collection_run_id": run.id, "dry_run": dry_run, "changed": False}
    if dispatch.status != CollectionDispatch.Status.SUBMITTING:
        result.update(action="skipped", reason="status_changed")
        return result
    if run.status != CollectionRun.Status.PENDING:
        target, retry_at = CollectionDispatch.Status.CANCELLED, None
        result.update(action="would_recover" if dry_run else "recovered", target_status=target, next_retry_at=retry_at, changed=not dry_run)
        if not dry_run:
            dispatch.status = target
            dispatch.next_retry_at = None
            dispatch.error_message = "Collection run is no longer pending."
            dispatch.save(update_fields=["status", "next_retry_at", "error_message", "updated_at"])
        return result
    reference = dispatch.last_attempt_at or dispatch.updated_at
    if reference > timezone.now() - timedelta(seconds=stale_seconds):
        result.update(action="skipped", reason="submission_not_stale")
        return result
    if dispatch.attempt_count >= dispatch.max_attempts:
        target, retry_at = CollectionDispatch.Status.EXHAUSTED, None
    else:
        delay = min(30 * (2 ** max(dispatch.attempt_count - 1, 0)), 900)
        target, retry_at = CollectionDispatch.Status.RETRY_WAIT, timezone.now() + timedelta(seconds=delay)
    result.update(action="would_recover" if dry_run else "recovered", target_status=target, next_retry_at=retry_at, changed=not dry_run)
    if not dry_run:
        dispatch.status = target
        dispatch.next_retry_at = retry_at
        dispatch.error_message = "Submission outcome unknown; recovery scheduled a bounded retry."
        dispatch.save(update_fields=["status", "next_retry_at", "error_message", "updated_at"])
    return result
