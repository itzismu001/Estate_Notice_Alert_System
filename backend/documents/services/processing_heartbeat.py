import logging

from django.db import transaction
from django.utils import timezone

from documents.services.execution_ownership import (
    ExecutionOwnershipLost,
    lock_execution_owner,
)

logger = logging.getLogger(__name__)

DEFAULT_HEARTBEAT_INTERVAL = 30


def refresh_processing_heartbeat(
    document_id,
    job_id,
    execution_token,
):
    """
    Refresh heartbeat only while the processing attempt
    retains valid execution ownership.
    """

    try:
        with transaction.atomic():

            document, job = lock_execution_owner(
                document_id=document_id,
                job_id=job_id,
                execution_token=execution_token,
            )

            job.heartbeat_at = timezone.now()

            job.save(
                update_fields=[
                    "heartbeat_at",
                    "updated_at",
                ]
            )

        return True

    except ExecutionOwnershipLost:

        logger.info(
            "Heartbeat rejected for job %s: ownership lost",
            job_id,
        )

        return False
