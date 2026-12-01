from datetime import date

from celery import shared_task

from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_runner import (
    execute_claimed_collection_run,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from sources.models import Source


def collection_result(collection_run):
    return {
        "collection_run_id": collection_run.id,
        "status": collection_run.status,
        "total_documents": collection_run.total_documents,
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
    pdf_list,
):
    collection_run, claimed = claim_collection_run(
        collection_run_id
    )

    if not claimed:
        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "collection_run_not_pending",
        }

    prepared_pdf_list = []

    try:

        for pdf in pdf_list:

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

    except Exception as error:

        finalize_collection_run(
            collection_run.id,
            successful=0,
            failed=max(len(pdf_list), 1),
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

    from collection.services.indupaper_fetcher import (
        run,
        URL,
    )

    from collection.services.local_pdf_registrar import (
        register_local_pdf,
    )

    today = timezone.localdate()

    collection_run = CollectionRun.objects.create(
        status=CollectionRun.Status.PENDING
    )

    collection_run, claimed = claim_collection_run(
        collection_run.id
    )

    if not claimed:
        return {
            **collection_result(collection_run),
            "skipped": True,
            "reason": "collection_run_not_pending",
        }

    local_pdf_path = None

    try:

        source = Source.objects.get(
            name="Hindustan Times Delhi",
            is_active=True,
        )

        local_pdf_path = run(
            newspaper="Hindustan Times Delhi",
            edition_date=today,
            today=today,
        )

        document, duplicate = register_local_pdf(
            source=source,
            collection_run=collection_run,
            local_pdf_path=local_pdf_path,
            title=f"Hindustan Times Delhi - {today}",
            publication_date=today,
            source_url=URL,
            auto_dispatch=True,
        )

    except Exception as error:

        finalize_collection_run(
            collection_run.id,
            successful=0,
            failed=1,
            error_message=str(error),
        )

        raise

    finally:

        if local_pdf_path is not None:
            local_pdf_path.unlink(missing_ok=True)

    collection_run = finalize_collection_run(
        collection_run.id,
        successful=1,
        failed=0,
    )

    return {
        **collection_result(collection_run),
        "document_id": document.id,
        "duplicate": duplicate,
    }
