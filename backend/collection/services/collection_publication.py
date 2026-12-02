from django.db import transaction

from collection.models import CollectionRun


@transaction.atomic
def record_collection_publication_failure(
    collection_run_id,
    error,
):
    """
    Record a publication failure without overwriting
    a collection already claimed by a worker.

    Keep pending requests recoverable because a
    publication exception does not prove that the
    broker rejected the message.
    """

    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .get(pk=collection_run_id)
    )

    if (
        collection_run.status
        != CollectionRun.Status.PENDING
    ):
        return collection_run, False

    collection_run.error_message = (
        "Collection task publication outcome unknown: "
        "Broker submission could not be confirmed. "
        "The persistent request remains recoverable."
    )

    collection_run.save(
        update_fields=["error_message"]
    )

    return collection_run, True
