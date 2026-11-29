from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from documents.models import (
    ProcessingDispatch,
    SourceDocument,
)

from documents.services.processing_retry import (
    get_processing_retry_state,
)

from documents.services.dispatch_submission import (
    calculate_retry_delay,
)


DEFAULT_STALE_SECONDS = 120


def validate_stale_seconds(stale_seconds):

    if stale_seconds < 120:
        raise ValueError(
            "Stale threshold must be at least 120 seconds."
        )


def get_interrupted_dispatches(
    *,
    document_id=None,
    stale_seconds=DEFAULT_STALE_SECONDS,
    limit=50,
):
    """Find potentially interrupted submission requests."""

    validate_stale_seconds(stale_seconds)

    if not 1 <= limit <= 1000:
        raise ValueError(
            "Limit must be between 1 and 1000."
        )

    cutoff = timezone.now() - timedelta(
        seconds=stale_seconds
    )

    queryset = ProcessingDispatch.objects.filter(
        status=ProcessingDispatch.Status.SUBMITTING,
    ).filter(
        Q(last_attempt_at__lte=cutoff)
        |
        Q(
            last_attempt_at__isnull=True,
            updated_at__lte=cutoff,
        )
    )

    if document_id is not None:
        queryset = queryset.filter(
            document_id=document_id
        )

    return list(
        queryset.order_by(
            "created_at",
            "id",
        )[:limit]
    )


@transaction.atomic
def recover_interrupted_dispatch(
    dispatch_id,
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    dry_run=True,
):
    """Recover a potentially interrupted submission."""

    validate_stale_seconds(stale_seconds)

    document_id = (
        ProcessingDispatch.objects
        .values_list("document_id", flat=True)
        .get(pk=dispatch_id)
    )

    # Preserve the existing lock order.
    document = (
        SourceDocument.objects
        .select_for_update()
        .get(pk=document_id)
    )

    dispatch = (
        ProcessingDispatch.objects
        .select_for_update()
        .get(pk=dispatch_id)
    )

    result = {
        "dispatch_id": dispatch.id,
        "document_id": document.id,
        "previous_status": dispatch.status,
        "current_status": dispatch.status,
        "attempt_count": dispatch.attempt_count,
        "max_attempts": dispatch.max_attempts,
        "celery_task_id": dispatch.celery_task_id,
        "dry_run": dry_run,
        "changed": False,
    }

    if dispatch.status != ProcessingDispatch.Status.SUBMITTING:

        result["action"] = "skipped"
        result["reason"] = "status_changed"

        return result

    now = timezone.now()

    cutoff = now - timedelta(
        seconds=stale_seconds
    )

    reference_time = (
        dispatch.last_attempt_at
        or dispatch.updated_at
    )

    if reference_time > cutoff:

        result["action"] = "skipped"
        result["reason"] = "submission_not_stale"

        return result

    retry_state = get_processing_retry_state(document)

    next_retry_at = None

    if (
        document.status != SourceDocument.Status.DOWNLOADED
        or not retry_state["allowed"]
    ):

        target_status = (
            ProcessingDispatch.Status.CANCELLED
        )

        reason = "document_not_eligible"

    elif dispatch.attempt_count >= dispatch.max_attempts:

        target_status = (
            ProcessingDispatch.Status.EXHAUSTED
        )

        reason = "submission_attempts_exhausted"

    else:

        target_status = (
            ProcessingDispatch.Status.RETRY_WAIT
        )

        reason = "interrupted_submission"

        delay = calculate_retry_delay(
            dispatch.attempt_count
        )

        next_retry_at = now + timedelta(
            seconds=delay
        )

    result["target_status"] = target_status
    result["reason"] = reason

    result["next_retry_at"] = (
        next_retry_at.isoformat()
        if next_retry_at
        else None
    )

    if dry_run:

        result["action"] = "would_recover"

        return result

    dispatch.status = target_status
    dispatch.next_retry_at = next_retry_at

    dispatch.error_message = (
        "Submission recovery: publication outcome "
        f"unknown. Reason: {reason}."
    )

    dispatch.save(
        update_fields=[
            "status",
            "next_retry_at",
            "error_message",
            "updated_at",
        ]
    )

    result["current_status"] = dispatch.status
    result["action"] = "recovered"
    result["changed"] = True

    return result
