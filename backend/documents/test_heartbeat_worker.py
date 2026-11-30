from datetime import timedelta
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError
from django.test import TransactionTestCase, SimpleTestCase
from django.utils import timezone

from sources.models import Source
from documents.models import ProcessingJob, SourceDocument

from documents.services.heartbeat_worker import (
    ProcessingHeartbeatWorker,
)

from documents.services.processing_heartbeat import (
    refresh_processing_heartbeat,
)


REFRESH_PATH = (
    "documents.services.heartbeat_worker."
    "refresh_processing_heartbeat"
)


class HeartbeatLifecycleTests(SimpleTestCase):

    def make_worker(self):
        return ProcessingHeartbeatWorker(
            document_id=1,
            job_id=1,
            execution_token=uuid4(),
            interval=0.01,
        )

    def test_invalid_interval_rejected(self):
        with self.assertRaises(ValueError):
            ProcessingHeartbeatWorker(
                document_id=1,
                job_id=1,
                execution_token=uuid4(),
                interval=0,
            )

    def test_stop_before_start(self):
        worker = self.make_worker()
        self.assertTrue(worker.stop())

    @patch(REFRESH_PATH)
    def test_thread_starts_and_stops(self, mock_refresh):
        refreshed = Event()

        def refresh(**kwargs):
            refreshed.set()
            return True

        mock_refresh.side_effect = refresh

        worker = self.make_worker()

        try:
            worker.start()
            self.assertTrue(refreshed.wait(5))
        finally:
            self.assertTrue(worker.stop())

        self.assertFalse(worker.thread.is_alive())

    @patch(REFRESH_PATH, return_value=False)
    def test_ownership_loss_stops_thread(self, mock_refresh):
        worker = self.make_worker()

        try:
            worker.start()

            self.assertTrue(
                worker.ownership_lost.wait(5)
            )
        finally:
            self.assertTrue(worker.stop())

        mock_refresh.assert_called_once()
        self.assertFalse(worker.thread.is_alive())

    @patch(REFRESH_PATH, return_value=True)
    def test_duplicate_start_rejected(self, mock_refresh):
        worker = self.make_worker()

        try:
            worker.start()

            with self.assertRaises(RuntimeError):
                worker.start()
        finally:
            worker.stop()

    @patch(REFRESH_PATH, return_value=True)
    def test_context_manager_stops_thread(self, mock_refresh):
        worker = self.make_worker()

        with worker:
            self.assertTrue(worker.thread.is_alive())

        self.assertFalse(worker.thread.is_alive())

    @patch(REFRESH_PATH, return_value=True)
    def test_context_manager_stops_on_exception(
        self, mock_refresh
    ):
        worker = self.make_worker()

        with self.assertRaisesRegex(
            RuntimeError, "Simulated processing failure"
        ):
            with worker:
                raise RuntimeError(
                    "Simulated processing failure"
                )

        self.assertFalse(worker.thread.is_alive())

    @patch(REFRESH_PATH)
    def test_database_failure_retries(self, mock_refresh):
        refreshed = Event()
        attempts = []

        def refresh(**kwargs):
            attempts.append(1)

            if len(attempts) == 1:
                raise OperationalError(
                    "Simulated database failure"
                )

            refreshed.set()
            return True

        mock_refresh.side_effect = refresh
        worker = self.make_worker()

        try:
            worker.start()
            self.assertTrue(refreshed.wait(5))
        finally:
            self.assertTrue(worker.stop())

        self.assertGreaterEqual(len(attempts), 2)


class HeartbeatDatabaseTests(TransactionTestCase):

    def test_background_thread_updates_database(self):
        source = Source.objects.create(
            name="Background Heartbeat Test",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        document = SourceDocument.objects.create(
            source=source,
            title="Background Heartbeat PDF",
            status=SourceDocument.Status.PROCESSING,
        )

        previous = timezone.now() - timedelta(minutes=2)

        job = ProcessingJob.objects.create(
            document=document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=previous,
            started_at=timezone.now(),
        )

        refreshed = Event()

        def real_refresh(**kwargs):
            result = refresh_processing_heartbeat(
                **kwargs
            )

            if result:
                refreshed.set()

            return result

        worker = ProcessingHeartbeatWorker(
            document_id=document.id,
            job_id=job.id,
            execution_token=job.execution_token,
            interval=0.05,
        )

        with patch(
            REFRESH_PATH,
            side_effect=real_refresh,
        ):
            try:
                worker.start()
                self.assertTrue(refreshed.wait(10))
            finally:
                self.assertTrue(worker.stop())

        job.refresh_from_db()

        self.assertGreater(
            job.heartbeat_at,
            previous,
        )

        self.assertEqual(
            job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertFalse(worker.thread.is_alive())
