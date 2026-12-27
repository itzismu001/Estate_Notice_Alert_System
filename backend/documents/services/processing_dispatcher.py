import logging

from django.db import transaction

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)

from documents.services.dispatch_submission import (
    submit_processing_dispatch_detailed,
)


logger = logging.getLogger(__name__)


def dispatch_document_processing(document_id):
    """
    Persist a processing request and schedule submission
    after the surrounding database transaction commits.

    True means a persistent dispatch exists.
    It does not guarantee successful Redis publication.
    """

    dispatch, created = create_processing_dispatch(
        document_id
    )

    if dispatch is None:

        logger.warning(
            "Processing dispatch blocked for document %s",
            document_id,
        )

        return False

    if not created:

        logger.info(
            "Existing dispatch %s reused for document %s",
            dispatch.id,
            document_id,
        )

        return True

    dispatch_id = dispatch.id

    def submit_task():

        try:

            submitted = submit_processing_dispatch_detailed(
                dispatch_id
            )

            if submitted["publication_succeeded"]:

                logger.info(
                    "Dispatch %s publication returned successfully for document %s; status=%s",
                    dispatch_id,
                    document_id,
                    submitted["current_status"],
                )

            else:

                logger.warning(
                    "Dispatch %s was not submitted immediately",
                    dispatch_id,
                )

        except Exception as error:
            logger.error(
                "Unexpected submission error for dispatch %s (%s)",
                dispatch_id,
                type(error).__name__,
            )

    transaction.on_commit(submit_task)

    return True
