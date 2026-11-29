from pathlib import Path
from threading import Event
from unittest.mock import patch

from django.db import transaction
from django.test import TransactionTestCase

from sources.models import Source
from documents.models import ProcessingJob, SourceDocument

from documents.services.heartbeat_worker import (
    ProcessingHeartbeatWorker,
)

from documents.services.processing_heartbeat import (
    refresh_processing_heartbeat,
)

from documents.services.processing_runner import (
    execute_document_processing,
)


RUNNER = "documents.services.processing_runner"

REFRESH = (
    "documents.services.heartbeat_worker."
    "refresh_processing_heartbeat"
)


class RunnerHeartbeatTests(TransactionTestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Runner Heartbeat Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Runner Heartbeat Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.workers = []
        self.refreshed = Event()

    def create_worker(self, **kwargs):
        worker = ProcessingHeartbeatWorker(
            **kwargs,
            interval=0.05,
        )

        self.workers.append(worker)
        self.addCleanup(worker.stop)

        return worker

    def real_refresh(self, **kwargs):
        result = refresh_processing_heartbeat(
            **kwargs
        )

        if result:
            self.refreshed.set()

        return result

    def test_heartbeat_updates_during_processing(self):

        def simulated_processing(*args, **kwargs):
            job = ProcessingJob.objects.get(
                document=self.document,
                status=ProcessingJob.Status.RUNNING,
            )

            initial_heartbeat = job.started_at

            self.assertTrue(
                self.refreshed.wait(10)
            )

            job.refresh_from_db()

            self.assertGreater(
                job.heartbeat_at,
                initial_heartbeat,
            )

            self.assertEqual(
                job.worker_hostname,
                "heartbeat-test-worker",
            )

            return {
                "pipeline_version": "test",
                "total_pages": 1,
                "completed_pages": 1,
                "pages": [{}],
                "total_notices": 0,
            }

        with (
            patch(
                RUNNER + ".ProcessingHeartbeatWorker",
                side_effect=self.create_worker,
            ),
            patch(
                REFRESH,
                side_effect=self.real_refresh,
            ),
            patch(
                RUNNER + ".resolve_document_path",
                return_value=Path("test.pdf"),
            ),
            patch(
                RUNNER + ".process_pdf",
                side_effect=simulated_processing,
            ),
            patch(
                RUNNER + ".save_document_pages",
                return_value={},
            ),
        ):
            result = execute_document_processing(
                document_id=self.document.id,
                worker_hostname="heartbeat-test-worker",
                enable_heartbeat=True,
            )

        self.assertFalse(result["skipped"])

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.COMPLETED,
        )

        job = ProcessingJob.objects.get(
            document=self.document
        )

        self.assertEqual(
            job.status,
            ProcessingJob.Status.COMPLETED,
        )

        self.assertEqual(len(self.workers), 1)

        self.assertFalse(
            self.workers[0].thread.is_alive()
        )

    def test_heartbeat_stops_on_processing_failure(self):

        def simulated_failure(*args, **kwargs):
            self.assertTrue(
                self.refreshed.wait(10)
            )

            raise RuntimeError(
                "Simulated processing failure"
            )

        with (
            patch(
                RUNNER + ".ProcessingHeartbeatWorker",
                side_effect=self.create_worker,
            ),
            patch(
                REFRESH,
                side_effect=self.real_refresh,
            ),
            patch(
                RUNNER + ".resolve_document_path",
                return_value=Path("test.pdf"),
            ),
            patch(
                RUNNER + ".process_pdf",
                side_effect=simulated_failure,
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Simulated processing failure",
            ):
                execute_document_processing(
                    document_id=self.document.id,
                    enable_heartbeat=True,
                )

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.FAILED,
        )

        job = ProcessingJob.objects.get(
            document=self.document
        )

        self.assertEqual(
            job.status,
            ProcessingJob.Status.FAILED,
        )

        self.assertFalse(
            self.workers[0].thread.is_alive()
        )

    def test_outer_transaction_rejected_without_mutation(self):

        with transaction.atomic():

            with self.assertRaisesRegex(
                RuntimeError,
                "Heartbeat requires a committed processing job",
            ):
                execute_document_processing(
                    document_id=self.document.id,
                    enable_heartbeat=True,
                )

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertFalse(
            ProcessingJob.objects.filter(
                document=self.document
            ).exists()
        )

    def test_disabled_heartbeat_does_not_start_thread(self):

        with (
            patch(
                RUNNER + ".ProcessingHeartbeatWorker"
            ) as heartbeat,
            patch(
                RUNNER + ".resolve_document_path",
                side_effect=FileNotFoundError(
                    "Test PDF missing"
                ),
            ),
        ):
            with self.assertRaises(FileNotFoundError):
                execute_document_processing(
                    document_id=self.document.id,
                    enable_heartbeat=False,
                )

        heartbeat.assert_not_called()

    def test_disabled_heartbeat_has_no_timestamp(self):

        with patch(
            RUNNER + ".resolve_document_path",
            side_effect=FileNotFoundError(
                "Test PDF missing"
            ),
        ):
            with self.assertRaises(FileNotFoundError):
                execute_document_processing(
                    document_id=self.document.id,
                    enable_heartbeat=False,
                )

        job = ProcessingJob.objects.get(
            document=self.document
        )

        self.assertIsNone(job.heartbeat_at)

        self.assertIsNotNone(
            job.execution_token
        )

        self.assertEqual(
            job.status,
            ProcessingJob.Status.FAILED,
        )
