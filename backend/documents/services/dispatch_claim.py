from django.db import transaction
from django.utils import timezone

from documents.models import ProcessingDispatch

from documents.services.dispatch_requests import (
    ACTIVE_DISPATCH_STATUSES,
)


CLAIMABLE_STATUSES = (
    ProcessingDispatch.Status.SUBMITTING,
    ProcessingDispatch.Status.SUBMITTED,
    ProcessingDispatch.Status.RETRY_WAIT,
)


def validate_processing_dispatch(
    document,
    dispatch_id,
    task_id,
):
    """
    Validate a dispatch while the caller holds the
    document lock inside an atomic transaction.

    Returns:
        (dispatch, rejection_reason)
    """

    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError(
            "Dispatch validation requires a transaction."
        )

    if not dispatch_id or not task_id:
        return None, "missing_dispatch_identity"

    dispatch = (
        ProcessingDispatch.objects
        .select_for_update()
        .filter(
            pk=dispatch_id,
            document=document,
        )
        .first()
    )

    if dispatch is None:
        return None, "dispatch_not_found"

    if dispatch.celery_task_id != task_id:
        return None, "task_identity_mismatch"

    if dispatch.status == ProcessingDispatch.Status.CONSUMED:
        return None, "dispatch_already_consumed"

    if dispatch.status not in CLAIMABLE_STATUSES:
        return None, "dispatch_not_claimable"

    if dispatch.attempt_count < 1:
        return None, "dispatch_not_attempted"

    return dispatch, None


def consume_processing_dispatch(dispatch):
    """
    Consume a validated dispatch in the same transaction
    that creates the processing job.
    """

    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError(
            "Dispatch consumption requires a transaction."
        )

    dispatch.status = ProcessingDispatch.Status.CONSUMED
    dispatch.consumed_at = timezone.now()
    dispatch.next_retry_at = None
    dispatch.error_message = ""

    dispatch.save(
        update_fields=[
            "status",
            "consumed_at",
            "next_retry_at",
            "error_message",
            "updated_at",
        ]
    )


def has_active_processing_dispatch(document):
    return ProcessingDispatch.objects.filter(
        document=document,
        status__in=ACTIVE_DISPATCH_STATUSES,
    ).exists()
