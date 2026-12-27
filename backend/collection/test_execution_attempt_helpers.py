from django.db import transaction
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)


@transaction.atomic
def simulate_replacement_attempt(
    collection_run_id,
    replacement_token,
):
    collection_run = (
        CollectionRun.objects
        .select_for_update()
        .get(pk=collection_run_id)
    )

    original_attempt = (
        CollectionExecutionAttempt.objects
        .select_for_update()
        .get(
            collection_run=collection_run,
            execution_token=collection_run.execution_token,
            status=CollectionExecutionAttempt.Status.RUNNING,
        )
    )

    assert collection_run.status == CollectionRun.Status.RUNNING

    next_retry = original_attempt.retry_count + 1

    assert next_retry <= original_attempt.max_retries

    now = timezone.now()

    original_attempt.status = (
        CollectionExecutionAttempt.Status.ABANDONED
    )

    original_attempt.finished_at = now
    original_attempt.ownership_revoked_at = now

    original_attempt.error_message = (
        "Simulated abandoned execution for testing."
    )

    original_attempt.save(
        update_fields=[
            "status",
            "finished_at",
            "ownership_revoked_at",
            "error_message",
            "updated_at",
        ]
    )

    collection_run.execution_token = replacement_token
    collection_run.execution_started_at = now
    collection_run.ownership_revoked_at = None
    collection_run.finished_at = None

    collection_run.save(
        update_fields=[
            "execution_token",
            "execution_started_at",
            "ownership_revoked_at",
            "finished_at",
        ]
    )

    replacement_attempt = (
        CollectionExecutionAttempt.objects.create(
            collection_run=collection_run,
            execution_token=replacement_token,
            retry_count=next_retry,
            max_retries=original_attempt.max_retries,
            status=CollectionExecutionAttempt.Status.RUNNING,
            worker_hostname=collection_run.worker_hostname,
            celery_task_id=collection_run.celery_task_id,
            heartbeat_enabled=collection_run.heartbeat_enabled,
            heartbeat_at=collection_run.heartbeat_at,
            started_at=now,
        )
    )

    return replacement_attempt
