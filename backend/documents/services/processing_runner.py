import socket
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from documents.models import SourceDocument, ProcessingJob
from documents.services.dispatch_claim import (
    validate_processing_dispatch,
    consume_processing_dispatch,
    has_active_processing_dispatch,
)

from documents.services.execution_ownership import (
    ExecutionOwnershipLost,
    lock_execution_owner,
)

from documents.services.heartbeat_worker import (
    ProcessingHeartbeatWorker,
)

from documents.services.pipeline import process_pdf
from documents.services.database_saver import save_document_pages

from documents.services.processing_retry import (
    get_processing_retry_state,
)


def resolve_document_path(document):
    media_root = Path(settings.MEDIA_ROOT).resolve()

    if not document.file_path:
        raise ValueError("Document file path is missing")

    pdf_path = (media_root / document.file_path).resolve()

    if not pdf_path.is_relative_to(media_root):
        raise ValueError("Document path is outside media storage")

    if not pdf_path.is_file():
        raise FileNotFoundError("Registered PDF file not found")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("Unsupported document file type")

    return pdf_path


def execute_document_processing(
    document_id,
    task_id="",
    dispatch_id=None,
    worker_hostname="",
    enable_heartbeat=False,
):

    if (
        enable_heartbeat
        and transaction.get_connection().in_atomic_block
    ):
        raise RuntimeError(
            "Heartbeat requires a committed processing job."
        )

    with transaction.atomic():

        document = (
            SourceDocument.objects
            .select_for_update()
            .get(pk=document_id)
        )

        dispatch = None

        if dispatch_id is not None:

            dispatch, rejection_reason = (
                validate_processing_dispatch(
                    document=document,
                    dispatch_id=dispatch_id,
                    task_id=task_id,
                )
            )

            if rejection_reason:
                return {
                    "document_id": document.id,
                    "status": document.status,
                    "skipped": True,
                    "reason": rejection_reason,
                    "eligible_for_alert": False,
                }

            if document.status != SourceDocument.Status.DOWNLOADED:
                return {
                    "document_id": document.id,
                    "status": document.status,
                    "skipped": True,
                    "reason": "document_not_downloaded",
                    "eligible_for_alert": False,
                }

        elif has_active_processing_dispatch(document):

            return {
                "document_id": document.id,
                "status": document.status,
                "skipped": True,
                "reason": "active_dispatch_requires_identity",
                "eligible_for_alert": False,
            }

        if document.status in (
            SourceDocument.Status.PROCESSING,
            SourceDocument.Status.COMPLETED,
        ):
            return {
                "document_id": document.id,
                "status": document.status,
                "skipped": True,
            }

        if document.status not in (
            SourceDocument.Status.DOWNLOADED,
            SourceDocument.Status.FAILED,
        ):
            raise ValueError("Document is not ready for processing")

        retry_state = get_processing_retry_state(document)

        if not retry_state["allowed"]:

            if retry_state["reason"] == "maximum_retries_reached":
                document.status = SourceDocument.Status.FAILED
                document.save(
                    update_fields=["status", "updated_at"]
                )

            return {
                "document_id": document.id,
                "status": document.status,
                "skipped": True,
                "reason": retry_state["reason"],
                "retry_count": retry_state["retry_count"],
                "max_retries": retry_state["max_retries"],
                "eligible_for_alert": False,
            }

        if dispatch is not None:
            consume_processing_dispatch(dispatch)

        execution_token = uuid4()
        started_at = timezone.now()

        job = ProcessingJob.objects.create(
            document=document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            celery_task_id=task_id or "",
            retry_count=retry_state["retry_count"],
            max_retries=retry_state["max_retries"],
            execution_token=execution_token,
            heartbeat_at=(
                started_at if enable_heartbeat else None
            ),
            worker_hostname=(
                worker_hostname or socket.gethostname()
            )[:255],
            started_at=started_at,
        )

        document.status = SourceDocument.Status.PROCESSING
        document.save(update_fields=["status", "updated_at"])

    try:
        if enable_heartbeat:

            with ProcessingHeartbeatWorker(
                document_id=document_id,
                job_id=job.id,
                execution_token=execution_token,
            ):
                pdf_path = resolve_document_path(document)

                result = process_pdf(
                    pdf_path,
                    multilingual=True,
                    validate_secondary=True,
                )

        else:
            pdf_path = resolve_document_path(document)

            result = process_pdf(
                pdf_path,
                multilingual=True,
                validate_secondary=True,
            )

        total_pages = result["total_pages"]
        completed_pages = result["completed_pages"]

        fully_completed = (
            total_pages > 0
            and completed_pages == total_pages
            and len(result["pages"]) == total_pages
        )

        with transaction.atomic():

            document, job = lock_execution_owner(
                document_id=document_id,
                job_id=job.id,
                execution_token=execution_token,
            )

            summary = save_document_pages(document, result)

            document.status = (
                SourceDocument.Status.COMPLETED
                if fully_completed
                else SourceDocument.Status.FAILED
            )

            document.save(
                update_fields=["status", "updated_at"]
            )

            job.status = (
                ProcessingJob.Status.COMPLETED
                if fully_completed
                else ProcessingJob.Status.FAILED
            )

            job.completed_at = timezone.now()

            job.error_message = (
                ""
                if fully_completed
                else (
                    f"Completed {completed_pages} of "
                    f"{total_pages} pages. "
                    "Incomplete pages require reprocessing."
                )
            )

            job.save()

        return {
            "document_id": document.id,
            "job_id": job.id,
            "status": document.status,
            "pipeline_version": result["pipeline_version"],
            "total_pages": total_pages,
            "completed_pages": completed_pages,
            "partial_failure_pages": result.get(
                "partial_failure_pages", 0
            ),
            "failed_pages": result.get("failed_pages", 0),
            "total_notices": result["total_notices"],
            "database_summary": summary,
            "skipped": False,
            "eligible_for_alert": False,
        }

    except ExecutionOwnershipLost:

        return {
            "document_id": document_id,
            "job_id": job.id,
            "skipped": True,
            "reason": "execution_ownership_lost",
            "eligible_for_alert": False,
        }

    except Exception as error:

        try:
            with transaction.atomic():

                document, job = lock_execution_owner(
                    document_id=document_id,
                    job_id=job.id,
                    execution_token=execution_token,
                )

                document.status = SourceDocument.Status.FAILED
                document.save(
                    update_fields=["status", "updated_at"]
                )

                job.status = ProcessingJob.Status.FAILED
                job.error_message = str(error)
                job.completed_at = timezone.now()
                job.save()

        except ExecutionOwnershipLost:

            return {
                "document_id": document_id,
                "job_id": job.id,
                "skipped": True,
                "reason": "execution_ownership_lost",
                "eligible_for_alert": False,
            }

        raise
