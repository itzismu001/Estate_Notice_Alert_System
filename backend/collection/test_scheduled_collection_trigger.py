from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.db import (
    close_old_connections,
    connections,
    transaction,
)

from django.test import TransactionTestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.tasks import (
    fetch_and_register_indupaper_daily,
)

from sources.models import Source


class ScheduledCollectionTriggerTests(
    TransactionTestCase
):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            region="Delhi",
            language="English",
            is_active=True,
        )

        self.today = timezone.localdate()

        publisher = patch(
            "collection.tasks."
            "execute_scheduled_collection_task.delay"
        )

        date_patcher = patch(
            "collection.tasks.timezone.localdate",
            return_value=self.today,
        )

        self.mock_publish = publisher.start()
        date_patcher.start()

        self.addCleanup(publisher.stop)
        self.addCleanup(date_patcher.stop)

    def trigger(self):

        return fetch_and_register_indupaper_daily.run()

    def test_trigger_creates_persistent_request(self):

        result = self.trigger()

        run = CollectionRun.objects.get()

        self.assertEqual(run.status, "PENDING")

        self.assertEqual(
            run.request_type,
            "SCHEDULED",
        )

        self.assertEqual(
            run.request_schema_version,
            1,
        )

        self.assertEqual(
            run.request_payload,
            {
                "schema_version": 1,
                "request_type": "SCHEDULED",
                "provider": "INDUPAPER",
                "source_id": self.source.id,
                "publication_date": (
                    self.today.isoformat()
                ),
            },
        )

        self.assertEqual(
            result["collection_run_id"],
            run.id,
        )

        self.assertEqual(
            result["publication_outcome"],
            "RETURNED_SUCCESSFULLY",
        )

    def test_publication_uses_only_run_id(self):

        self.trigger()

        run = CollectionRun.objects.get()

        self.mock_publish.assert_called_once_with(
            run.id
        )

    def test_request_committed_before_publication(self):

        def read_request(run_id):

            close_old_connections()

            try:

                return CollectionRun.objects.get(
                    pk=run_id
                ).request_payload

            finally:

                connections.close_all()

        def publish(run_id):

            with ThreadPoolExecutor(
                max_workers=1
            ) as executor:

                payload = executor.submit(
                    read_request,
                    run_id,
                ).result(timeout=10)

            self.assertEqual(
                payload["source_id"],
                self.source.id,
            )

        self.mock_publish.side_effect = publish

        result = self.trigger()

        self.assertEqual(
            result["publication_outcome"],
            "RETURNED_SUCCESSFULLY",
        )

    def test_publication_failure_preserves_request(self):

        self.mock_publish.side_effect = ConnectionError(
            "Simulated Redis unavailable"
        )

        result = self.trigger()

        run = CollectionRun.objects.get()

        self.assertEqual(run.status, "PENDING")

        self.assertIsNone(run.finished_at)

        self.assertIsNone(run.execution_started_at)

        self.assertIn(
            "publication outcome unknown",
            run.error_message,
        )

        self.assertEqual(
            result["publication_outcome"],
            "UNKNOWN",
        )

        self.assertTrue(
            result["publication_failure_recorded"]
        )

        self.assertEqual(
            run.request_payload["source_id"],
            self.source.id,
        )

    def test_late_failure_preserves_running_request(self):

        def publish(run_id):

            claim_collection_run(run_id)

            raise ConnectionError(
                "Late publication failure"
            )

        self.mock_publish.side_effect = publish

        result = self.trigger()

        run = CollectionRun.objects.get()

        self.assertEqual(run.status, "RUNNING")

        self.assertEqual(run.error_message, "")

        self.assertFalse(
            result["publication_failure_recorded"]
        )

    def test_late_failure_preserves_completed_request(self):

        def publish(run_id):

            owned_run, claimed = claim_collection_run(run_id)
            assert claimed

            finalize_collection_run(
                run_id,
                execution_token=owned_run.execution_token,
                successful=1,
                failed=0,
            )

            raise ConnectionError(
                "Late publication failure"
            )

        self.mock_publish.side_effect = publish

        result = self.trigger()

        run = CollectionRun.objects.get()

        self.assertEqual(run.status, "COMPLETED")

        self.assertEqual(
            run.successful_documents,
            1,
        )

        self.assertEqual(run.error_message, "")

        self.assertFalse(
            result["publication_failure_recorded"]
        )

    def test_inactive_source_prevents_publication(self):

        self.source.is_active = False

        self.source.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(Source.DoesNotExist):
            self.trigger()

        self.assertEqual(
            CollectionRun.objects.count(),
            0,
        )

        self.mock_publish.assert_not_called()

    def test_missing_source_prevents_publication(self):

        self.source.delete()

        with self.assertRaises(Source.DoesNotExist):
            self.trigger()

        self.assertEqual(
            CollectionRun.objects.count(),
            0,
        )

        self.mock_publish.assert_not_called()

    def test_atomic_context_prevents_publication(self):

        with transaction.atomic():

            with self.assertRaisesRegex(
                RuntimeError,
                "autocommit context",
            ):
                self.trigger()

        self.assertEqual(
            CollectionRun.objects.count(),
            0,
        )

        self.mock_publish.assert_not_called()

    @patch(
        "collection.services.indupaper_fetcher.run"
    )
    def test_trigger_does_not_download_pdf(
        self,
        mock_fetch,
    ):

        self.trigger()

        mock_fetch.assert_not_called()

    def test_successful_publication_preserves_claim(self):

        def publish(run_id):

            claim_collection_run(run_id)

        self.mock_publish.side_effect = publish

        result = self.trigger()

        self.assertEqual(
            result["status"],
            "RUNNING",
        )

        self.assertEqual(
            result["publication_outcome"],
            "RETURNED_SUCCESSFULLY",
        )
