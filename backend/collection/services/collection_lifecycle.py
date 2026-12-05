from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)

from collection.services.collection_retry import (
    get_collection_retry_state,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


class CollectionLifecycleError(Exception):
    """Invalid collection lifecycle operation."""


@transaction.atomic
def claim_collection_run(
    collection_run_id,
    *,
    worker_hostname="",
    celery_task_id="",
    heartbeat_enabled=False,
    dispatch_task_id=None,
    require_dispatch=False,
):
    """
    Atomically claim a pending collection run.

    Returns:
        (collection_run, claimed)
    """

    if type(heartbeat_enabled) is not bool:
        raise CollectionLifecycleError(
            "Heartbeat monitoring flag must be boolean."
        )

    if type(require_dispatch) is not bool:
        raise CollectionLifecycleError("Dispatch requirement must be boolean.")

    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .get(pk=collection_run_id)
    )

    if collection_run.status != CollectionRun.Status.PENDING:

        return collection_run, False

    dispatch = None
    if require_dispatch or collection_run.dispatches.exists():
        from collection.models import CollectionDispatch
        from collection.services.collection_dispatch_requests import (
            has_valid_task_identity,
        )
        if not has_valid_task_identity(dispatch_task_id):
            return collection_run, False
        dispatch = (
            CollectionDispatch.objects.select_for_update()
            .filter(
                collection_run=collection_run,
                celery_task_id=dispatch_task_id,
                status__in=[
                    CollectionDispatch.Status.SUBMITTED,
                    CollectionDispatch.Status.SUBMITTING,
                ],
            )
            .first()
        )
        if dispatch is None:
            return collection_run, False

    retry_state = get_collection_retry_state(
        collection_run
    )

    if not retry_state["allowed"]:
        return collection_run, False

    if dispatch is not None and dispatch.execution_retry_count != retry_state["retry_count"]:
        return collection_run, False

    if retry_state["retry_count"] != 0 and dispatch is None:
        return collection_run, False

    if (
        collection_run.heartbeat_enabled
        or collection_run.heartbeat_at is not None
        or collection_run.finished_at is not None
        or collection_run.worker_hostname
        or collection_run.celery_task_id
    ):
        return collection_run, False

    collection_run.status = (
        CollectionRun.Status.RUNNING
    )

    now = timezone.now()

    collection_run.execution_started_at = now

    collection_run.execution_token = uuid4()

    collection_run.heartbeat_at = now

    collection_run.heartbeat_enabled = heartbeat_enabled

    collection_run.worker_hostname = (
        worker_hostname or ""
    )

    collection_run.celery_task_id = (
        celery_task_id or ""
    )

    collection_run.ownership_revoked_at = None

    collection_run.finished_at = None

    collection_run.error_message = ""

    collection_run.save(
        update_fields=[
            "status",
            "execution_started_at",
            "execution_token",
            "heartbeat_at",
            "heartbeat_enabled",
            "worker_hostname",
            "celery_task_id",
            "ownership_revoked_at",
            "finished_at",
            "error_message",
        ]
    )

    CollectionExecutionAttempt.objects.create(
        collection_run=collection_run,
        retry_count=retry_state["retry_count"],
        max_retries=retry_state["max_retries"],
        execution_token=collection_run.execution_token,
        status=CollectionExecutionAttempt.Status.RUNNING,
        worker_hostname=collection_run.worker_hostname,
        celery_task_id=collection_run.celery_task_id,
        heartbeat_enabled=collection_run.heartbeat_enabled,
        heartbeat_at=collection_run.heartbeat_at,
        started_at=collection_run.execution_started_at,
    )

    if dispatch is not None:
        dispatch.status = CollectionDispatch.Status.CONSUMED
        dispatch.consumed_at = now
        dispatch.save(update_fields=["status", "consumed_at", "updated_at"])

    return collection_run, True


def determine_collection_status(successful, failed):
    """
    Validate collection counts and determine
    the final collection status.
    """

    if (
        type(successful) is not int
        or type(failed) is not int
    ):

        raise CollectionLifecycleError(
            "Collection counts must be integers."
        )

    if successful < 0 or failed < 0:

        raise CollectionLifecycleError(
            "Collection counts cannot be negative."
        )

    if successful + failed == 0:

        raise CollectionLifecycleError(
            "A collection run cannot finish "
            "without results."
        )

    if failed == 0:

        return CollectionRun.Status.COMPLETED

    if successful == 0:

        return CollectionRun.Status.FAILED

    return CollectionRun.Status.PARTIAL


@transaction.atomic
def finalize_collection_run(
    collection_run_id,
    *,
    execution_token,
    successful,
    failed,
    error_message="",
):
    """
    Finalize a running collection run exactly once
    at the database state-transition level.
    """

    collection_run = lock_collection_execution_owner(
        collection_run_id=collection_run_id,
        execution_token=execution_token,
    )

    execution_attempt = (
        CollectionExecutionAttempt.objects
        .select_for_update()
        .get(
            collection_run_id=collection_run.id,
            execution_token=execution_token,
        )
    )

    final_status = determine_collection_status(
        successful,
        failed,
    )

    collection_run.status = final_status

    collection_run.total_documents = (
        successful + failed
    )

    collection_run.successful_documents = (
        successful
    )

    collection_run.failed_documents = failed

    collection_run.finished_at = timezone.now()

    collection_run.error_message = (
        ""
        if failed == 0
        else str(error_message)
    )

    collection_run.save(
        update_fields=[
            "status",
            "total_documents",
            "successful_documents",
            "failed_documents",
            "finished_at",
            "error_message",
        ]
    )

    attempt_status_map = {
        CollectionRun.Status.COMPLETED:
            CollectionExecutionAttempt.Status.COMPLETED,

        CollectionRun.Status.FAILED:
            CollectionExecutionAttempt.Status.FAILED,

        CollectionRun.Status.PARTIAL:
            CollectionExecutionAttempt.Status.PARTIAL,
    }

    execution_attempt.status = attempt_status_map[
        final_status
    ]

    execution_attempt.finished_at = (
        collection_run.finished_at
    )

    execution_attempt.error_message = (
        collection_run.error_message
    )

    execution_attempt.save(
        update_fields=[
            "status",
            "finished_at",
            "error_message",
            "updated_at",
        ]
    )

    return collection_run
