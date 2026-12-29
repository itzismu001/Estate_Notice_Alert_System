import logging

from datetime import date
from zoneinfo import ZoneInfo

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
from collection.services.collection_dispatch_requests import (
    create_collection_dispatch,
    publish_collection_dispatch,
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
    acks_late=True,
    reject_on_worker_lost=True,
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
        dispatch_task_id=getattr(self.request, "id", None),
        require_dispatch=(collection_run.request_type != CollectionRun.RequestType.LEGACY and not getattr(self.request, "called_directly", False)),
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
                f"Collection preparation failed ({type(error).__name__})."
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

    from collection.models import ScheduledCollectionSource
    from collection.services.collection_requests import create_scheduled_collection_request

    if (
        connection.in_atomic_block
        or not connection.get_autocommit()
    ):
        raise RuntimeError(
            "Scheduled collection publication requires "
            "an autocommit context."
        )

    source = Source.objects.get(
        name="Hindustan Times Delhi",
        source_type=Source.SourceType.NEWSPAPER,
        is_active=True,
    )

    schedule, _ = ScheduledCollectionSource.objects.get_or_create(
        source=source,
        defaults={"provider": ScheduledCollectionSource.Provider.INDUPAPER},
    )
    now = timezone.now()
    local_now = now.astimezone(ZoneInfo(schedule.timezone))
    collection_run = create_scheduled_collection_request(
        source_id=source.id,
        publication_date=local_now.date(),
        schedule_id=schedule.id,
    )
    dispatch, _ = create_collection_dispatch(collection_run.id)
    if dispatch is None:
        return {**collection_result(collection_run), "publication_outcome": "NOT_ELIGIBLE"}
    dispatch, published = publish_collection_dispatch(dispatch.id, execute_scheduled_collection_task)
    if not published:
        logger.warning("Scheduled collection dispatch %s is pending retry", dispatch.id)
    collection_run.refresh_from_db()
    return {
        **collection_result(collection_run),
        "publication_outcome": "SUBMITTED" if published else dispatch.status,
        "dispatch_id": dispatch.id,
    }


@shared_task(name="collection.run_configured_scheduled_collections")
def run_configured_scheduled_collections():
    """Submit only enabled source schedules whose local collection time is due."""
    from collection.models import ScheduledCollectionSource
    from collection.services.educational_indupaper import EDITIONS

    now = timezone.now()
    results = []
    for schedule in ScheduledCollectionSource.objects.filter(
        is_enabled=True, source__is_active=True,
    ).select_related("source").order_by("id"):
        # Educational sources are manual-button only, never periodic jobs.
        if schedule.source.name in EDITIONS:
            continue
        local_now = now.astimezone(ZoneInfo(schedule.timezone))
        if local_now.strftime("%H:%M") < schedule.collection_time.strftime("%H:%M"):
            continue
        request = create_scheduled_collection_request(
            source_id=schedule.source_id,
            publication_date=local_now.date(),
            schedule_id=schedule.id,
        )
        dispatch, _ = create_collection_dispatch(request.id)
        if dispatch is None:
            results.append({"collection_run_id": request.id, "publication_outcome": "NOT_ELIGIBLE"})
            continue
        dispatch, submitted = publish_collection_dispatch(dispatch.id, execute_scheduled_collection_task)
        results.append({
            "collection_run_id": request.id,
            "dispatch_id": dispatch.id,
            "publication_outcome": "SUBMITTED" if submitted else dispatch.status,
        })
    return {"selected": len(results), "results": results}


@shared_task(
    bind=True,
    name="collection.execute_scheduled_collection",
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=1500,
    time_limit=1800,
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
        dispatch_task_id=getattr(self.request, "id", None),
        require_dispatch=not getattr(self.request, "called_directly", False),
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
    from collection.services.newspaper_providers import (
        AUTHORIZED_PDF_PROVIDER,
        ProviderConfigurationError,
        resolve_newspaper_provider,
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

        schedule = collection_run.scheduled_source if collection_run.scheduled_source_id else None
        today = (
            timezone.now().astimezone(ZoneInfo(schedule.timezone)).date()
            if schedule else timezone.localdate()
        )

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
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        try:
            definition = resolve_newspaper_provider(source.name)
        except ProviderConfigurationError as error:
            raise CollectionPayloadError(str(error)) from error
        if definition.provider != payload["provider"]:
            raise CollectionPayloadError("Scheduled provider changed before execution.")

        with transaction.atomic():
            lock_collection_execution_owner(
                collection_run_id=collection_run.id,
                execution_token=execution_token,
            )

        if definition.educational:
            from collection.services.educational_indupaper import EDITIONS, fetch_educational_pdf

            source_url = EDITIONS[source.name].url
            local_pdf_path = fetch_educational_pdf(
                newspaper=source.name,
                edition_date=publication_date,
                today=today,
            )
        elif definition.provider == AUTHORIZED_PDF_PROVIDER:
            from collection.services.authorized_pdf_fetcher import fetch_authorized_pdf

            source_url = definition.edition_url(publication_date)
            local_pdf_path = fetch_authorized_pdf(
                newspaper=source.name,
                edition_date=publication_date,
            )
        else:
            source_url = URL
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
            source_url=source_url,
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
            error_message=f"Scheduled collection failed ({type(error).__name__}).",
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
