import logging

from django.db.models import Q
from django.utils import timezone

from documents.models import ProcessingDispatch

from documents.services.dispatch_submission import (
    submit_processing_dispatch_detailed,
)


logger = logging.getLogger(__name__)


def get_due_dispatches(
    *,
    document_id=None,
    limit=50,
):
    """
    Return pending dispatches and retries that are due.

    This function does not modify database records.
    """

    if limit < 1 or limit > 1000:
        raise ValueError(
            "Limit must be between 1 and 1000."
        )

    now = timezone.now()

    queryset = ProcessingDispatch.objects.filter(
        Q(
            status=ProcessingDispatch.Status.PENDING,
            next_retry_at__isnull=True,
        )
        |
        Q(
            status__in=[
                ProcessingDispatch.Status.PENDING,
                ProcessingDispatch.Status.RETRY_WAIT,
            ],
            next_retry_at__lte=now,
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


def recover_due_dispatches(
    *,
    document_id=None,
    limit=50,
    dry_run=True,
):
    """
    Recover eligible queue submission requests.

    Dry-run mode is enabled by default.

    Processing jobs are not created directly by
    this recovery service.
    """

    dispatches = get_due_dispatches(
        document_id=document_id,
        limit=limit,
    )

    report = {
        "dry_run": dry_run,
        "selected": len(dispatches),
        "attempted": 0,
        "submitted": 0,
        "not_submitted": 0,
        "publication_returned": 0,
        "publication_unknown": 0,
        "publication_not_attempted": 0,
        "submission_recorded": 0,
        "state_changed": 0,
        "errors": 0,
        "results": [],
    }

    for dispatch in dispatches:

        result = {
            "dispatch_id": dispatch.id,
            "document_id": dispatch.document_id,
            "previous_status": dispatch.status,
            "attempt_count": dispatch.attempt_count,
            "max_attempts": dispatch.max_attempts,
            "next_retry_at": (
                dispatch.next_retry_at.isoformat()
                if dispatch.next_retry_at
                else None
            ),
        }

        if dry_run:

            result["action"] = "would_attempt_submission"

            report["results"].append(result)

            continue

        report["attempted"] += 1

        try:

            submitted = submit_processing_dispatch_detailed(
                dispatch.id
            )

            dispatch.refresh_from_db()

            result["publication_outcome"] = submitted["publication_outcome"]
            result["submission_reason"] = submitted["reason"]
            result["state_updated"] = submitted["state_updated"]

            outcome = submitted["publication_outcome"]
            reason = submitted["reason"]

            outcome_counters = {
                "returned_successfully": "publication_returned",
                "unknown": "publication_unknown",
                "not_attempted": "publication_not_attempted",
            }

            report[outcome_counters[outcome]] += 1

            if reason == "submission_recorded":
                report["submission_recorded"] += 1

            if reason == "submission_state_changed":
                report["state_changed"] += 1

            result["submission_status"] = submitted["current_status"]

            if submitted["publication_succeeded"]:

                report["submitted"] += 1
                result["action"] = (
                    "submitted"
                    if dispatch.status == ProcessingDispatch.Status.SUBMITTED
                    else "publication_returned_successfully"
                )

            else:

                report["not_submitted"] += 1
                result["action"] = "not_submitted"

            result["current_status"] = dispatch.status

            result["attempt_count"] = (
                dispatch.attempt_count
            )

            result["next_retry_at"] = (
                dispatch.next_retry_at.isoformat()
                if dispatch.next_retry_at
                else None
            )

        except Exception as error:

            report["errors"] += 1

            result["action"] = "error"
            result["error"] = type(error).__name__

            logger.exception(
                "Recovery failed for dispatch %s",
                dispatch.id,
            )

        report["results"].append(result)

    return report
