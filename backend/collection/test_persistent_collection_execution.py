from unittest.mock import patch

from django.test import TestCase

from collection.models import CollectionRun

from collection.tasks import (
    execute_collection_run_task,
)

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_payload_loader import (
    CollectionPayloadError,
    load_manual_collection_payload,
)

from collection.services.collection_publication import (
    record_collection_publication_failure,
)

from sources.models import Source


class PersistentCollectionExecutionTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Persistent Collection Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.pdf_list = [{
            "source_id": self.source.id,
            "pdf_url": (
                "https://example.com/newspaper.pdf"
            ),
            "title": "Persistent Newspaper",
            "publication_date": "2026-12-01",
        }]

        self.run = create_manual_collection_request(
            self.pdf_list
        )

    def test_load_persisted_payload(self):

        payload = load_manual_collection_payload(
            self.run
        )

        self.assertEqual(
            payload,
            self.pdf_list,
        )

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_execute_using_run_id_only(
        self,
        mock_download,
    ):

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        mock_download.assert_called_once()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.successful_documents,
            1,
        )

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_persisted_payload_is_authoritative(
        self,
        mock_download,
    ):

        supplied_payload = [{
            "source_id": 99999999,
            "pdf_url": (
                "https://example.com/incorrect.pdf"
            ),
            "title": "Incorrect request",
        }]

        result = execute_collection_run_task.run(
            self.run.id,
            supplied_payload,
        )

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        self.assertEqual(
            mock_download.call_args.kwargs["title"],
            "Persistent Newspaper",
        )

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_duplicate_task_skipped(
        self,
        mock_download,
    ):

        execute_collection_run_task.run(
            self.run.id
        )

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertTrue(
            result["skipped"]
        )

        mock_download.assert_called_once()

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf",
        side_effect=ConnectionError("https://user:secret@example.test/paper.pdf"),
    )
    def test_collection_error_message_does_not_expose_request_credentials(self, mock_download):
        result = execute_collection_run_task.run(self.run.id)
        self.assertEqual(result["status"], "FAILED")
        self.run.refresh_from_db()
        self.assertNotIn("secret", self.run.error_message)
        self.assertNotIn("example.test", self.run.error_message)

    def test_legacy_request_without_payload_skipped(
        self,
    ):

        legacy_run = CollectionRun.objects.create()

        result = execute_collection_run_task.run(
            legacy_run.id
        )

        self.assertTrue(
            result["skipped"]
        )

        self.assertEqual(
            result["reason"],
            "legacy_payload_unavailable",
        )

        legacy_run.refresh_from_db()

        self.assertEqual(
            legacy_run.status,
            "PENDING",
        )

    def test_invalid_schema_rejected(self):

        self.run.request_schema_version = 99

        self.run.save(
            update_fields=[
                "request_schema_version"
            ]
        )

        with self.assertRaises(
            CollectionPayloadError
        ):

            execute_collection_run_task.run(
                self.run.id
            )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "FAILED",
        )

    def test_inactive_source_rejected(self):

        self.source.is_active = False

        self.source.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(
            CollectionPayloadError
        ):

            execute_collection_run_task.run(
                self.run.id
            )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "FAILED",
        )

    def test_publication_failure_preserves_pending(
        self,
    ):

        run, recorded = (
            record_collection_publication_failure(
                self.run.id,
                "Redis unavailable",
            )
        )

        self.assertTrue(recorded)

        self.assertEqual(
            run.status,
            "PENDING",
        )

        self.assertIn(
            "outcome unknown",
            run.error_message,
        )

        self.assertEqual(
            run.request_payload,
            self.run.request_payload,
        )

    def test_publication_failure_preserves_running(
        self,
    ):

        claim_collection_run(
            self.run.id
        )

        run, recorded = (
            record_collection_publication_failure(
                self.run.id,
                "Late Redis failure",
            )
        )

        self.assertFalse(recorded)

        self.assertEqual(
            run.status,
            "RUNNING",
        )

        self.assertEqual(
            run.error_message,
            "",
        )

    def test_publication_failure_preserves_completed(
        self,
    ):

        owned_run, claimed = claim_collection_run(
            self.run.id
        )
        assert claimed

        original = finalize_collection_run(
            self.run.id,
            execution_token=owned_run.execution_token,
            successful=1,
            failed=0,
        )

        run, recorded = (
            record_collection_publication_failure(
                self.run.id,
                "Late publication failure",
            )
        )

        self.assertFalse(recorded)

        self.assertEqual(
            run.status,
            "COMPLETED",
        )

        self.assertEqual(
            run.finished_at,
            original.finished_at,
        )

        self.assertEqual(
            run.successful_documents,
            1,
        )

    def test_publication_failure_preserves_failed(
        self,
    ):

        owned_run, claimed = claim_collection_run(
            self.run.id
        )
        assert claimed

        finalize_collection_run(
            self.run.id,
            execution_token=owned_run.execution_token,
            successful=0,
            failed=1,
            error_message="Download failed",
        )

        run, recorded = (
            record_collection_publication_failure(
                self.run.id,
                "Late publication failure",
            )
        )

        self.assertFalse(recorded)

        self.assertEqual(
            run.status,
            "FAILED",
        )

        self.assertEqual(
            run.error_message,
            "Download failed",
        )

    def test_malformed_legacy_payload_finalized(self):

        legacy_run = CollectionRun.objects.create()

        with self.assertRaises(
            CollectionPayloadError
        ):

            execute_collection_run_task.run(
                legacy_run.id,
                {"invalid": True},
            )

        legacy_run.refresh_from_db()

        self.assertEqual(
            legacy_run.status,
            "FAILED",
        )

        self.assertIsNotNone(
            legacy_run.finished_at
        )
