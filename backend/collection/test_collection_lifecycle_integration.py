from unittest.mock import patch

from django.test import TestCase

from collection.models import CollectionRun

from collection.tasks import (
    execute_collection_run_task,
)

from collection.services.collection_runner import (
    execute_collection_run,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from sources.models import Source


class CollectionLifecycleIntegrationTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Lifecycle Integration Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.collection_run = (
            CollectionRun.objects.create()
        )

        self.payload = [{
            "source_id": self.source.id,
            "pdf_url": "https://example.com/sample.pdf",
            "title": "Sample Newspaper",
            "publication_date": "2026-12-01",
        }]

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_manual_task_executes_once(
        self,
        mock_download,
    ):

        first = execute_collection_run_task.run(
            self.collection_run.id,
            self.payload,
        )

        second = execute_collection_run_task.run(
            self.collection_run.id,
            self.payload,
        )

        self.assertEqual(
            first["status"],
            "COMPLETED",
        )

        self.assertTrue(second["skipped"])

        self.assertEqual(
            second["reason"],
            "collection_run_not_pending",
        )

        mock_download.assert_called_once()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_running_task_is_skipped(
        self,
        mock_download,
    ):

        claim_collection_run(
            self.collection_run.id
        )

        result = execute_collection_run_task.run(
            self.collection_run.id,
            self.payload,
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["status"],
            "RUNNING",
        )

        mock_download.assert_not_called()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_invalid_source_marks_run_failed(
        self,
        mock_download,
    ):

        self.payload[0]["source_id"] = 99999999

        with self.assertRaises(
            Source.DoesNotExist
        ):

            execute_collection_run_task.run(
                self.collection_run.id,
                self.payload,
            )

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "FAILED",
        )

        self.assertEqual(
            self.collection_run.failed_documents,
            1,
        )

        self.assertIsNotNone(
            self.collection_run.finished_at
        )

        mock_download.assert_not_called()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_inactive_source_marks_run_failed(
        self,
        mock_download,
    ):

        self.source.is_active = False

        self.source.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(
            Source.DoesNotExist
        ):

            execute_collection_run_task.run(
                self.collection_run.id,
                self.payload,
            )

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "FAILED",
        )

        mock_download.assert_not_called()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_invalid_date_marks_run_failed(
        self,
        mock_download,
    ):

        self.payload[0]["publication_date"] = (
            "invalid-date"
        )

        with self.assertRaises(ValueError):

            execute_collection_run_task.run(
                self.collection_run.id,
                self.payload,
            )

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "FAILED",
        )

        self.assertIn(
            "Collection preparation failed",
            self.collection_run.error_message,
        )

        mock_download.assert_not_called()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_completed_run_is_not_overwritten(
        self,
        mock_download,
    ):

        first = execute_collection_run_task.run(
            self.collection_run.id,
            self.payload,
        )

        self.collection_run.refresh_from_db()

        finished_at = self.collection_run.finished_at

        self.payload[0]["source_id"] = 99999999

        second = execute_collection_run_task.run(
            self.collection_run.id,
            self.payload,
        )

        self.collection_run.refresh_from_db()

        self.assertTrue(second["skipped"])

        self.assertEqual(
            self.collection_run.status,
            first["status"],
        )

        self.assertEqual(
            self.collection_run.finished_at,
            finished_at,
        )

        self.assertEqual(
            self.collection_run.successful_documents,
            1,
        )

        mock_download.assert_called_once()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_direct_runner_executes_once(
        self,
        mock_download,
    ):

        pdf_list = [{
            "source": self.source,
            "pdf_url": "https://example.com/sample.pdf",
            "title": "Sample Newspaper",
        }]

        first = execute_collection_run(
            self.collection_run,
            pdf_list,
        )

        second = execute_collection_run(
            self.collection_run,
            pdf_list,
        )

        self.assertEqual(
            first.status,
            "COMPLETED",
        )

        self.assertEqual(
            second.status,
            "COMPLETED",
        )

        mock_download.assert_called_once()

    def test_empty_collection_is_failed(self):

        result = execute_collection_run_task.run(
            self.collection_run.id,
            [],
        )

        self.assertEqual(
            result["status"],
            "FAILED",
        )

        self.collection_run.refresh_from_db()

        self.assertIsNotNone(
            self.collection_run.finished_at
        )
