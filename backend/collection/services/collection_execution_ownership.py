from uuid import UUID

from django.db import transaction

from collection.models import CollectionRun


class CollectionExecutionOwnershipLost(Exception):
    """
    Raised when a collection execution attempt
    no longer owns its collection run.
    """


def lock_collection_execution_owner(
    collection_run_id,
    execution_token,
):
    """
    Lock and validate collection execution ownership.

    The caller must remain inside the transaction
    while performing protected database writes.

    Returns:
        CollectionRun

    Raises:
        CollectionExecutionOwnershipLost:
            Execution ownership is invalid.

        RuntimeError:
            No active atomic transaction.
    """

    if not transaction.get_connection().in_atomic_block:

        raise RuntimeError(
            "Collection execution ownership validation "
            "requires a transaction."
        )

    if execution_token is None:

        raise CollectionExecutionOwnershipLost(
            "Missing collection execution token."
        )

    if not isinstance(execution_token, UUID):

        raise CollectionExecutionOwnershipLost(
            "Invalid collection execution token."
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

    if (
        collection_run.status
        != CollectionRun.Status.RUNNING
    ):

        raise CollectionExecutionOwnershipLost(
            "Collection run is no longer running."
        )

    if (
        collection_run.execution_token
        != execution_token
    ):

        raise CollectionExecutionOwnershipLost(
            "Collection execution token mismatch."
        )

    if collection_run.ownership_revoked_at is not None:

        raise CollectionExecutionOwnershipLost(
            "Collection execution ownership "
            "has been revoked."
        )

    return collection_run
