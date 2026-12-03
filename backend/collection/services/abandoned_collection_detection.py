from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from collection.models import CollectionRun


DEFAULT_STALE_SECONDS = 300
MIN_STALE_SECONDS = 300

DEFAULT_LIMIT = 50
MAX_LIMIT = 1000


def validate_detection_parameters(
    stale_seconds,
    collection_run_id,
    limit,
):

    if (
        type(stale_seconds) is not int
        or stale_seconds < MIN_STALE_SECONDS
    ):
        raise ValueError(
            "Stale threshold must be an integer "
            "of at least 300 seconds."
        )

    if (
        type(limit) is not int
        or not 1 <= limit <= MAX_LIMIT
    ):
        raise ValueError(
            "Limit must be an integer between "
            "1 and 1000."
        )

    if collection_run_id is not None:

        if (
            type(collection_run_id) is not int
            or collection_run_id < 1
        ):
            raise ValueError(
                "Collection run ID must be "
                "a positive integer."
            )


def get_abandoned_collection_runs(
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    collection_run_id=None,
    limit=DEFAULT_LIMIT,
):
    return _get_abandoned_collection_runs(
        stale_seconds=stale_seconds,
        collection_run_id=collection_run_id,
        limit=limit,
        now=timezone.now(),
    )


def _get_abandoned_collection_runs(
    *,
    stale_seconds,
    collection_run_id,
    limit,
    now,
):
    """
    Identify potentially abandoned collection runs.

    This operation is read-only.

    A stale heartbeat does not establish that
    the original worker has died.
    """

    validate_detection_parameters(
        stale_seconds,
        collection_run_id,
        limit,
    )

    try:

        cutoff = now - timedelta(
            seconds=stale_seconds
        )

    except OverflowError as error:

        raise ValueError(
            "Stale threshold exceeds the supported "
            "datetime range."
        ) from error

    runs = CollectionRun.objects.filter(
        status=CollectionRun.Status.RUNNING,
        heartbeat_enabled=True,
        execution_token__isnull=False,
        execution_started_at__isnull=False,
        heartbeat_at__isnull=False,
        heartbeat_at__lte=cutoff,
        heartbeat_at__gte=F("execution_started_at"),
        ownership_revoked_at__isnull=True,
        finished_at__isnull=True,
    )

    if collection_run_id is not None:

        runs = runs.filter(
            pk=collection_run_id
        )

    return list(
        runs.order_by(
            "heartbeat_at",
            "id",
        )[:limit]
    )


def inspect_abandoned_collection_runs(
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    collection_run_id=None,
    limit=DEFAULT_LIMIT,
):
    """
    Produce a read-only inspection report.

    Execution tokens and persistent request
    payloads are intentionally excluded.
    """

    now = timezone.now()

    runs = _get_abandoned_collection_runs(
        stale_seconds=stale_seconds,
        collection_run_id=collection_run_id,
        limit=limit,
        now=now,
    )

    results = []

    for run in runs:

        results.append({
            "collection_run_id": run.id,
            "request_type": run.request_type,
            "status": run.status,
            "heartbeat_enabled": run.heartbeat_enabled,
            "worker_hostname": run.worker_hostname,
            "celery_task_id": run.celery_task_id,
            "execution_started_at": (
                run.execution_started_at.isoformat()
            ),
            "heartbeat_at": (
                run.heartbeat_at.isoformat()
            ),
            "heartbeat_age_seconds": int(
                (now - run.heartbeat_at).total_seconds()
            ),
            "has_persistent_request": (
                run.request_type
                != CollectionRun.RequestType.LEGACY
                and run.request_payload is not None
            ),
            "reason": "heartbeat_expired",
            "worker_death_confirmed": False,
        })

    return {
        "read_only": True,
        "stale_seconds": stale_seconds,
        "selected": len(results),
        "results": results,
    }
