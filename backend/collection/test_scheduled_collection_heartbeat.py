from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import UUID

from django.db import transaction
from django.test import TransactionTestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.tasks import (
    execute_scheduled_collection_task,
)

from collection.services.collection_requests import (
    create_scheduled_collection_request,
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


class ScheduledCollectionHeartbeatTests(
    TransactionTestCase
):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=timezone.localdate(),
        )

        directory = TemporaryDirectory()

        self.addCleanup(directory.cleanup)

        self.pdf_path = (
            Path(directory.name) / "sample.pdf"
        )

        self.pdf_path.write_bytes(
            b"%PDF-1.4\n"
        )

        self.fetch = self.enterContext(
            patch(
                "collection.services.indupaper_fetcher.run",
                return_value=self.pdf_path,
            )
        )

        self.register = self.enterContext(
            patch(
                "collection.services.local_pdf_registrar."
                "register_local_pdf"
            )
        )

        self.document = type(
            "MockDocument",
            (),
            {"id": 123},
        )()

        self.register.return_value = (
            self.document,
            False,
        )

        self.worker_class = self.enterContext(
            patch(
                "collection.tasks.CollectionHeartbeatWorker"
            )
        )

        self.worker = self.worker_class.return_value

    def execute(self):

        return execute_scheduled_collection_task.run(
            self.run.id
        )

    def test_scheduled_task_starts_heartbeat(self):

        result = self.execute()

        self.assertEqual(
            result["status"],
            "COMPLETED",
        )

        self.worker_class.assert_called_once()

        self.worker.__enter__.assert_called_once()

        self.worker.__exit__.assert_called_once()

    def test_heartbeat_receives_execution_token(self):

        self.execute()

        self.run.refresh_from_db()

        self.assertIsInstance(
            self.run.execution_token,
            UUID,
        )

        self.worker_class.assert_called_once_with(
            collection_run_id=self.run.id,
            execution_token=self.run.execution_token,
        )

    def test_celery_identity_persisted(self):

        execute_scheduled_collection_task.push_request(
            id="scheduled-task-123",
            hostname="scheduled-worker@test",
        )

        try:

            self.execute()

        finally:

            execute_scheduled_collection_task.pop_request()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.celery_task_id,
            "scheduled-task-123",
        )

        self.assertEqual(
            self.run.worker_hostname,
            "scheduled-worker@test",
        )

    def test_duplicate_task_does_not_start_heartbeat(self):

        self.execute()

        result = self.execute()

        self.assertTrue(result["skipped"])

        self.worker_class.assert_called_once()

        self.fetch.assert_called_once()

        self.register.assert_called_once()

    def test_running_collection_skipped(self):

        claim_collection_run(self.run.id)

        result = self.execute()

        self.assertTrue(result["skipped"])

        self.worker_class.assert_not_called()

        self.fetch.assert_not_called()

    def test_incorrect_request_type_skipped(self):

        legacy = CollectionRun.objects.create()

        result = execute_scheduled_collection_task.run(
            legacy.id
        )

        self.assertTrue(result["skipped"])

        self.worker_class.assert_not_called()

    def test_invalid_payload_stops_heartbeat(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            request_schema_version=99
        )

        with self.assertRaises(
            CollectionPayloadError
        ):

            self.execute()

        self.worker.__exit__.assert_called_once()

        self.fetch.assert_not_called()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "FAILED",
        )

    def test_fetch_failure_stops_heartbeat(self):

        self.fetch.side_effect = RuntimeError(
            "Simulated newspaper download failure"
        )

        with self.assertRaises(RuntimeError):

            self.execute()

        self.worker.__exit__.assert_called_once()

        self.register.assert_not_called()

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "FAILED",
        )

    def test_registration_failure_stops_heartbeat(self):

        self.register.side_effect = RuntimeError(
            "Simulated registration failure"
        )

        with self.assertRaises(RuntimeError):

            self.execute()

        self.worker.__exit__.assert_called_once()

        self.assertFalse(
            self.pdf_path.exists()
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "FAILED",
        )

    def test_heartbeat_active_during_fetch(self):

        def fetch(**kwargs):

            self.worker.__enter__.assert_called_once()

            self.worker.__exit__.assert_not_called()

            return self.pdf_path

        self.fetch.side_effect = fetch

        self.execute()

        self.worker.__exit__.assert_called_once()

    def test_heartbeat_active_during_registration(self):

        def register(**kwargs):

            self.worker.__enter__.assert_called_once()

            self.worker.__exit__.assert_not_called()

            return self.document, False

        self.register.side_effect = register

        self.execute()

        self.worker.__exit__.assert_called_once()

    def test_outer_transaction_skips_background_thread(self):

        with transaction.atomic():

            result = self.execute()

            self.assertEqual(
                result["status"],
                "COMPLETED",
            )

        self.worker_class.assert_not_called()

    def test_real_postgresql_heartbeat_refresh(self):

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

        def fetch(**kwargs):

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

                    return self.pdf_path

            self.fail(
                "Scheduled heartbeat was not refreshed."
            )

        self.fetch.side_effect = fetch

        result = self.execute()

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
