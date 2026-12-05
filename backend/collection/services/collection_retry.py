from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)


DEFAULT_MAX_RETRIES = 3


def get_collection_retry_state(
    collection_run,
    *,
    assume_abandoned_attempt_id=None,
):
    """
    Calculate collection retry eligibility from
    persistent execution attempt history.

    This function does not modify database records.

    Callers must lock the collection run before
    using the result to create a replacement attempt.
    """

    attempts = (
        CollectionExecutionAttempt.objects
        .filter(collection_run=collection_run)
    )

    latest = attempts.order_by(
        "-retry_count",
        "-id",
    ).first()

    if assume_abandoned_attempt_id is not None:

        if (
            latest is None
            or latest.id != assume_abandoned_attempt_id
            or latest.status
            != CollectionExecutionAttempt.Status.RUNNING
            or collection_run.status
            != CollectionRun.Status.RUNNING
            or latest.execution_token
            != collection_run.execution_token
        ):
            raise ValueError(
                "Projected abandonment requires "
                "the current running execution attempt."
            )

    def result(
        allowed,
        retry_count,
        max_retries,
        reason,
    ):

        return {
            "allowed": allowed,
            "retry_count": retry_count,
            "max_retries": max_retries,
            "previous_attempt_id": (
                latest.id if latest else None
            ),
            "reason": reason,
        }

    if latest is None:

        initial_allowed = (
            collection_run.status
            == CollectionRun.Status.PENDING
            and collection_run.execution_token is None
            and collection_run.execution_started_at is None
            and collection_run.ownership_revoked_at is None
        )

        return result(
            initial_allowed,
            0,
            DEFAULT_MAX_RETRIES,
            (
                "initial_attempt"
                if initial_allowed
                else "missing_execution_history"
            ),
        )

    active_attempts = attempts.filter(
        status=CollectionExecutionAttempt.Status.RUNNING,
    )

    if assume_abandoned_attempt_id is not None:

        active_attempts = active_attempts.exclude(
            pk=assume_abandoned_attempt_id,
        )

    if active_attempts.exists():

        return result(
            False,
            latest.retry_count,
            latest.max_retries,
            "active_collection_attempt",
        )

    if (
        collection_run.request_type
        == CollectionRun.RequestType.LEGACY
    ):

        return result(
            False,
            latest.retry_count,
            latest.max_retries,
            "legacy_payload_unavailable",
        )

    if collection_run.request_payload is None:

        return result(
            False,
            latest.retry_count,
            latest.max_retries,
            "persistent_payload_missing",
        )

    previous_status = latest.status

    if assume_abandoned_attempt_id is not None:

        previous_status = (
            CollectionExecutionAttempt.Status.ABANDONED
        )

    if (
        previous_status
        != CollectionExecutionAttempt.Status.ABANDONED
    ):

        return result(
            False,
            latest.retry_count,
            latest.max_retries,
            "previous_attempt_not_abandoned",
        )

    if (
        assume_abandoned_attempt_id is None
        and collection_run.status
        != CollectionRun.Status.PENDING
    ):

        return result(
            False,
            latest.retry_count,
            latest.max_retries,
            "collection_run_not_pending",
        )

    next_retry_count = latest.retry_count + 1

    allowed = (
        next_retry_count <= latest.max_retries
    )

    return result(
        allowed,
        next_retry_count,
        latest.max_retries,
        (
            "retry_available"
            if allowed
            else "maximum_retries_reached"
        ),
    )
