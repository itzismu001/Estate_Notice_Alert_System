import shutil
import tempfile

from pathlib import Path
from unittest.mock import MagicMock, patch

from django.test import TransactionTestCase, override_settings

from sources.models import Source
from collection.models import CollectionRun

from collection.tasks import (
    execute_collection_run_task,
    execute_scheduled_collection_task,
)

from collection.services.local_pdf_registrar import (
    register_local_pdf,
)

from documents.models import SourceDocument


class CollectionProcessingDispatchTests(TransactionTestCase):

    def setUp(self):

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.root = Path(self.temp_dir.name)

        settings_override = override_settings(
            MEDIA_ROOT=self.root / "media"
        )

        settings_override.enable()
        self.addCleanup(settings_override.disable)

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            region="Delhi",
            language="English",
            is_active=True,
        )

        self.fixture = Path(
            "test_files/sample_multiple_notices.pdf"
        ).resolve()

        self.assertTrue(self.fixture.is_file())

    def execute_scheduled_request(self):

        from django.utils import timezone

        from collection.services.collection_requests import (
            create_scheduled_collection_request,
        )

        collection_run = (
            create_scheduled_collection_request(
                source_id=self.source.id,
                publication_date=timezone.localdate(),
            )
        )

        return execute_scheduled_collection_task.run(
            collection_run.id
        )

    def make_pdf(self):

        path = self.root / "sample.pdf"

        shutil.copy2(self.fixture, path)

        return path

    @patch(
        "documents.tasks.process_source_document_task.apply_async"
    )
    @patch(
        "collection.services.pdf_downloader.requests.get"
    )
    def test_manual_collection_dispatch(
        self, mock_get, mock_publish
    ):

        run = CollectionRun.objects.create()

        pdf_content = self.fixture.read_bytes()

        response = MagicMock()
        response.__enter__.return_value = response

        response.headers = {
            "Content-Length": str(len(pdf_content))
        }

        response.iter_content.return_value = [
            pdf_content
        ]

        mock_get.return_value = response

        result = execute_collection_run_task.run(
            run.id,
            [
                {
                    "source_id": self.source.id,
                    "pdf_url": (
                        "https://example.com/newspaper.pdf"
                    ),
                    "title": "Manual Collection Test",
                    "publication_date": "2026-11-29",
                }
            ],
        )

        document = SourceDocument.objects.get()

        dispatch = document.processing_dispatches.get()

        mock_publish.assert_called_once_with(
            args=[document.id],
            kwargs={"dispatch_id": dispatch.id},
            task_id=dispatch.celery_task_id,
            retry=False,
        )

        self.assertEqual(dispatch.attempt_count, 1)
        self.assertEqual(dispatch.status, "SUBMITTED")
        self.assertIsNotNone(dispatch.submitted_at)

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["successful_documents"], 1)
        self.assertEqual(result["failed_documents"], 0)

        self.assertEqual(run.run_documents.count(), 1)

        self.assertEqual(
            document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertEqual(
            (
                self.root / "media" / document.file_path
            ).read_bytes(),
            pdf_content,
        )

    @patch(
        "documents.tasks.process_source_document_task.apply_async"
    )
    @patch(
        "collection.services.indupaper_fetcher.run"
    )
    def test_scheduled_collection_dispatch(
        self, mock_fetch, mock_publish
    ):

        mock_fetch.return_value = self.make_pdf()

        result = self.execute_scheduled_request()

        document = SourceDocument.objects.get(
            pk=result["document_id"]
        )

        self.assertEqual(
            result["status"], "COMPLETED"
        )

        self.assertEqual(
            document.status, "DOWNLOADED"
        )

        dispatch = document.processing_dispatches.get()

        mock_publish.assert_called_once_with(
            args=[document.id],
            kwargs={"dispatch_id": dispatch.id},
            task_id=dispatch.celery_task_id,
            retry=False,
        )

        self.assertEqual(dispatch.attempt_count, 1)
        self.assertEqual(dispatch.status, "SUBMITTED")
        self.assertIsNotNone(dispatch.submitted_at)

    @patch(
        "documents.tasks.process_source_document_task.apply_async"
    )
    @patch(
        "collection.services.indupaper_fetcher.run"
    )
    def test_completed_duplicate_not_dispatched(
        self, mock_fetch, mock_publish
    ):

        run = CollectionRun.objects.create()

        document, duplicate = register_local_pdf(
            source=self.source,
            collection_run=run,
            local_pdf_path=self.make_pdf(),
            title="Existing Completed PDF",
        )

        document.status = SourceDocument.Status.COMPLETED
        document.save()

        mock_fetch.return_value = self.make_pdf()

        result = self.execute_scheduled_request()

        self.assertTrue(result["duplicate"])

        self.assertEqual(
            result["document_id"], document.id
        )

        mock_publish.assert_not_called()

        self.assertFalse(
            document.processing_dispatches.exists()
        )

    @patch(
        "documents.tasks.process_source_document_task.apply_async"
    )
    @patch(
        "collection.services.indupaper_fetcher.run"
    )
    def test_scheduled_redis_failure_is_recoverable(
        self, mock_fetch, mock_publish
    ):

        staging_pdf = self.make_pdf()
        mock_fetch.return_value = staging_pdf

        mock_publish.side_effect = ConnectionError(
            "Simulated Redis unavailable"
        )

        result = self.execute_scheduled_request()

        document = SourceDocument.objects.get(
            pk=result["document_id"]
        )

        dispatch = document.processing_dispatches.get()

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(document.status, "DOWNLOADED")
        self.assertEqual(dispatch.status, "RETRY_WAIT")
        self.assertEqual(dispatch.attempt_count, 1)

        self.assertIsNotNone(dispatch.next_retry_at)

        self.assertFalse(staging_pdf.exists())

        self.assertTrue(
            (
                self.root / "media" / document.file_path
            ).is_file()
        )

    @patch(
        "documents.services.processing_dispatcher."
        "create_processing_dispatch"
    )
    @patch(
        "collection.services.indupaper_fetcher.run"
    )
    def test_scheduled_dispatch_creation_failure(
        self, mock_fetch, mock_dispatch
    ):

        mock_fetch.return_value = self.make_pdf()

        mock_dispatch.side_effect = RuntimeError(
            "Simulated persistent dispatch failure"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "Simulated persistent dispatch failure",
        ):
            self.execute_scheduled_request()

        run = CollectionRun.objects.get()

        self.assertEqual(run.status, "FAILED")
        self.assertEqual(run.successful_documents, 0)
        self.assertEqual(run.failed_documents, 1)

        self.assertEqual(SourceDocument.objects.count(), 0)
        self.assertEqual(run.run_documents.count(), 0)

    @patch(
        "documents.tasks.process_source_document_task.apply_async"
    )
    @patch(
        "collection.services.pdf_downloader.requests.get"
    )
    def test_manual_duplicate_published_only_once(
        self, mock_get, mock_publish
    ):

        content = self.fixture.read_bytes()

        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = {
            "Content-Length": str(len(content))
        }
        response.iter_content.return_value = [content]

        mock_get.return_value = response

        first_run = CollectionRun.objects.create()
        second_run = CollectionRun.objects.create()

        pdf_list = [
            {
                "source_id": self.source.id,
                "pdf_url": (
                    "https://example.com/newspaper.pdf"
                ),
                "title": "Duplicate Collection Test",
            }
        ]

        first_result = execute_collection_run_task.run(
            first_run.id, pdf_list
        )

        second_result = execute_collection_run_task.run(
            second_run.id, pdf_list
        )

        self.assertEqual(first_result["status"], "COMPLETED")
        self.assertEqual(second_result["status"], "COMPLETED")

        self.assertEqual(SourceDocument.objects.count(), 1)

        document = SourceDocument.objects.get()

        self.assertEqual(
            document.processing_dispatches.count(), 1
        )

        self.assertEqual(first_run.run_documents.count(), 1)
        self.assertEqual(second_run.run_documents.count(), 1)

        self.assertEqual(mock_publish.call_count, 1)

    @patch(
        "documents.services.processing_dispatcher."
        "create_processing_dispatch"
    )
    @patch(
        "collection.services.pdf_downloader.requests.get"
    )
    def test_manual_dispatch_failure_rolls_back(
        self, mock_get, mock_dispatch
    ):

        content = self.fixture.read_bytes()

        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = {
            "Content-Length": str(len(content))
        }
        response.iter_content.return_value = [content]

        mock_get.return_value = response

        mock_dispatch.side_effect = RuntimeError(
            "Simulated persistent dispatch failure"
        )

        run = CollectionRun.objects.create()

        result = execute_collection_run_task.run(
            run.id,
            [
                {
                    "source_id": self.source.id,
                    "pdf_url": (
                        "https://example.com/newspaper.pdf"
                    ),
                    "title": "Failed Dispatch Test",
                }
            ],
        )

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["successful_documents"], 0)
        self.assertEqual(result["failed_documents"], 1)

        self.assertEqual(SourceDocument.objects.count(), 0)
        self.assertEqual(run.run_documents.count(), 0)
