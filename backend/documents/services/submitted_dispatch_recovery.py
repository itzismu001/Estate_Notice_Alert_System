from datetime import timedelta

from django.db import transaction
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


DEFAULT_STALE_SECONDS = 3600


def validate_stale_seconds(stale_seconds):

    if stale_seconds < DEFAULT_STALE_SECONDS:
        raise ValueError(
            "Submitted dispatch threshold must be "
            "at least 3600 seconds."
        )


def get_stale_submitted_dispatches(
    *,
    document_id=None,
    stale_seconds=DEFAULT_STALE_SECONDS,
    limit=50,
):
    """Find old submitted dispatches for investigation."""

    validate_stale_seconds(stale_seconds)

    if not 1 <= limit <= 1000:
        raise ValueError(
            "Limit must be between 1 and 1000."
        )

    cutoff = timezone.now() - timedelta(
        seconds=stale_seconds
    )

    queryset = ProcessingDispatch.objects.filter(
        status=ProcessingDispatch.Status.SUBMITTED,
        submitted_at__lte=cutoff,
    )

    if document_id is not None:
        queryset = queryset.filter(
            document_id=document_id
        )

    return list(
        queryset.order_by(
            "submitted_at",
            "id",
        )[:limit]
    )


@transaction.atomic
def recover_submitted_dispatch(
    dispatch_id,
    *,
    stale_seconds=DEFAULT_STALE_SECONDS,
    dry_run=True,
    confirm_recovery=False,
):
    """Recover an investigated, potentially lost dispatch."""

    validate_stale_seconds(stale_seconds)

    if not dry_run and not confirm_recovery:
        raise ValueError(
            "Explicit administrator confirmation is required."
        )

    document_id = (
        ProcessingDispatch.objects
        .values_list("document_id", flat=True)
        .get(pk=dispatch_id)
    )

    # Maintain document-first lock ordering.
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
        "document_status": document.status,
        "previous_status": dispatch.status,
        "current_status": dispatch.status,
        "celery_task_id": dispatch.celery_task_id,
        "attempt_count": dispatch.attempt_count,
        "max_attempts": dispatch.max_attempts,
        "submitted_at": (
            dispatch.submitted_at.isoformat()
            if dispatch.submitted_at
            else None
        ),
        "dry_run": dry_run,
        "changed": False,
        "message_loss_confirmed": False,
    }

    if dispatch.status != ProcessingDispatch.Status.SUBMITTED:

        result["action"] = "skipped"
        result["reason"] = "status_changed"

        return result

    if dispatch.submitted_at is None:

        result["action"] = "skipped"
        result["reason"] = "missing_submission_timestamp"

        return result

    now = timezone.now()

    cutoff = now - timedelta(
        seconds=stale_seconds
    )

    if dispatch.submitted_at > cutoff:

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

        reason = "suspected_lost_submission"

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
        "Submitted dispatch recovery authorized by "
        "administrator. Broker message loss is unverified. "
        f"Reason: {reason}."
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
