from collection.services.pdf_registration import (
    register_pdf_file,
)


def register_local_pdf(
    *,
    source,
    collection_run,
    local_pdf_path,
    title,
    publication_date=None,
    source_url="",
    auto_dispatch=False,
    execution_token=None,
):
    """
    Register an already-downloaded PDF.

    Returns:
        (SourceDocument, duplicate)
    """

    return register_pdf_file(
        source=source,
        collection_run=collection_run,
        input_path=local_pdf_path,
        title=title,
        publication_date=publication_date,
        source_url=source_url,
        auto_dispatch=auto_dispatch,
        execution_token=execution_token,
    )
