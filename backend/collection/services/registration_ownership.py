from django.db import transaction

from collection.models import CollectionRun

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


def lock_registration_owner(
    collection_run_id,
    execution_token=None,
):
    """
    Validate collection ownership before PDF registration.

    Standalone registration is permitted only for
    unclaimed legacy pending collection runs.
    """

    if not transaction.get_connection().in_atomic_block:

        raise RuntimeError(
            "Registration ownership validation "
            "requires a transaction."
        )

    if execution_token is not None:

        return lock_collection_execution_owner(
            collection_run_id=collection_run_id,
            execution_token=execution_token,
        )

    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .filter(pk=collection_run_id)
        .first()
    )

    if collection_run is None:

        raise CollectionExecutionOwnershipLost(
            "Collection run no longer exists."
        )

    standalone_allowed = (
        collection_run.request_type
        == CollectionRun.RequestType.LEGACY
        and collection_run.status
        == CollectionRun.Status.PENDING
        and not collection_run.heartbeat_enabled
        and collection_run.execution_token is None
        and collection_run.execution_started_at is None
        and collection_run.heartbeat_at is None
        and collection_run.ownership_revoked_at is None
        and collection_run.finished_at is None
        and not collection_run.worker_hostname
        and not collection_run.celery_task_id
    )

    if not standalone_allowed:

        raise CollectionExecutionOwnershipLost(
            "Valid collection execution ownership "
            "is required for PDF registration."
        )

    if collection_run.execution_attempts.exists():
        raise CollectionExecutionOwnershipLost(
            "Standalone registration is not permitted "
            "for collections with execution history."
        )

    return collection_run
