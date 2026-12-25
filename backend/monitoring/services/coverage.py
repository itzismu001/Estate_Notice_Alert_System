import pymupdf

from django.db import transaction

from documents.models import SourceDocument, DocumentPage
from documents.services.processing_runner import (
    resolve_document_path,
)
from notices.models import Notice

from monitoring.models import (
    MonitoringRun,
    MonitoringRunDocument,
    MonitoringResult,
)


def get_expected_page_count(document):
    """
    Read the authoritative page count from the PDF.
    """

    pdf_path = resolve_document_path(document)

    with pymupdf.open(pdf_path) as pdf:
        return pdf.page_count


def calculate_document_coverage(document):
    """
    Calculate coverage without modifying the source document.
    """

    Status = MonitoringRunDocument.Status
    PageStatus = DocumentPage.ProcessingStatus

    pages = dict(
        document.pages.values_list(
            "page_number",
            "processing_status",
        )
    )

    result = {
        "status": Status.PENDING,
        "total_pages": 0,
        "completed_pages": 0,
        "failed_pages": 0,
        "detected_notices": 0,
        "error_message": "",
    }

    if document.status == SourceDocument.Status.PENDING:
        return result

    try:
        total_pages = get_expected_page_count(document)

        if total_pages <= 0:
            raise ValueError("PDF contains no pages.")

    except Exception as error:

        result["status"] = Status.FAILED
        result["error_message"] = (
            f"Unable to verify PDF page count: {error}"
        )

        return result

    expected_numbers = set(
        range(1, total_pages + 1)
    )

    completed_numbers = {
        number
        for number, status in pages.items()
        if number in expected_numbers
        and status == PageStatus.COMPLETED
    }

    failed_numbers = {
        number
        for number, status in pages.items()
        if number in expected_numbers
        and status == PageStatus.FAILED
    }

    unexpected_numbers = (
        set(pages) - expected_numbers
    )

    result["total_pages"] = total_pages

    result["completed_pages"] = len(
        completed_numbers
    )

    result["failed_pages"] = len(
        failed_numbers
    )

    result["detected_notices"] = (
        Notice.objects.filter(
            notice_pages__document_page__document=document,
            notice_pages__document_page__page_number__in=completed_numbers,
            notice_pages__document_page__processing_status=PageStatus.COMPLETED,
        )
        .distinct()
        .count()
    )

    if document.status == SourceDocument.Status.DOWNLOADED:

        result["status"] = Status.DOWNLOADED

    elif document.status == SourceDocument.Status.PROCESSING:

        result["status"] = Status.PROCESSING

    elif (
        document.status == SourceDocument.Status.COMPLETED
        and completed_numbers == expected_numbers
        and not unexpected_numbers
    ):

        result["status"] = Status.COMPLETED

    elif completed_numbers:

        result["status"] = Status.PARTIAL

        result["error_message"] = (
            f"Verified {len(completed_numbers)} of "
            f"{total_pages} expected pages. "
            "Complete processing has not been verified."
        )

    else:

        result["status"] = Status.FAILED

        result["error_message"] = (
            "No successfully processed pages verified."
        )

    if unexpected_numbers:

        result["error_message"] += (
            " Unexpected page numbers detected."
        )

    return result


@transaction.atomic
def initialize_expected_sources(run_id):
    """
    Create one placeholder for each expected newspaper.

    Repeated execution must not create duplicate records.
    """

    run = (
        MonitoringRun.objects
        .select_for_update()
        .get(pk=run_id)
    )

    # Preserve the original source selection once initialized.
    if run.sources_initialized or run.documents.exists():
        return run.documents.all()

    sources = list(
        run.schedule.sources.filter(
            is_active=True,
            source_type="NEWSPAPER",
        )
    )

    for source in sources:

        MonitoringRunDocument.objects.get_or_create(
            monitoring_run=run,
            source=source,
            publication_date=run.monitoring_date,
            document=None,
            defaults={
                "status": (
                    MonitoringRunDocument.Status.PENDING
                ),
            },
        )

    run.expected_sources = len(sources)
    run.sources_initialized = True

    run.save(
        update_fields=[
            "expected_sources",
            "sources_initialized",
            "updated_at",
        ]
    )

    return run.documents.all()


def find_source_documents(source_id, publication_date):
    """
    Retrieve documents for the exact source and date.
    """

    return SourceDocument.objects.filter(
        source_id=source_id,
        publication_date=publication_date,
    ).order_by("id")


@transaction.atomic
def refresh_run_document_coverage(run_id):
    """
    Associate available documents with expected sources
    and refresh their coverage information.
    """

    run = (
        MonitoringRun.objects
        .select_for_update()
        .get(pk=run_id)
    )

    expected_sources = list(
        run.documents.values_list(
            "source_id",
            "publication_date",
        ).distinct()
    )

    for source_id, publication_date in expected_sources:

        documents = list(
            find_source_documents(
                source_id,
                publication_date,
            )
        )

        if not documents:
            continue

        placeholder = (
            run.documents.filter(
                source_id=source_id,
                publication_date=publication_date,
                document__isnull=True,
            ).first()
        )

        for document in documents:

            coverage = calculate_document_coverage(
                document
            )

            record, created = (
                MonitoringRunDocument.objects
                .update_or_create(
                    monitoring_run=run,
                    document=document,
                    defaults={
                        "source_id": source_id,
                        "publication_date": publication_date,
                        **coverage,
                    },
                )
            )

        if placeholder is not None:
            placeholder.delete()

    records = run.documents.all()

    run.total_documents = records.filter(
        document__isnull=False,
    ).count()

    run.completed_documents = records.filter(
        document__isnull=False,
        status=MonitoringRunDocument.Status.COMPLETED,
    ).count()

    run.failed_documents = records.filter(
        document__isnull=False,
        status=MonitoringRunDocument.Status.FAILED,
    ).count()

    run.save(
        update_fields=[
            "total_documents",
            "completed_documents",
            "failed_documents",
            "updated_at",
        ]
    )

    return records


def calculate_run_coverage(run):
    """
    Calculate overall coverage conservatively.

    Missing or unprocessed newspapers must never be
    interpreted as complete coverage.
    """

    Coverage = MonitoringResult.Coverage
    Status = MonitoringRunDocument.Status

    records = list(run.documents.all())

    if not records or run.expected_sources == 0:
        return Coverage.UNKNOWN

    represented_sources = {
        record.source_id
        for record in records
    }

    if (
        len(represented_sources) == run.expected_sources
        and all(
            record.status == Status.COMPLETED
            and record.document_id is not None
            and record.publication_date == run.monitoring_date
            and record.total_pages > 0
            and record.completed_pages == record.total_pages
            and record.failed_pages == 0
            for record in records
        )
    ):
        return Coverage.COMPLETE

    if any(
        record.status in [
            Status.COMPLETED,
            Status.PARTIAL,
        ]
        for record in records
    ):
        return Coverage.PARTIAL

    if all(
        record.status in [
            Status.UNAVAILABLE,
            Status.FAILED,
        ]
        for record in records
    ):
        return Coverage.UNAVAILABLE

    return Coverage.UNKNOWN
