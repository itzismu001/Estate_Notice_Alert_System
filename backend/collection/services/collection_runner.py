from django.db import transaction

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)

from collection.models import CollectionRun

from collection.services.pdf_downloader import (
    download_and_register_pdf,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)


def execute_collection_run(
    collection_run,
    pdf_list,
    *,
    auto_dispatch=False,
):
    """
    Claim and execute a collection run.

    Duplicate executions must not download PDFs
    or overwrite existing collection results.
    """

    collection_run, claimed = claim_collection_run(
        collection_run.id
    )

    if not claimed:
        return collection_run

    return execute_claimed_collection_run(
        collection_run,
        pdf_list,
        auto_dispatch=auto_dispatch,
    )


def execute_claimed_collection_run(
    collection_run,
    pdf_list,
    *,
    auto_dispatch=False,
):
    """
    Internal execution helper.

    The caller must have successfully claimed
    the collection run before calling this function.
    """

    if collection_run.status != CollectionRun.Status.RUNNING:
        raise RuntimeError(
            "Collection run has not been claimed."
        )

    execution_token = collection_run.execution_token

    if not pdf_list:
        return finalize_collection_run(
            collection_run.id,
            execution_token=execution_token,
            successful=0,
            failed=1,
            error_message="No PDF entries supplied.",
        )

    successful = 0
    failed = 0
    errors = []

    for pdf in pdf_list:

        with transaction.atomic():
            lock_collection_execution_owner(
                collection_run_id=collection_run.id,
                execution_token=execution_token,
            )

        try:
            download_and_register_pdf(
                source=pdf["source"],
                collection_run=collection_run,
                pdf_url=pdf["pdf_url"],
                title=pdf["title"],
                publication_date=pdf.get(
                    "publication_date"
                ),
                auto_dispatch=auto_dispatch,
                execution_token=execution_token,
            )

            successful += 1

        except CollectionExecutionOwnershipLost:
            raise

        except Exception as error:

            failed += 1

            errors.append(
                f"Collection step failed ({type(error).__name__})."
            )

    return finalize_collection_run(
        collection_run.id,
        execution_token=execution_token,
        successful=successful,
        failed=failed,
        error_message="\n".join(errors),
    )
