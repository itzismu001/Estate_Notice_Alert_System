import logging

from django.db import transaction
from django.utils import timezone

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


logger = logging.getLogger(__name__)


DEFAULT_HEARTBEAT_INTERVAL = 30


def refresh_collection_heartbeat(
    collection_run_id,
    execution_token,
):
    """
    Refresh the collection heartbeat only while
    the execution attempt retains valid ownership.

    Returns:
        True: Heartbeat successfully refreshed.

        False: Execution ownership no longer valid.

    Database failures are propagated to the caller.
    """

    try:

        with transaction.atomic():

            collection_run = (
                lock_collection_execution_owner(
                    collection_run_id=collection_run_id,
                    execution_token=execution_token,
                )
            )

            collection_run.heartbeat_at = timezone.now()

            collection_run.save(
                update_fields=["heartbeat_at"]
            )

        return True

    except CollectionExecutionOwnershipLost:

        logger.info(
            "Collection heartbeat rejected for run %s: "
            "execution ownership lost",
            collection_run_id,
        )

        return False
