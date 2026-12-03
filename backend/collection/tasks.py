import logging

from datetime import date

from celery import shared_task

from django.db import connection, transaction
from django.utils import timezone

from collection.services.collection_heartbeat_worker import (
    CollectionHeartbeatWorker,
)

from collection.models import CollectionRun

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


from collection.services.collection_runner import (
    execute_claimed_collection_run,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_payload_loader import (
    CollectionPayloadError,
    load_manual_collection_payload,
)

from sources.models import Source


logger = logging.getLogger(__name__)


def collection_result(collection_run):

    return {
        "collection_run_id": collection_run.id,
        "status": collection_run.status,
        "total_documents": (
            collection_run.total_documents
        ),
        "successful_documents": (
            collection_run.successful_documents
        ),
        "failed_documents": (
            collection_run.failed_documents
        ),
    }


@shared_task(
    bind=True,
    name="collection.execute_collection_run",
)
def execute_collection_run_task(
    self,
    collection_run_id,
    pdf_list=None,
):
    """
    Execute a persisted manual collection request.

    Legacy task arguments remain temporarily supported
    for backward compatibility.
    """

    collection_run = CollectionRun.objects.get(
        pk=collection_run_id
    )

    if (
        collection_run.status
        != CollectionRun.Status.PENDING
    ):

        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "collection_run_not_pending",
        }

    if (
        collection_run.request_type
        == CollectionRun.RequestType.LEGACY
        and pdf_list is None
    ):

        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "legacy_payload_unavailable",
        }

    if (
        collection_run.request_type
        == CollectionRun.RequestType.SCHEDULED
    ):

        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "incorrect_collection_task",
        }

    heartbeat_enabled = (
        not connection.in_atomic_block
        and connection.get_autocommit()
    )

    collection_run, claimed = claim_collection_run(
        collection_run_id,
        worker_hostname=getattr(
            self.request, "hostname", ""
        ) or "",
        celery_task_id=getattr(
            self.request, "id", ""
        ) or "",
        heartbeat_enabled=heartbeat_enabled,
    )

    if not claimed:

        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "collection_run_not_pending",
        }

    execution_token = collection_run.execution_token

    if not heartbeat_enabled:
        # Synchronous callers inside an existing transaction
        # cannot expose their uncommitted claim to a separate
        # heartbeat database connection.
        return _execute_manual_collection(
            collection_run,
            pdf_list,
        )

    with CollectionHeartbeatWorker(
        collection_run_id=collection_run.id,
        execution_token=execution_token,
    ):
        return _execute_manual_collection(
            collection_run,
            pdf_list,
        )


def _execute_manual_collection(
    collection_run,
    pdf_list,
):
    execution_token = collection_run.execution_token

    prepared_pdf_list = []

    try:

        if (
            collection_run.request_type
            == CollectionRun.RequestType.MANUAL
        ):

            # Persisted data is authoritative.
            # Ignore externally supplied task payloads.

            pdf_list = load_manual_collection_payload(
                collection_run
            )

        if not isinstance(pdf_list, list):

            raise CollectionPayloadError(
                "Collection PDF list must be a list."
            )

        for pdf in pdf_list:

            if not isinstance(pdf, dict):

                raise CollectionPayloadError(
                    "Invalid PDF request entry."
                )

            source = Source.objects.get(
                id=pdf["source_id"],
                is_active=True,
            )

            publication_date = (
                date.fromisoformat(
                    pdf["publication_date"]
                )
                if pdf.get("publication_date")
                else None
            )

            prepared_pdf_list.append({
                "source": source,
                "pdf_url": pdf["pdf_url"],
                "title": pdf["title"],
                "publication_date": publication_date,
            })

    except CollectionExecutionOwnershipLost:
        raise

    except Exception as error:

        failed_count = (
            max(len(pdf_list), 1)
            if isinstance(pdf_list, list)
            else 1
        )

        finalize_collection_run(
            collection_run.id,
            execution_token=execution_token,
            successful=0,
            failed=failed_count,
            error_message=(
                f"Collection preparation failed: {error}"
            ),
        )

        raise

    result = execute_claimed_collection_run(
        collection_run,
        prepared_pdf_list,
        auto_dispatch=True,
    )

    return collection_result(result)


@shared_task(
    name="collection.fetch_and_register_indupaper_daily"
)
def fetch_and_register_indupaper_daily():
    """
    Persist a scheduled collection request before
    publishing its execution task.
    """

    from django.db import connection

    from collection.services.collection_requests import (
        create_scheduled_collection_request,
    )

    from collection.services.collection_publication import (
        record_collection_publication_failure,
    )

    if (
        connection.in_atomic_block
        or not connection.get_autocommit()
    ):
        raise RuntimeError(
            "Scheduled collection publication requires "
            "an autocommit context."
        )

    today = timezone.localdate()

    source = Source.objects.get(
        name="Hindustan Times Delhi",
        source_type=Source.SourceType.NEWSPAPER,
        is_active=True,
    )

    collection_run = create_scheduled_collection_request(
        source_id=source.id,
        publication_date=today,
    )

    try:

        execute_scheduled_collection_task.delay(
            collection_run.id
        )

    except Exception as error:

        collection_run, recorded = (
            record_collection_publication_failure(
                collection_run.id,
                error,
            )
        )

        logger.warning(
            "Scheduled collection publication outcome "
            "unknown for run %s",
            collection_run.id,
        )

        return {
            **collection_result(collection_run),
            "publication_outcome": "UNKNOWN",
            "publication_failure_recorded": recorded,
        }

    collection_run.refresh_from_db()

    return {
        **collection_result(collection_run),
        "publication_outcome": "RETURNED_SUCCESSFULLY",
    }


@shared_task(
    bind=True,
    name="collection.execute_scheduled_collection",
)
def execute_scheduled_collection_task(
    self,
    collection_run_id,
):
    """
    Execute a persistent scheduled collection request
    using its stored database payload.
    """

    collection_run = CollectionRun.objects.get(
        pk=collection_run_id
    )

    if (
        collection_run.request_type
        != CollectionRun.RequestType.SCHEDULED
    ):
        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "incorrect_collection_task",
        }

    heartbeat_enabled = (
        not connection.in_atomic_block
        and connection.get_autocommit()
    )

    collection_run, claimed = claim_collection_run(
        collection_run_id,
        worker_hostname=getattr(
            self.request, "hostname", ""
        ) or "",
        celery_task_id=getattr(
            self.request, "id", ""
        ) or "",
        heartbeat_enabled=heartbeat_enabled,
    )

    if not claimed:
        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "collection_run_not_pending",
        }

    execution_token = collection_run.execution_token

    if not heartbeat_enabled:
        return _execute_scheduled_collection(
            collection_run
        )

    with CollectionHeartbeatWorker(
        collection_run_id=collection_run.id,
        execution_token=execution_token,
    ):
        return _execute_scheduled_collection(
            collection_run
        )


def _execute_scheduled_collection(collection_run):

    from collection.services.collection_payload_loader import (
        load_scheduled_collection_payload,
    )

    from collection.services.indupaper_fetcher import (
        run,
        URL,
    )

    from collection.services.local_pdf_registrar import (
        register_local_pdf,
    )

    execution_token = collection_run.execution_token

    local_pdf_path = None

    try:

        payload = load_scheduled_collection_payload(
            collection_run
        )

        publication_date = date.fromisoformat(
            payload["publication_date"]
        )

        today = timezone.localdate()

        # Never substitute an old edition date
        # for the actual current date.

        if publication_date != today:
            raise CollectionPayloadError(
                "Requested newspaper edition is not "
                "supported by the current collector. "
                f"Requested: {publication_date}; "
                f"current date: {today}."
            )

        source = Source.objects.get(
            pk=payload["source_id"],
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        with transaction.atomic():
            lock_collection_execution_owner(
                collection_run_id=collection_run.id,
                execution_token=execution_token,
            )

        local_pdf_path = run(
            newspaper=source.name,
            edition_date=publication_date,
            today=today,
        )

        document, duplicate = register_local_pdf(
            source=source,
            collection_run=collection_run,
            local_pdf_path=local_pdf_path,
            title=f"{source.name} - {publication_date}",
            publication_date=publication_date,
            source_url=URL,
            auto_dispatch=True,
            execution_token=execution_token,
        )

    except CollectionExecutionOwnershipLost:
        raise

    except Exception as error:

        finalize_collection_run(
            collection_run.id,
            execution_token=execution_token,
            successful=0,
            failed=1,
            error_message=str(error),
        )

        raise

    finally:

        if local_pdf_path is not None:

            try:
                local_pdf_path.unlink(
                    missing_ok=True
                )

            except OSError:
                logger.exception(
                    "Could not remove staging PDF "
                    "for collection run %s",
                    collection_run.id,
                )

    collection_run = finalize_collection_run(
        collection_run.id,
        execution_token=execution_token,
        successful=1,
        failed=0,
    )

    return {
        **collection_result(collection_run),
        "document_id": document.id,
        "duplicate": duplicate,
    }
