import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from documents.models import (
    ProcessingDispatch,
    ProcessingJob,
    SourceDocument,
)

from documents.services.abandoned_job_detection import (
    DEFAULT_STALE_SECONDS,
    MIN_STALE_SECONDS,
    DEFAULT_LIMIT,
    get_abandoned_jobs,
)

from documents.services.execution_ownership import (
    ExecutionOwnershipLost,
    lock_execution_owner,
)

from documents.services.processing_retry import (
    get_processing_retry_state,
)

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)

from documents.services.dispatch_claim import (
    has_active_processing_dispatch,
)


logger = logging.getLogger(__name__)


class AbandonedJobRecoveryError(Exception):
    """Raised when automatic recovery cannot safely finish."""


@transaction.atomic
def recover_abandoned_job(
    document_id,
    job_id,
    execution_token,
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    dry_run=True,
):
    if stale_seconds < MIN_STALE_SECONDS:
        raise ValueError(
            "Stale threshold must be at least 300 seconds."
        )

    result = {
        "document_id": document_id,
        "job_id": job_id,
        "dry_run": dry_run,
        "recovered": False,
        "eligible": False,
        "dispatch_id": None,
        "dispatch_created": False,
        "task_submitted": False,
        "worker_death_confirmed": False,
    }

    try:
        document, job = lock_execution_owner(
            document_id=document_id,
            job_id=job_id,
            execution_token=execution_token,
        )

    except ExecutionOwnershipLost:
        result["reason"] = "execution_ownership_lost"
        return result

    now = timezone.now()

    cutoff = now - timedelta(
        seconds=stale_seconds
    )

    if job.heartbeat_at is None:
        result["reason"] = "heartbeat_missing"
        return result

    if job.heartbeat_at > cutoff:
        result["reason"] = "heartbeat_fresh"
        return result

    competing_jobs = ProcessingJob.objects.filter(
        document=document,
        status__in=[
            ProcessingJob.Status.RUNNING,
            ProcessingJob.Status.PENDING,
        ],
    ).exclude(pk=job.id)

    if competing_jobs.exists():
        result["reason"] = "competing_active_jobs"
        return result

    latest_job = ProcessingJob.objects.filter(
        document=document,
        job_type=ProcessingJob.JobType.NOTICE_DETECTION,
        page__isnull=True,
    ).order_by("-id").first()

    if latest_job is None or latest_job.id != job.id:
        result["reason"] = "not_latest_processing_job"
        return result

    if has_active_processing_dispatch(document):
        result["reason"] = "active_processing_dispatch"
        return result

    retry_state = get_processing_retry_state(
        document,
        assume_failed_job_id=job.id,
    )

    result["eligible"] = True
    result["heartbeat_at"] = job.heartbeat_at.isoformat()
    result["previous_retry_count"] = job.retry_count

    result["retry_allowed"] = retry_state["allowed"]
    result["next_retry_count"] = retry_state["retry_count"]
    result["max_retries"] = retry_state["max_retries"]
    result["retry_reason"] = retry_state["reason"]

    if retry_state["allowed"]:

        latest_dispatch = ProcessingDispatch.objects.filter(
            document=document
        ).order_by("-id").first()

        if (
            latest_dispatch is not None
            and latest_dispatch.status
            == ProcessingDispatch.Status.EXHAUSTED
        ):
            raise AbandonedJobRecoveryError(
                "Persistent dispatch creation blocked "
                "by an exhausted dispatch."
            )

        new_document_status = SourceDocument.Status.DOWNLOADED
        result["reason"] = "retry_scheduled"

    elif retry_state["reason"] == "maximum_retries_reached":

        new_document_status = SourceDocument.Status.FAILED
        result["reason"] = "maximum_retries_reached"

    else:
        raise AbandonedJobRecoveryError(
            "Unexpected retry state: "
            + retry_state["reason"]
        )

    result["new_document_status"] = new_document_status

    # Preview only: no model saves, dispatch creation,
    # sequence advancement or broker publication.

    if dry_run:
        result["would_recover"] = True
        return result

    # Revoke ownership before creating a replacement.

    job.status = ProcessingJob.Status.FAILED
    job.completed_at = now
    job.ownership_revoked_at = now

    job.error_message = (
        "Processing heartbeat expired. "
        "Execution ownership revoked automatically. "
        "Original worker death is unconfirmed."
    )

    if not retry_state["allowed"]:
        job.error_message += " Maximum retry limit reached."

    job.save(
        update_fields=[
            "status",
            "completed_at",
            "ownership_revoked_at",
            "error_message",
            "updated_at",
        ]
    )

    # Verify that persisted retry history agrees with
    # the projected retry calculation.

    actual_retry_state = get_processing_retry_state(
        document
    )

    if actual_retry_state != retry_state:
        raise AbandonedJobRecoveryError(
            "Projected and persisted retry states differ. "
            "Recovery transaction rolled back."
        )

    document.status = new_document_status

    document.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    if retry_state["allowed"]:

        dispatch, created = create_processing_dispatch(
            document.id
        )

        if dispatch is None or not created:
            raise AbandonedJobRecoveryError(
                "A new persistent dispatch is required. "
                "Recovery transaction rolled back."
            )

        result["dispatch_id"] = dispatch.id
        result["dispatch_created"] = True

    result["recovered"] = True

    result["ownership_revoked_at"] = now.isoformat()

    return result


def recover_abandoned_jobs(
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    document_id=None,
    limit=DEFAULT_LIMIT,
    dry_run=True,
):
    candidates = get_abandoned_jobs(
        stale_seconds=stale_seconds,
        document_id=document_id,
        limit=limit,
    )

    report = {
        "dry_run": dry_run,
        "stale_seconds": stale_seconds,
        "selected": len(candidates),
        "eligible": 0,
        "recovered": 0,
        "skipped": 0,
        "dispatches_created": 0,
        "errors": 0,
        "results": [],
    }

    for job in candidates:

        try:
            result = recover_abandoned_job(
                document_id=job.document_id,
                job_id=job.id,
                execution_token=job.execution_token,
                stale_seconds=stale_seconds,
                dry_run=dry_run,
            )

            if result["eligible"]:
                report["eligible"] += 1
            else:
                report["skipped"] += 1

            if result["recovered"]:
                report["recovered"] += 1

            if result["dispatch_created"]:
                report["dispatches_created"] += 1

            report["results"].append(result)

        except Exception:

            logger.exception(
                "Abandoned job recovery failed for job %s",
                job.id,
            )

            report["errors"] += 1

            report["results"].append({
                "document_id": job.document_id,
                "job_id": job.id,
                "recovered": False,
                "reason": "recovery_error",
            })

    return report
