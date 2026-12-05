import logging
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


logger = logging.getLogger(__name__)


def calculate_retry_delay(attempt_count):
    """Calculate exponential retry delay in seconds."""

    return min(
        30 * (2 ** max(attempt_count - 1, 0)),
        900,
    )


def publish_processing_task(dispatch):
    """Publish a task using its persistent identity."""

    from documents.tasks import process_source_document_task

    return process_source_document_task.apply_async(
        args=[dispatch.document_id],
        kwargs={"dispatch_id": dispatch.id},
        task_id=dispatch.celery_task_id,
        retry=False,
    )


def build_submission_result(
    dispatch,
    *,
    publication_outcome,
    reason,
    state_updated=False,
    attempted_number=None,
):
    return {
        "dispatch_id": dispatch.id,
        "document_id": dispatch.document_id,
        "publication_outcome": publication_outcome,
        "publication_succeeded": (
            publication_outcome == "returned_successfully"
        ),
        "current_status": dispatch.status,
        "state_updated": state_updated,
        "attempted_number": attempted_number,
        "attempt_count": dispatch.attempt_count,
        "reason": reason,
    }


def submit_processing_dispatch_detailed(dispatch_id):
    """Report publication and database outcomes separately."""

    if transaction.get_connection().in_atomic_block:
        raise RuntimeError(
            "Dispatch submission must run outside "
            "an existing database transaction."
        )

    document_id = (
        ProcessingDispatch.objects
        .values_list("document_id", flat=True)
        .get(pk=dispatch_id)
    )

    with transaction.atomic():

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

        if dispatch.status not in (
            ProcessingDispatch.Status.PENDING,
            ProcessingDispatch.Status.RETRY_WAIT,
        ):
            return build_submission_result(
                dispatch,
                publication_outcome="not_attempted",
                reason="status_not_eligible",
            )

        now = timezone.now()

        if (
            dispatch.next_retry_at
            and dispatch.next_retry_at > now
        ):
            return build_submission_result(
                dispatch,
                publication_outcome="not_attempted",
                reason="retry_not_due",
            )

        retry_state = get_processing_retry_state(document)

        if (
            document.status != SourceDocument.Status.DOWNLOADED
            or not retry_state["allowed"]
        ):
            dispatch.status = ProcessingDispatch.Status.CANCELLED
            dispatch.next_retry_at = None
            dispatch.error_message = (
                "Document is no longer eligible for processing."
            )
            dispatch.save()

            return build_submission_result(
                dispatch,
                publication_outcome="not_attempted",
                reason="document_not_eligible",
                state_updated=True,
            )

        if dispatch.attempt_count >= dispatch.max_attempts:

            dispatch.status = ProcessingDispatch.Status.EXHAUSTED
            dispatch.next_retry_at = None
            dispatch.save()

            return build_submission_result(
                dispatch,
                publication_outcome="not_attempted",
                reason="maximum_attempts_reached",
                state_updated=True,
            )

        dispatch.status = ProcessingDispatch.Status.SUBMITTING
        dispatch.attempt_count += 1
        dispatch.last_attempt_at = now
        dispatch.next_retry_at = None
        dispatch.save()

        current_attempt = dispatch.attempt_count

    # Contact Redis outside the database transaction.

    try:
        publish_processing_task(dispatch)

    except Exception as error:

        logger.warning(
            "Dispatch %s submission attempt %s failed (%s)",
            dispatch_id,
            current_attempt,
            type(error).__name__,
        )

        with transaction.atomic():

            dispatch = (
                ProcessingDispatch.objects
                .select_for_update()
                .get(pk=dispatch_id)
            )

            if (
                dispatch.status
                != ProcessingDispatch.Status.SUBMITTING
                or dispatch.attempt_count != current_attempt
            ):
                return build_submission_result(
                    dispatch,
                    publication_outcome="unknown",
                    reason="submission_state_changed",
                    attempted_number=current_attempt,
                )

            dispatch.error_message = (
                f"Broker submission failed ({type(error).__name__})."
            )

            if dispatch.attempt_count >= dispatch.max_attempts:

                dispatch.status = (
                    ProcessingDispatch.Status.EXHAUSTED
                )
                dispatch.next_retry_at = None

            else:

                dispatch.status = (
                    ProcessingDispatch.Status.RETRY_WAIT
                )

                delay = calculate_retry_delay(
                    dispatch.attempt_count
                )

                dispatch.next_retry_at = (
                    timezone.now()
                    + timedelta(seconds=delay)
                )

            dispatch.save()

            return build_submission_result(
                dispatch,
                publication_outcome="unknown",
                reason="publication_exception",
                state_updated=True,
                attempted_number=current_attempt,
            )

    with transaction.atomic():

        dispatch = (
            ProcessingDispatch.objects
            .select_for_update()
            .get(pk=dispatch_id)
        )

        if (
            dispatch.status
            == ProcessingDispatch.Status.SUBMITTING
            and dispatch.attempt_count == current_attempt
        ):

            dispatch.status = (
                ProcessingDispatch.Status.SUBMITTED
            )

            dispatch.submitted_at = timezone.now()
            dispatch.next_retry_at = None
            dispatch.error_message = ""
            dispatch.save()

            result = build_submission_result(
                dispatch,
                publication_outcome="returned_successfully",
                reason="submission_recorded",
                state_updated=True,
                attempted_number=current_attempt,
            )

        else:

            result = build_submission_result(
                dispatch,
                publication_outcome="returned_successfully",
                reason="submission_state_changed",
                attempted_number=current_attempt,
            )

    logger.info(
        "Dispatch %s publication=%s status=%s reason=%s",
        dispatch_id,
        result["publication_outcome"],
        result["current_status"],
        result["reason"],
    )

    return result


def submit_processing_dispatch(dispatch_id):
    """Compatibility wrapper reporting publication success."""

    result = submit_processing_dispatch_detailed(dispatch_id)

    return result["publication_succeeded"]
