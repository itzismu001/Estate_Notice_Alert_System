from django.db import transaction
from django.utils import timezone

from collection.models import CollectionRun


class CollectionLifecycleError(Exception):
    """Invalid collection lifecycle operation."""


@transaction.atomic
def claim_collection_run(collection_run_id):
    """
    Atomically claim a pending collection run.

    Returns:
        (collection_run, claimed)
    """

    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .get(pk=collection_run_id)
    )

    if collection_run.status != CollectionRun.Status.PENDING:

        return collection_run, False

    collection_run.status = (
        CollectionRun.Status.RUNNING
    )

    collection_run.execution_started_at = (
        timezone.now()
    )

    collection_run.finished_at = None

    collection_run.error_message = ""

    collection_run.save(
        update_fields=[
            "status",
            "execution_started_at",
            "finished_at",
            "error_message",
        ]
    )

    return collection_run, True


def determine_collection_status(successful, failed):
    """
    Validate collection counts and determine
    the final collection status.
    """

    if (
        type(successful) is not int
        or type(failed) is not int
    ):

        raise CollectionLifecycleError(
            "Collection counts must be integers."
        )

    if successful < 0 or failed < 0:

        raise CollectionLifecycleError(
            "Collection counts cannot be negative."
        )

    if successful + failed == 0:

        raise CollectionLifecycleError(
            "A collection run cannot finish "
            "without results."
        )

    if failed == 0:

        return CollectionRun.Status.COMPLETED

    if successful == 0:

        return CollectionRun.Status.FAILED

    return CollectionRun.Status.PARTIAL


@transaction.atomic
def finalize_collection_run(
    collection_run_id,
    *,
    successful,
    failed,
    error_message="",
):
    """
    Finalize a running collection run exactly once
    at the database state-transition level.
    """

    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .get(pk=collection_run_id)
    )

    if collection_run.status != CollectionRun.Status.RUNNING:

        raise CollectionLifecycleError(
            "Only a running collection run "
            "can be finalized."
        )

    final_status = determine_collection_status(
        successful,
        failed,
    )

    collection_run.status = final_status

    collection_run.total_documents = (
        successful + failed
    )

    collection_run.successful_documents = (
        successful
    )

    collection_run.failed_documents = failed

    collection_run.finished_at = timezone.now()

    collection_run.error_message = (
        ""
        if failed == 0
        else str(error_message)
    )

    collection_run.save(
        update_fields=[
            "status",
            "total_documents",
            "successful_documents",
            "failed_documents",
            "finished_at",
            "error_message",
        ]
    )

    return collection_run
