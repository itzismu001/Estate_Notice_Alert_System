from django.db import transaction

from documents.models import ProcessingJob, SourceDocument


class ExecutionOwnershipLost(Exception):
    """Raised when a processing attempt no longer owns a document."""


def lock_execution_owner(document_id, job_id, execution_token):
    """
    Lock and validate the document and its processing job.

    The caller must remain inside the transaction while
    performing protected database writes.
    """

    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError(
            "Execution ownership validation requires a transaction."
        )

    if execution_token is None:
        raise ExecutionOwnershipLost(
            "Missing execution token."
        )

    document = (
        SourceDocument.objects
        .select_for_update()
        .filter(pk=document_id)
        .first()
    )

    if document is None:
        raise ExecutionOwnershipLost(
            "Source document no longer exists."
        )

    if document.status != SourceDocument.Status.PROCESSING:
        raise ExecutionOwnershipLost(
            "Document is no longer processing."
        )

    job = (
        ProcessingJob.objects
        .select_for_update()
        .filter(
            pk=job_id,
            document_id=document_id,
            page__isnull=True,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
        )
        .first()
    )

    if job is None:
        raise ExecutionOwnershipLost(
            "Processing job no longer exists."
        )

    if job.execution_token != execution_token:
        raise ExecutionOwnershipLost(
            "Execution token mismatch."
        )

    if job.status != ProcessingJob.Status.RUNNING:
        raise ExecutionOwnershipLost(
            "Processing job is no longer running."
        )

    if job.ownership_revoked_at is not None:
        raise ExecutionOwnershipLost(
            "Execution ownership has been revoked."
        )

    competing_jobs = ProcessingJob.objects.filter(
        document_id=document_id,
        status=ProcessingJob.Status.RUNNING,
        job_type=ProcessingJob.JobType.NOTICE_DETECTION,
        page__isnull=True,
    ).exclude(pk=job_id)

    if competing_jobs.exists():
        raise ExecutionOwnershipLost(
            "Multiple running processing attempts detected."
        )

    return document, job
