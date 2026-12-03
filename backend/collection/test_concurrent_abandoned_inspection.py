from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event

from django.db import (
    connection,
    connections,
    close_old_connections,
    transaction,
)

from django.test import TransactionTestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_heartbeat import (
    refresh_collection_heartbeat,
)

from collection.services.collection_execution_ownership import (
    lock_collection_execution_owner,
)

from collection.services.abandoned_collection_detection import (
    inspect_abandoned_collection_runs,
)


class ConcurrentAbandonedInspectionTests(TransactionTestCase):

    def setUp(self):

        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL required")

        run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        self.run_id = self.run.id
        self.token = self.run.execution_token

        now = timezone.now()

        CollectionRun.objects.filter(
            pk=self.run_id
        ).update(
            heartbeat_at=now - timedelta(seconds=600),
            execution_started_at=now - timedelta(seconds=660),
        )

        self.run.refresh_from_db()

    @staticmethod
    def thread_call(function):

        close_old_connections()

        try:
            return function()
        finally:
            connections.close_all()

    def execute(self, function):

        with ThreadPoolExecutor(max_workers=1) as executor:

            return executor.submit(
                self.thread_call,
                function,
            ).result(timeout=30)

    def inspect_ids(self):

        report = inspect_abandoned_collection_runs()

        return [
            item["collection_run_id"]
            for item in report["results"]
        ]

    def refresh(self):

        return refresh_collection_heartbeat(
            collection_run_id=self.run_id,
            execution_token=self.token,
        )

    def test_inspection_before_refresh(self):

        self.assertEqual(
            self.execute(self.inspect_ids),
            [self.run_id],
        )

    def test_inspection_after_refresh(self):

        self.assertTrue(
            self.execute(self.refresh)
        )

        self.assertEqual(
            self.execute(self.inspect_ids),
            [],
        )

    def test_uncommitted_heartbeat_not_visible(self):

        updated = Event()
        release = Event()

        def writer():

            with transaction.atomic():

                result = self.refresh()

                updated.set()

                if not release.wait(timeout=30):
                    raise TimeoutError("Commit timed out")

                return result

        with ThreadPoolExecutor(max_workers=2) as executor:

            writing = executor.submit(
                self.thread_call,
                writer,
            )

            try:

                self.assertTrue(
                    updated.wait(timeout=15)
                )

                reading = executor.submit(
                    self.thread_call,
                    self.inspect_ids,
                )

                self.assertEqual(
                    reading.result(timeout=15),
                    [self.run_id],
                )

            finally:

                release.set()

            self.assertTrue(
                writing.result(timeout=30)
            )

        self.assertEqual(
            self.execute(self.inspect_ids),
            [],
        )

    def test_rolled_back_heartbeat_remains_stale(self):

        original = self.run.heartbeat_at

        def writer():

            with transaction.atomic():

                result = self.refresh()

                transaction.set_rollback(True)

                return result

        self.assertTrue(
            self.execute(writer)
        )

        self.assertEqual(
            self.execute(self.inspect_ids),
            [self.run_id],
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            original,
        )

    def test_revoked_execution_excluded(self):

        def revoke():

            with transaction.atomic():

                run = lock_collection_execution_owner(
                    collection_run_id=self.run_id,
                    execution_token=self.token,
                )

                run.ownership_revoked_at = timezone.now()

                run.save(
                    update_fields=["ownership_revoked_at"]
                )

        self.execute(revoke)

        self.assertEqual(
            self.execute(self.inspect_ids),
            [],
        )

        self.assertFalse(
            self.execute(self.refresh)
        )

    def test_finalized_execution_excluded(self):

        def finalize():

            run = finalize_collection_run(
                self.run_id,
                execution_token=self.token,
                successful=1,
                failed=0,
            )

            return run.status

        self.assertEqual(
            self.execute(finalize),
            CollectionRun.Status.COMPLETED,
        )

        self.assertEqual(
            self.execute(self.inspect_ids),
            [],
        )

    def test_concurrent_inspectors_consistent(self):

        barrier = Barrier(4, timeout=15)

        def inspect():

            barrier.wait()

            return self.inspect_ids()

        with ThreadPoolExecutor(max_workers=4) as executor:

            futures = [
                executor.submit(
                    self.thread_call,
                    inspect,
                )
                for _ in range(4)
            ]

            results = [
                future.result(timeout=30)
                for future in futures
            ]

        self.assertEqual(
            results,
            [[self.run_id]] * 4,
        )

    def test_concurrent_inspection_has_no_writes(self):

        before = list(
            CollectionRun.objects.order_by("id").values()
        )

        barrier = Barrier(4, timeout=15)

        def inspect():

            barrier.wait()

            return inspect_abandoned_collection_runs()

        with ThreadPoolExecutor(max_workers=4) as executor:

            futures = [
                executor.submit(
                    self.thread_call,
                    inspect,
                )
                for _ in range(4)
            ]

            reports = [
                future.result(timeout=30)
                for future in futures
            ]

        for report in reports:

            self.assertTrue(report["read_only"])

            self.assertEqual(report["selected"], 1)

            self.assertFalse(
                report["results"][0]["worker_death_confirmed"]
            )

        after = list(
            CollectionRun.objects.order_by("id").values()
        )

        self.assertEqual(before, after)
