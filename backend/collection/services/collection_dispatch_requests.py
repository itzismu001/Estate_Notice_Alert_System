from uuid import uuid4, UUID
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionDispatch,
)

from collection.services.collection_retry import (
    get_collection_retry_state,
)

from collection.services.collection_payload_loader import (
    CollectionPayloadError,
    load_manual_collection_payload,
    load_scheduled_collection_payload,
)


DEFAULT_MAX_PUBLICATION_ATTEMPTS = 5
PUBLICATION_BACKOFF_BASE_SECONDS = 30
PUBLICATION_BACKOFF_MAX_SECONDS = 900


ACTIVE_DISPATCH_STATUSES = (
    CollectionDispatch.Status.PENDING,
    CollectionDispatch.Status.SUBMITTING,
    CollectionDispatch.Status.SUBMITTED,
    CollectionDispatch.Status.RETRY_WAIT,
)


def has_valid_task_identity(task_id):
    if not isinstance(task_id, str):
        return False

    try:
        parsed = UUID(task_id)
    except (ValueError, TypeError, AttributeError):
        return False

    return parsed.version == 4 and str(parsed) == task_id


def validate_dispatch_payload(collection_run):
    if (
        collection_run.request_type
        == CollectionRun.RequestType.MANUAL
    ):
        load_manual_collection_payload(collection_run)
        return

    if (
        collection_run.request_type
        == CollectionRun.RequestType.SCHEDULED
    ):
        payload = load_scheduled_collection_payload(
            collection_run
        )

        schedule = getattr(collection_run, "scheduled_source", None)
        today = timezone.now().astimezone(ZoneInfo(schedule.timezone)).date() if schedule else timezone.localdate()
        if payload["publication_date"] != today.isoformat():
            raise CollectionPayloadError(
                "Historical or future scheduled editions "
                "are not supported."
            )

        return

    raise CollectionPayloadError(
        "Collection request has no supported "
        "persistent payload."
    )


@transaction.atomic
def create_collection_dispatch(collection_run_id):
    """
    Persist a collection dispatch without contacting Redis.

    Returns:
        (dispatch, created)

    Ineligible requests return (None, False).

    Each execution generation has a distinct durable task id.
    """

    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .get(pk=collection_run_id)
    )

    if collection_run.status != CollectionRun.Status.PENDING:
        return None, False

    retry_state = get_collection_retry_state(
        collection_run
    )

    if not retry_state["allowed"]:
        return None, False

    execution_retry_count = retry_state["retry_count"]

    # Reject inconsistent execution metadata.
    if (
        collection_run.execution_token is not None
        or collection_run.execution_started_at is not None
        or (
            collection_run.ownership_revoked_at is not None
            and execution_retry_count == 0
        )
        or collection_run.heartbeat_enabled
        or collection_run.heartbeat_at is not None
        or collection_run.finished_at is not None
        or collection_run.worker_hostname
        or collection_run.celery_task_id
    ):
        return None, False

    try:
        validate_dispatch_payload(collection_run)

    except CollectionPayloadError:
        return None, False

    dispatches = (
        CollectionDispatch.objects
        .select_for_update()
        .filter(collection_run=collection_run)
    )

    # Never bypass an existing dispatch history
    # by generating another task identity for
    # the same execution generation.
    generation_dispatches = dispatches.filter(
        execution_retry_count=execution_retry_count,
    )

    existing_dispatch = (
        dispatches.filter(
            status__in=ACTIVE_DISPATCH_STATUSES,
        ).first()
    )

    if existing_dispatch is not None:

        if (
            existing_dispatch.execution_retry_count
            != execution_retry_count
        ):
            return None, False

        if not has_valid_task_identity(
            existing_dispatch.celery_task_id
        ):
            return None, False

        if generation_dispatches.exclude(
            pk=existing_dispatch.pk,
        ).exists():
            return None, False

        return existing_dispatch, False

    # Terminal dispatches must not be silently replaced.
    if dispatches.filter(
        execution_retry_count__gte=execution_retry_count,
    ).exists():
        return None, False

    dispatch = CollectionDispatch.objects.create(
        collection_run=collection_run,
        status=CollectionDispatch.Status.PENDING,
        celery_task_id=str(uuid4()),
        execution_retry_count=execution_retry_count,
        attempt_count=0,
        max_attempts=DEFAULT_MAX_PUBLICATION_ATTEMPTS,
    )

    return dispatch, True


@transaction.atomic
def mark_dispatch_submitting(dispatch_id):
    """Reserve a publication attempt before contacting the broker."""
    dispatch = CollectionDispatch.objects.select_for_update().get(pk=dispatch_id)
    now = timezone.now()
    if dispatch.status not in (
        CollectionDispatch.Status.PENDING,
        CollectionDispatch.Status.RETRY_WAIT,
    ):
        return dispatch, False
    if dispatch.next_retry_at and dispatch.next_retry_at > now:
        return dispatch, False
    if dispatch.attempt_count >= dispatch.max_attempts:
        dispatch.status = CollectionDispatch.Status.EXHAUSTED
        dispatch.next_retry_at = None
        dispatch.save(update_fields=["status", "next_retry_at", "updated_at"])
        return dispatch, False
    dispatch.status = CollectionDispatch.Status.SUBMITTING
    dispatch.attempt_count += 1
    dispatch.last_attempt_at = now
    dispatch.next_retry_at = None
    dispatch.error_message = ""
    dispatch.save(update_fields=["status", "attempt_count", "last_attempt_at", "next_retry_at", "error_message", "updated_at"])
    return dispatch, True


@transaction.atomic
def mark_dispatch_submitted(dispatch_id):
    dispatch = CollectionDispatch.objects.select_for_update().get(pk=dispatch_id)
    if dispatch.status != CollectionDispatch.Status.SUBMITTING:
        return dispatch, False
    dispatch.status = CollectionDispatch.Status.SUBMITTED
    dispatch.submitted_at = timezone.now()
    dispatch.save(update_fields=["status", "submitted_at", "updated_at"])
    return dispatch, True


@transaction.atomic
def record_dispatch_publication_failure(dispatch_id, error):
    """Persist bounded exponential retry state; error details are not exposed."""
    dispatch = CollectionDispatch.objects.select_for_update().get(pk=dispatch_id)
    if dispatch.status != CollectionDispatch.Status.SUBMITTING:
        return dispatch, False
    dispatch.error_message = "Broker submission failed; retry scheduled."
    if dispatch.attempt_count >= dispatch.max_attempts:
        dispatch.status = CollectionDispatch.Status.EXHAUSTED
        dispatch.next_retry_at = None
    else:
        delay = min(
            PUBLICATION_BACKOFF_BASE_SECONDS * (2 ** (dispatch.attempt_count - 1)),
            PUBLICATION_BACKOFF_MAX_SECONDS,
        )
        dispatch.status = CollectionDispatch.Status.RETRY_WAIT
        from datetime import timedelta
        dispatch.next_retry_at = timezone.now() + timedelta(seconds=delay)
    dispatch.save(update_fields=["status", "error_message", "next_retry_at", "updated_at"])
    return dispatch, True


def publish_collection_dispatch(dispatch_id, task):
    """Submit using the persisted identity, preserving ambiguous outcomes for recovery."""
    dispatch, reserved = mark_dispatch_submitting(dispatch_id)
    if not reserved:
        return dispatch, False
    try:
        task.apply_async(
            args=[dispatch.collection_run_id],
            task_id=dispatch.celery_task_id,
        )
    except Exception as error:
        failed_dispatch, _ = record_dispatch_publication_failure(dispatch.id, error)
        return failed_dispatch, False
    return mark_dispatch_submitted(dispatch.id)


@transaction.atomic
def consume_collection_dispatch(task_id):
    """Atomically consume only the current, correctly identified dispatch."""
    if not has_valid_task_identity(task_id):
        return None, False
    dispatch = (
        CollectionDispatch.objects.select_for_update()
        .select_related("collection_run")
        .filter(celery_task_id=task_id)
        .first()
    )
    if dispatch is None or dispatch.status not in (
        CollectionDispatch.Status.SUBMITTED,
        CollectionDispatch.Status.SUBMITTING,
    ):
        return None, False
    run = CollectionRun.objects.select_for_update().get(pk=dispatch.collection_run_id)
    if run.status != CollectionRun.Status.PENDING:
        return run, False
    dispatch.status = CollectionDispatch.Status.CONSUMED
    dispatch.consumed_at = timezone.now()
    dispatch.save(update_fields=["status", "consumed_at", "updated_at"])
    return run, True
