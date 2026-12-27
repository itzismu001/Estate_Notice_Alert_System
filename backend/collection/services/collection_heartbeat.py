import logging

from django.db import transaction
from django.utils import timezone

from collection.models import CollectionExecutionAttempt

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


logger = logging.getLogger(__name__)

DEFAULT_HEARTBEAT_INTERVAL = 30


@transaction.atomic
def refresh_collection_heartbeat(
    collection_run_id,
    execution_token,
):
    """
    Refresh the heartbeat of the current collection run
    and its execution attempt atomically.
    """

    try:
        collection_run = lock_collection_execution_owner(
            collection_run_id=collection_run_id,
            execution_token=execution_token,
        )

    except CollectionExecutionOwnershipLost:

        logger.info(
            "Heartbeat rejected for collection run %s",
            collection_run_id,
        )

        return False

    execution_attempt = (
        CollectionExecutionAttempt.objects
        .select_for_update()
        .get(
            collection_run_id=collection_run.id,
            execution_token=execution_token,
        )
    )

    now = timezone.now()

    collection_run.heartbeat_at = now

    collection_run.save(
        update_fields=["heartbeat_at"]
    )

    execution_attempt.heartbeat_at = now

    execution_attempt.save(
        update_fields=[
            "heartbeat_at",
            "updated_at",
        ]
    )

    return True
