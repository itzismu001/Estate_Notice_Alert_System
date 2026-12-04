from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import (
    connection,
    connections,
    transaction,
    close_old_connections,
)
from django.test import TransactionTestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_heartbeat import (
    refresh_collection_heartbeat,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL row locking is required.",
)
class ConcurrentAttemptLifecycleTests(TransactionTestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        self.run_id = self.run.id
        self.token = self.run.execution_token
        self.attempt_id = self.run.execution_attempts.get().id

    def race(self, *operations):

        barrier = Barrier(len(operations))

        def execute(operation):

            close_old_connections()

            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET lock_timeout = '10s'"
                    )
                    cursor.execute(
                        "SET statement_timeout = '20s'"
                    )

                barrier.wait(timeout=15)

                return operation()

            finally:
                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=len(operations)
        ) as executor:

            futures = [
                executor.submit(execute, operation)
                for operation in operations
            ]

            return [
                future.result(timeout=40)
                for future in futures
            ]

    def heartbeat(self):

        return refresh_collection_heartbeat(
            collection_run_id=self.run_id,
            execution_token=self.token,
        )

    def finalize(self, successful=1, failed=0):

        try:
            finalize_collection_run(
                collection_run_id=self.run_id,
                execution_token=self.token,
                successful=successful,
                failed=failed,
                error_message=(
                    "Simulated download failure"
                    if failed else ""
                ),
            )

            return True

        except CollectionExecutionOwnershipLost:
            return False

    @transaction.atomic
    def simulate_revocation(self):

        # Test-only operation. This is not the
        # production abandoned collection recovery service.

        try:
            run = lock_collection_execution_owner(
                collection_run_id=self.run_id,
                execution_token=self.token,
            )

        except CollectionExecutionOwnershipLost:
            return False

        attempt = (
            CollectionExecutionAttempt.objects
            .select_for_update()
            .get(
                collection_run_id=self.run_id,
                execution_token=self.token,
            )
        )

        now = timezone.now()

        run.ownership_revoked_at = now
        run.status = CollectionRun.Status.FAILED
        run.finished_at = now
        run.error_message = "Simulated ownership revocation"

        run.save(
            update_fields=[
                "ownership_revoked_at",
                "status",
                "finished_at",
                "error_message",
            ]
        )

        attempt.status = (
            CollectionExecutionAttempt.Status.ABANDONED
        )

        attempt.ownership_revoked_at = now
        attempt.finished_at = now
        attempt.error_message = run.error_message

        attempt.save(
            update_fields=[
                "status",
                "ownership_revoked_at",
                "finished_at",
                "error_message",
                "updated_at",
            ]
        )

        return True

    def records(self):

        run = CollectionRun.objects.get(
            pk=self.run_id
        )

        attempt = CollectionExecutionAttempt.objects.get(
            pk=self.attempt_id
        )

        return run, attempt

    def assert_terminal_consistency(self):

        run, attempt = self.records()

        self.assertEqual(
            run.status,
            attempt.status,
        )

        self.assertIsNotNone(run.finished_at)

        self.assertEqual(
            run.finished_at,
            attempt.finished_at,
        )

        self.assertEqual(
            run.error_message,
            attempt.error_message,
        )

        self.assertEqual(
            run.heartbeat_at,
            attempt.heartbeat_at,
        )

        self.assertEqual(
            run.execution_token,
            attempt.execution_token,
        )

        self.assertEqual(
            run.execution_attempts.count(),
            1,
        )

    def test_concurrent_heartbeats(self):

        results = self.race(
            self.heartbeat,
            self.heartbeat,
            self.heartbeat,
            self.heartbeat,
        )

        self.assertEqual(
            results,
            [True, True, True, True],
        )

        run, attempt = self.records()

        self.assertEqual(
            run.heartbeat_at,
            attempt.heartbeat_at,
        )

        self.assertEqual(run.status, "RUNNING")
        self.assertEqual(attempt.status, "RUNNING")

    def test_concurrent_finalization(self):

        results = self.race(
            self.finalize,
            self.finalize,
            self.finalize,
            self.finalize,
        )

        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 3)

        self.assert_terminal_consistency()

        run, attempt = self.records()

        self.assertEqual(run.status, "COMPLETED")
        self.assertEqual(run.successful_documents, 1)

    def test_conflicting_finalization_results(self):

        results = self.race(
            lambda: self.finalize(2, 0),
            lambda: self.finalize(0, 3),
        )

        self.assertEqual(results.count(True), 1)

        self.assert_terminal_consistency()

        run, attempt = self.records()

        if results[0]:
            self.assertEqual(run.status, "COMPLETED")
            self.assertEqual(run.successful_documents, 2)
            self.assertEqual(run.failed_documents, 0)

        else:
            self.assertEqual(run.status, "FAILED")
            self.assertEqual(run.successful_documents, 0)
            self.assertEqual(run.failed_documents, 3)

    def test_heartbeat_races_with_finalization(self):

        heartbeat_result, finalized = self.race(
            self.heartbeat,
            self.finalize,
        )

        self.assertTrue(finalized)

        self.assert_terminal_consistency()

        run, attempt = self.records()

        self.assertEqual(run.status, "COMPLETED")

        self.assertFalse(self.heartbeat())

        self.assertEqual(
            run.heartbeat_at,
            self.records()[0].heartbeat_at,
        )

    def test_heartbeat_races_with_revocation(self):

        heartbeat_result, revoked = self.race(
            self.heartbeat,
            self.simulate_revocation,
        )

        self.assertTrue(revoked)

        run, attempt = self.records()

        self.assertEqual(run.status, "FAILED")
        self.assertEqual(attempt.status, "ABANDONED")

        self.assertIsNotNone(run.ownership_revoked_at)

        self.assertEqual(
            run.ownership_revoked_at,
            attempt.ownership_revoked_at,
        )

        self.assertEqual(
            run.heartbeat_at,
            attempt.heartbeat_at,
        )

        self.assertFalse(self.heartbeat())
        self.assertFalse(self.finalize())

    def test_finalization_races_with_revocation(self):

        finalized, revoked = self.race(
            self.finalize,
            self.simulate_revocation,
        )

        self.assertEqual(
            [finalized, revoked].count(True),
            1,
        )

        run, attempt = self.records()

        if finalized:
            self.assert_terminal_consistency()
            self.assertEqual(run.status, "COMPLETED")
            self.assertIsNone(run.ownership_revoked_at)

        else:
            self.assertEqual(run.status, "FAILED")
            self.assertEqual(attempt.status, "ABANDONED")

            self.assertEqual(
                run.ownership_revoked_at,
                attempt.ownership_revoked_at,
            )

            self.assertEqual(
                run.finished_at,
                attempt.finished_at,
            )

        self.assertFalse(self.heartbeat())
        self.assertFalse(self.finalize())

    def test_concurrent_initial_claims(self):

        pending = CollectionRun.objects.create()

        def claim():
            _, claimed = claim_collection_run(
                pending.id,
                heartbeat_enabled=True,
            )

            return claimed

        results = self.race(
            claim,
            claim,
            claim,
            claim,
        )

        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 3)

        pending.refresh_from_db()

        self.assertEqual(pending.status, "RUNNING")
        self.assertEqual(pending.execution_attempts.count(), 1)

        attempt = pending.execution_attempts.get()

        self.assertEqual(
            pending.execution_token,
            attempt.execution_token,
        )

        self.assertEqual(
            pending.heartbeat_at,
            attempt.heartbeat_at,
        )

        self.assertEqual(attempt.retry_count, 0)
