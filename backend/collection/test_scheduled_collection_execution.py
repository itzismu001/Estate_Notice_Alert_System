from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_requests import (
    create_scheduled_collection_request,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_payload_loader import (
    CollectionPayloadError,
)

from collection.tasks import (
    execute_scheduled_collection_task,
)

from sources.models import Source


class ScheduledCollectionExecutionTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            region="Delhi",
            language="English",
            is_active=True,
        )

        self.today = timezone.localdate()

        self.run = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=self.today,
        )

        fetch_patcher = patch(
            "collection.services.indupaper_fetcher.run"
        )

        register_patcher = patch(
            "collection.services.local_pdf_registrar."
            "register_local_pdf"
        )

        date_patcher = patch(
            "collection.tasks.timezone.localdate",
            return_value=self.today,
        )

        self.mock_fetch = fetch_patcher.start()
        self.mock_register = register_patcher.start()
        date_patcher.start()

        self.addCleanup(fetch_patcher.stop)
        self.addCleanup(register_patcher.stop)
        self.addCleanup(date_patcher.stop)

        self.staging_pdf = MagicMock()

        self.mock_fetch.return_value = (
            self.staging_pdf
        )

        self.document = MagicMock()
        self.document.id = 100

        self.mock_register.return_value = (
            self.document,
            False,
        )

    def execute(self):

        return execute_scheduled_collection_task.run(
            self.run.id
        )

    def assert_failed(self):

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.FAILED,
        )

        self.assertEqual(
            self.run.failed_documents,
            1,
        )

        self.assertEqual(
            self.run.successful_documents,
            0,
        )

        self.assertIsNotNone(
            self.run.finished_at
        )

    def test_execute_using_persistent_run_id(self):

        result = self.execute()

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        self.assertEqual(
            result["document_id"],
            100,
        )

        self.mock_fetch.assert_called_once_with(
            newspaper=self.source.name,
            edition_date=self.today,
            today=self.today,
        )

        self.mock_register.assert_called_once()

        kwargs = self.mock_register.call_args.kwargs

        self.assertEqual(
            kwargs["publication_date"],
            self.today,
        )

        self.assertEqual(
            kwargs["source"],
            self.source,
        )

        self.assertTrue(kwargs["auto_dispatch"])

    def test_completed_run_not_executed_twice(self):

        self.execute()

        result = self.execute()

        self.assertTrue(result["skipped"])

        self.mock_fetch.assert_called_once()

        self.mock_register.assert_called_once()

    def test_running_request_is_skipped(self):

        claim_collection_run(self.run.id)

        result = self.execute()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["status"],
            "RUNNING",
        )

        self.mock_fetch.assert_not_called()

    def test_failed_request_is_skipped(self):

        owned_run, claimed = claim_collection_run(self.run.id)
        assert claimed

        finalize_collection_run(
            self.run.id,
            execution_token=owned_run.execution_token,
            successful=0,
            failed=1,
            error_message="Previous failure",
        )

        result = self.execute()

        self.assertTrue(result["skipped"])

        self.mock_fetch.assert_not_called()

    def test_legacy_request_is_skipped(self):

        legacy = CollectionRun.objects.create()

        result = (
            execute_scheduled_collection_task.run(
                legacy.id
            )
        )

        self.assertTrue(result["skipped"])

        legacy.refresh_from_db()

        self.assertEqual(
            legacy.status,
            "PENDING",
        )

        self.mock_fetch.assert_not_called()

    def test_historical_edition_rejected(self):

        payload = dict(self.run.request_payload)

        payload["publication_date"] = (
            self.today - timedelta(days=1)
        ).isoformat()

        self.run.request_payload = payload

        self.run.save(
            update_fields=["request_payload"]
        )

        with self.assertRaises(CollectionPayloadError):
            self.execute()

        self.assert_failed()

        self.mock_fetch.assert_not_called()

        self.mock_register.assert_not_called()

        self.assertEqual(
            self.run.request_payload,
            payload,
        )

    def test_future_edition_rejected(self):

        payload = dict(self.run.request_payload)

        payload["publication_date"] = (
            self.today + timedelta(days=1)
        ).isoformat()

        self.run.request_payload = payload

        self.run.save(
            update_fields=["request_payload"]
        )

        with self.assertRaises(CollectionPayloadError):
            self.execute()

        self.assert_failed()

        self.mock_fetch.assert_not_called()

    def test_inactive_source_rejected(self):

        self.source.is_active = False

        self.source.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(CollectionPayloadError):
            self.execute()

        self.assert_failed()

        self.mock_fetch.assert_not_called()

    def test_invalid_provider_rejected(self):

        payload = dict(self.run.request_payload)

        payload["provider"] = "UNKNOWN"

        self.run.request_payload = payload

        self.run.save(
            update_fields=["request_payload"]
        )

        with self.assertRaises(CollectionPayloadError):
            self.execute()

        self.assert_failed()

        self.mock_fetch.assert_not_called()

    def test_download_failure_finalizes_run(self):

        self.mock_fetch.side_effect = RuntimeError(
            "Simulated download failure"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "Simulated download failure",
        ):
            self.execute()

        self.assert_failed()

        self.mock_register.assert_not_called()

    def test_registration_failure_removes_staging(self):

        self.mock_register.side_effect = RuntimeError(
            "Simulated registration failure"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "Simulated registration failure",
        ):
            self.execute()

        self.assert_failed()

        self.staging_pdf.unlink.assert_called_once_with(
            missing_ok=True
        )

    def test_success_removes_staging(self):

        self.execute()

        self.staging_pdf.unlink.assert_called_once_with(
            missing_ok=True
        )

    def test_cleanup_failure_preserves_success(self):

        self.staging_pdf.unlink.side_effect = OSError(
            "Simulated cleanup failure"
        )

        result = self.execute()

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

    def test_duplicate_registration_is_successful(self):

        self.mock_register.return_value = (
            self.document,
            True,
        )

        result = self.execute()

        self.assertTrue(result["duplicate"])

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

    def test_original_request_payload_preserved(self):

        original_payload = dict(
            self.run.request_payload
        )

        self.execute()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.request_payload,
            original_payload,
        )

        self.assertIsNotNone(
            self.run.execution_started_at
        )
