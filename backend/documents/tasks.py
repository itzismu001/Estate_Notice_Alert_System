from celery import shared_task

from documents.services.processing_runner import (
    execute_document_processing,
)


@shared_task(
    bind=True,
    name="documents.process_source_document",
    acks_late=True,
    reject_on_worker_lost=True,
    acks_on_failure_or_timeout=True,
    track_started=True,
)
def process_source_document_task(
    self,
    document_id,
    dispatch_id=None,
):

    task_id = self.request.id or ""

    if not dispatch_id or not task_id:
        return {
            "document_id": document_id,
            "skipped": True,
            "reason": "missing_dispatch_identity",
            "eligible_for_alert": False,
        }

    return execute_document_processing(
        document_id=document_id,
        task_id=task_id,
        dispatch_id=dispatch_id,
        worker_hostname=self.request.hostname or "",
        enable_heartbeat=True,
    )
