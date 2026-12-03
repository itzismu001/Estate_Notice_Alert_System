from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError
from django.test import SimpleTestCase

from collection.services.collection_heartbeat_worker import (
    CollectionHeartbeatWorker,
)


MODULE = (
    "collection.services.collection_heartbeat_worker"
)


class CollectionHeartbeatWorkerTests(SimpleTestCase):

    def setUp(self):

        self.token = uuid4()

        self.refresh = self.enterContext(
            patch(
                f"{MODULE}.refresh_collection_heartbeat",
                return_value=True,
            )
        )

        self.close_old = self.enterContext(
            patch(
                f"{MODULE}.close_old_connections"
            )
        )

        self.connections = self.enterContext(
            patch(
                f"{MODULE}.connections"
            )
        )

    def make_worker(self, interval=0.01):

        worker = CollectionHeartbeatWorker(
            collection_run_id=123,
            execution_token=self.token,
            interval=interval,
        )

        self.addCleanup(worker.stop)

        return worker

    def test_default_interval(self):

        worker = CollectionHeartbeatWorker(
            collection_run_id=123,
            execution_token=self.token,
        )

        self.assertEqual(worker.interval, 30)

    def test_invalid_intervals_rejected(self):

        for interval in (
            0,
            -1,
            True,
            "30",
            None,
            float("inf"),
            float("nan"),
        ):

            with self.subTest(interval=interval):

                with self.assertRaises(ValueError):

                    self.make_worker(interval)

    def test_worker_starts_and_stops(self):

        worker = self.make_worker(interval=60)

        result = worker.start()

        self.assertIs(result, worker)
        self.assertTrue(worker.thread.is_alive())
        self.assertTrue(worker.thread.daemon)

        self.assertTrue(worker.stop())

        self.assertFalse(worker.thread.is_alive())

    def test_heartbeat_receives_execution_identity(self):

        refreshed = Event()

        def refresh(**kwargs):

            refreshed.set()

            return True

        self.refresh.side_effect = refresh

        worker = self.make_worker()

        worker.start()

        self.assertTrue(
            refreshed.wait(timeout=3)
        )

        worker.stop()

        self.refresh.assert_called_with(
            collection_run_id=123,
            execution_token=self.token,
        )

    def test_periodic_heartbeat_refresh(self):

        refreshed = Event()
        calls = []

        def refresh(**kwargs):

            calls.append(kwargs)

            if len(calls) >= 3:

                refreshed.set()

            return True

        self.refresh.side_effect = refresh

        worker = self.make_worker()

        worker.start()

        self.assertTrue(
            refreshed.wait(timeout=3)
        )

        worker.stop()

        self.assertGreaterEqual(
            len(calls),
            3,
        )

    def test_ownership_loss_stops_worker(self):

        self.refresh.return_value = False

        worker = self.make_worker()

        worker.start()

        self.assertTrue(
            worker.ownership_lost.wait(timeout=3)
        )

        worker.thread.join(timeout=3)

        self.assertFalse(worker.thread.is_alive())

        self.refresh.assert_called_once()

    def test_database_failure_allows_retry(self):

        recovered = Event()
        calls = []

        def refresh(**kwargs):

            calls.append(kwargs)

            if len(calls) == 1:

                raise OperationalError(
                    "Simulated database failure"
                )

            recovered.set()

            return True

        self.refresh.side_effect = refresh

        worker = self.make_worker()

        with self.assertLogs(MODULE, level="ERROR"):

            worker.start()

            self.assertTrue(
                recovered.wait(timeout=3)
            )

            worker.stop()

        self.assertGreaterEqual(len(calls), 2)

        self.assertFalse(
            worker.ownership_lost.is_set()
        )

    def test_database_connections_are_closed(self):

        refreshed = Event()

        def refresh(**kwargs):

            refreshed.set()

            return True

        self.refresh.side_effect = refresh

        worker = self.make_worker()

        worker.start()

        self.assertTrue(
            refreshed.wait(timeout=3)
        )

        worker.stop()

        self.close_old.assert_called()

        self.connections.close_all.assert_called()

    def test_context_manager_stops_worker(self):

        worker = self.make_worker(interval=60)

        with worker as active:

            self.assertIs(active, worker)

            self.assertTrue(
                worker.thread.is_alive()
            )

        self.assertFalse(worker.thread.is_alive())

    def test_context_manager_preserves_exception(self):

        worker = self.make_worker(interval=60)

        with self.assertRaisesRegex(
            RuntimeError,
            "Simulated collection failure",
        ):

            with worker:

                raise RuntimeError(
                    "Simulated collection failure"
                )

        self.assertFalse(worker.thread.is_alive())

    def test_duplicate_start_rejected(self):

        worker = self.make_worker(interval=60)

        worker.start()

        with self.assertRaises(RuntimeError):

            worker.start()

    def test_stop_before_start(self):

        worker = self.make_worker()

        self.assertTrue(worker.stop())

        self.assertIsNone(worker.thread)

        self.refresh.assert_not_called()

    def test_start_after_stop_rejected(self):

        worker = self.make_worker()

        worker.stop()

        with self.assertRaises(RuntimeError):

            worker.start()

    def test_repeated_stop_is_safe(self):

        worker = self.make_worker(interval=60)

        worker.start()

        self.assertTrue(worker.stop())

        self.assertTrue(worker.stop())

    def test_shutdown_timeout_reported(self):

        entered = Event()
        release = Event()

        def refresh(**kwargs):

            entered.set()

            release.wait(timeout=5)

            return True

        self.refresh.side_effect = refresh

        worker = self.make_worker()

        worker.start()

        try:

            self.assertTrue(
                entered.wait(timeout=3)
            )

            with self.assertLogs(
                MODULE,
                level="WARNING",
            ):

                result = worker.stop(
                    timeout=0.01
                )

            self.assertFalse(result)

        finally:

            release.set()

            worker.stop(timeout=3)

        self.assertFalse(worker.thread.is_alive())
