from datetime import timedelta

from django.utils import timezone

from documents.models import ProcessingJob, SourceDocument


DEFAULT_STALE_SECONDS = 300
MIN_STALE_SECONDS = 300
DEFAULT_LIMIT = 50
MAX_LIMIT = 1000


def get_abandoned_jobs(
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    document_id=None,
    limit=DEFAULT_LIMIT,
):
    """
    Identify potentially abandoned document processing jobs.

    This function is read-only. An expired heartbeat
    does not prove that the original worker has died.
    """

    if stale_seconds < MIN_STALE_SECONDS:
        raise ValueError(
            "Stale threshold must be at least 300 seconds."
        )

    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(
            "Limit must be between 1 and 1000."
        )

    cutoff = timezone.now() - timedelta(
        seconds=stale_seconds
    )

    jobs = ProcessingJob.objects.filter(
        status=ProcessingJob.Status.RUNNING,
        job_type=ProcessingJob.JobType.NOTICE_DETECTION,
        page__isnull=True,
        document__status=SourceDocument.Status.PROCESSING,
        execution_token__isnull=False,
        heartbeat_at__isnull=False,
        heartbeat_at__lte=cutoff,
        ownership_revoked_at__isnull=True,
    )

    if document_id is not None:
        jobs = jobs.filter(
            document_id=document_id
        )

    return list(
        jobs.select_related("document")
        .order_by("heartbeat_at", "id")[:limit]
    )


def inspect_abandoned_jobs(
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    document_id=None,
    limit=DEFAULT_LIMIT,
):
    jobs = get_abandoned_jobs(
        stale_seconds=stale_seconds,
        document_id=document_id,
        limit=limit,
    )

    now = timezone.now()

    results = []

    for job in jobs:
        results.append({
            "job_id": job.id,
            "document_id": job.document_id,
            "document_title": job.document.title,
            "job_status": job.status,
            "document_status": job.document.status,
            "worker_hostname": job.worker_hostname,
            "heartbeat_at": job.heartbeat_at.isoformat(),
            "heartbeat_age_seconds": int(
                (now - job.heartbeat_at).total_seconds()
            ),
            "retry_count": job.retry_count,
            "max_retries": job.max_retries,
            "reason": "heartbeat_expired",
            "worker_death_confirmed": False,
        })

    return {
        "read_only": True,
        "stale_seconds": stale_seconds,
        "selected": len(results),
        "results": results,
    }
