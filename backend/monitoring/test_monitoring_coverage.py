import tempfile

from datetime import date
from pathlib import Path

import pymupdf

from django.test import TestCase, override_settings

from sources.models import Source
from documents.models import SourceDocument, DocumentPage

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
    MonitoringRunDocument,
    MonitoringResult,
)

from monitoring.services.coverage import (
    get_expected_page_count,
    calculate_document_coverage,
    initialize_expected_sources,
    find_source_documents,
    refresh_run_document_coverage,
    calculate_run_coverage,
)


class MonitoringCoverageTests(TestCase):

    def setUp(self):

        self.temp_dir = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp_dir.cleanup)

        self.media_root = Path(self.temp_dir.name)

        settings_override = override_settings(
            MEDIA_ROOT=self.media_root,
        )

        settings_override.enable()

        self.addCleanup(settings_override.disable)

        self.source = Source.objects.create(
            name="Coverage Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            region="Karnataka",
            language="English",
            is_active=True,
        )

        self.schedule = MonitoringSchedule.objects.create(
            name="Coverage Test Schedule",
        )

        self.schedule.sources.add(self.source)

        self.run = MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=date(2026, 12, 23),
        )

    def create_document(
        self,
        status="COMPLETED",
        page_count=3,
        page_statuses=None,
        publication_date=None,
        source=None,
    ):

        file_name = (
            f"newspaper-{SourceDocument.objects.count()}.pdf"
        )

        path = self.media_root / file_name

        with pymupdf.open() as pdf:

            for _ in range(page_count):
                pdf.new_page()

            pdf.save(path)

        document = SourceDocument.objects.create(
            source=source or self.source,
            title="Test Newspaper PDF",
            publication_date=(
                publication_date or self.run.monitoring_date
            ),
            file_path=file_name,
            status=status,
        )

        for number, page_status in enumerate(
            page_statuses or [],
            start=1,
        ):

            DocumentPage.objects.create(
                document=document,
                page_number=number,
                processing_status=page_status,
            )

        return document

    def test_actual_pdf_page_count(self):

        document = self.create_document(page_count=5)

        self.assertEqual(
            get_expected_page_count(document),
            5,
        )

    def test_pending_document(self):

        document = self.create_document(
            status="PENDING",
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "PENDING")

    def test_downloaded_document(self):

        document = self.create_document(
            status="DOWNLOADED",
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "DOWNLOADED")

    def test_processing_document(self):

        document = self.create_document(
            status="PROCESSING",
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "PROCESSING")

    def test_complete_document(self):

        document = self.create_document(
            page_statuses=["COMPLETED"] * 3,
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["total_pages"], 3)
        self.assertEqual(result["completed_pages"], 3)

    def test_partial_document(self):

        document = self.create_document(
            status="FAILED",
            page_statuses=[
                "COMPLETED",
                "FAILED",
                "COMPLETED",
            ],
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["completed_pages"], 2)
        self.assertEqual(result["failed_pages"], 1)

    def test_all_pages_failed(self):

        document = self.create_document(
            status="FAILED",
            page_statuses=["FAILED"] * 3,
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["failed_pages"], 3)

    def test_missing_page_not_complete(self):

        document = self.create_document(
            status="COMPLETED",
            page_count=3,
            page_statuses=[
                "COMPLETED",
                "COMPLETED",
            ],
        )

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["total_pages"], 3)
        self.assertEqual(result["completed_pages"], 2)

    def test_missing_pdf_not_complete(self):

        document = self.create_document(
            page_statuses=["COMPLETED"] * 3,
        )

        (self.media_root / document.file_path).unlink()

        result = calculate_document_coverage(document)

        self.assertEqual(result["status"], "FAILED")

    def test_initialize_expected_source(self):

        initialize_expected_sources(self.run.id)

        self.run.refresh_from_db()

        self.assertEqual(self.run.expected_sources, 1)
        self.assertEqual(self.run.documents.count(), 1)

        record = self.run.documents.get()

        self.assertIsNone(record.document)
        self.assertEqual(record.status, "PENDING")

    def test_duplicate_initialization_prevented(self):

        initialize_expected_sources(self.run.id)
        initialize_expected_sources(self.run.id)

        self.assertEqual(self.run.documents.count(), 1)

    def test_wrong_publication_date_excluded(self):

        self.create_document(
            publication_date=date(2026, 12, 22),
        )

        documents = find_source_documents(
            self.source.id,
            self.run.monitoring_date,
        )

        self.assertEqual(documents.count(), 0)

    def test_wrong_source_excluded(self):

        other_source = Source.objects.create(
            name="Other Newspaper",
            source_type="NEWSPAPER",
        )

        self.create_document(source=other_source)

        documents = find_source_documents(
            self.source.id,
            self.run.monitoring_date,
        )

        self.assertEqual(documents.count(), 0)

    def test_refresh_complete_coverage(self):

        initialize_expected_sources(self.run.id)

        self.create_document(
            page_statuses=["COMPLETED"] * 3,
        )

        refresh_run_document_coverage(self.run.id)

        self.run.refresh_from_db()

        self.assertEqual(self.run.documents.count(), 1)
        self.assertEqual(self.run.total_documents, 1)
        self.assertEqual(self.run.completed_documents, 1)

        self.assertEqual(
            calculate_run_coverage(self.run),
            "COMPLETE",
        )

    def test_refresh_is_idempotent(self):

        initialize_expected_sources(self.run.id)

        self.create_document(
            page_statuses=["COMPLETED"] * 3,
        )

        refresh_run_document_coverage(self.run.id)
        refresh_run_document_coverage(self.run.id)

        self.assertEqual(self.run.documents.count(), 1)

    def test_no_sources_not_complete(self):

        self.assertEqual(
            calculate_run_coverage(self.run),
            "UNKNOWN",
        )

    def test_unavailable_source(self):

        initialize_expected_sources(self.run.id)

        self.run.refresh_from_db()

        self.run.documents.update(
            status="UNAVAILABLE",
        )

        self.assertEqual(
            calculate_run_coverage(self.run),
            "UNAVAILABLE",
        )

    def test_multiple_documents_partial_coverage(self):

        initialize_expected_sources(self.run.id)

        self.create_document(
            page_statuses=["COMPLETED"] * 3,
        )

        self.create_document(
            status="FAILED",
            page_statuses=["FAILED"] * 3,
        )

        refresh_run_document_coverage(self.run.id)

        self.run.refresh_from_db()

        self.assertEqual(self.run.total_documents, 2)
        self.assertEqual(self.run.completed_documents, 1)
        self.assertEqual(self.run.failed_documents, 1)

        self.assertEqual(
            calculate_run_coverage(self.run),
            "PARTIAL",
        )
