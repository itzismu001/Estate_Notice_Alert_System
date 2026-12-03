from threading import Event
from unittest.mock import patch
from uuid import UUID

from django.db import transaction
from django.test import TransactionTestCase

from collection.models import CollectionRun
from collection.tasks import execute_collection_run_task

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_payload_loader import (
    CollectionPayloadError,
)

from collection.services.collection_heartbeat_worker import (
    CollectionHeartbeatWorker,
)

from sources.models import Source


class ManualCollectionHeartbeatTests(
    TransactionTestCase
):

    def setUp(self):

        self.source = Source.objects.create(
            name="Manual Heartbeat Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.payload = [{
            "source_id": self.source.id,
            "pdf_url": "https://example.com/sample.pdf",
            "title": "Sample Newspaper",
            "publication_date": "2026-12-01",
        }]

        self.run = create_manual_collection_request(
            self.payload
        )

        self.download = self.enterContext(
            patch(
                "collection.services.collection_runner."
                "download_and_register_pdf"
            )
        )

        self.worker_class = self.enterContext(
            patch(
                "collection.tasks.CollectionHeartbeatWorker"
            )
        )

        self.worker = self.worker_class.return_value

    def test_manual_task_starts_heartbeat(self):

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        self.worker_class.assert_called_once()

        self.worker.__enter__.assert_called_once()

        self.worker.__exit__.assert_called_once()

    def test_heartbeat_receives_claimed_token(self):

        execute_collection_run_task.run(
            self.run.id
        )

        self.run.refresh_from_db()

        self.assertIsInstance(
            self.run.execution_token,
            UUID,
        )

        self.worker_class.assert_called_once_with(
            collection_run_id=self.run.id,
            execution_token=self.run.execution_token,
        )

    def test_celery_execution_identity_persisted(self):

        execute_collection_run_task.push_request(
            id="manual-collection-task-123",
            hostname="collection-worker@test",
        )

        try:

            execute_collection_run_task.run(
                self.run.id
            )

        finally:

            execute_collection_run_task.pop_request()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.celery_task_id,
            "manual-collection-task-123",
        )

        self.assertEqual(
            self.run.worker_hostname,
            "collection-worker@test",
        )

    def test_duplicate_task_does_not_start_heartbeat(self):

        execute_collection_run_task.run(
            self.run.id
        )

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertTrue(result["skipped"])

        self.worker_class.assert_called_once()

        self.download.assert_called_once()

    def test_running_collection_does_not_start_heartbeat(self):

        claim_collection_run(self.run.id)

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertTrue(result["skipped"])

        self.worker_class.assert_not_called()

        self.download.assert_not_called()

    def test_legacy_request_without_payload_skipped(self):

        legacy = CollectionRun.objects.create()

        result = execute_collection_run_task.run(
            legacy.id
        )

        self.assertTrue(result["skipped"])

        self.worker_class.assert_not_called()

    def test_legacy_request_with_payload_uses_heartbeat(self):

        legacy = CollectionRun.objects.create()

        result = execute_collection_run_task.run(
            legacy.id,
            self.payload,
        )

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        self.worker_class.assert_called_once()

    def test_invalid_payload_stops_heartbeat(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            request_schema_version=99
        )

        with self.assertRaises(
            CollectionPayloadError
        ):

            execute_collection_run_task.run(
                self.run.id
            )

        self.worker.__enter__.assert_called_once()

        self.worker.__exit__.assert_called_once()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.FAILED,
        )

    def test_download_failure_stops_heartbeat(self):

        self.download.side_effect = RuntimeError(
            "Simulated download failure"
        )

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertEqual(
            result["status"],
            "FAILED",
        )

        self.worker.__exit__.assert_called_once()

    def test_heartbeat_active_during_download(self):

        def download(**kwargs):

            self.worker.__enter__.assert_called_once()

            self.worker.__exit__.assert_not_called()

        self.download.side_effect = download

        execute_collection_run_task.run(
            self.run.id
        )

        self.worker.__exit__.assert_called_once()

    def test_outer_transaction_does_not_start_thread(self):

        with transaction.atomic():

            result = execute_collection_run_task.run(
                self.run.id
            )

            self.assertEqual(
                result["status"],
                "COMPLETED",
            )

        self.worker_class.assert_not_called()

    def test_real_thread_updates_postgresql_heartbeat(self):

        workers = []

        def create_worker(**kwargs):

            worker = CollectionHeartbeatWorker(
                **kwargs,
                interval=0.05,
            )

            workers.append(worker)

            self.addCleanup(worker.stop)

            return worker

        self.worker_class.side_effect = create_worker

        def download(**kwargs):

            initial = CollectionRun.objects.get(
                pk=self.run.id
            ).heartbeat_at

            waiter = Event()

            for _ in range(100):

                waiter.wait(0.05)

                current = CollectionRun.objects.get(
                    pk=self.run.id
                ).heartbeat_at

                if current > initial:

                    return

            self.fail(
                "Background heartbeat was not refreshed."
            )

        self.download.side_effect = download

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        self.assertEqual(len(workers), 1)

        self.assertFalse(
            workers[0].thread.is_alive()
        )

        self.run.refresh_from_db()

        self.assertGreater(
            self.run.heartbeat_at,
            self.run.execution_started_at,
        )
