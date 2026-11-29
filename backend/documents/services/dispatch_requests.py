from uuid import uuid4

from django.db import transaction

from documents.models import (
    ProcessingDispatch,
    SourceDocument,
)

from documents.services.processing_retry import (
    get_processing_retry_state,
)


ACTIVE_DISPATCH_STATUSES = (
    ProcessingDispatch.Status.PENDING,
    ProcessingDispatch.Status.SUBMITTING,
    ProcessingDispatch.Status.SUBMITTED,
    ProcessingDispatch.Status.RETRY_WAIT,
)


@transaction.atomic
def create_processing_dispatch(document_id):
    """
    Persist a processing request without contacting Redis.

    Returns:
        (dispatch, created)

    Ineligible documents return (None, False).
    """

    document = (
        SourceDocument.objects
        .select_for_update()
        .get(pk=document_id)
    )

    if document.status != SourceDocument.Status.DOWNLOADED:
        return None, False

    retry_state = get_processing_retry_state(document)

    if not retry_state["allowed"]:
        return None, False

    existing_dispatch = (
        ProcessingDispatch.objects
        .filter(
            document=document,
            status__in=ACTIVE_DISPATCH_STATUSES,
        )
        .first()
    )

    if existing_dispatch is not None:
        return existing_dispatch, False
    latest_dispatch = (
        ProcessingDispatch.objects
        .filter(document=document)
        .order_by("-id")
        .first()
    )

    if (
        latest_dispatch is not None
        and latest_dispatch.status
        == ProcessingDispatch.Status.EXHAUSTED
    ):
        return None, False
    dispatch = ProcessingDispatch.objects.create(
        document=document,
        status=ProcessingDispatch.Status.PENDING,
        celery_task_id=str(uuid4()),
        attempt_count=0,
        max_attempts=5,
    )

    return dispatch, True
