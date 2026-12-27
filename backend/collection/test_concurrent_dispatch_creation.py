from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.db import (
    connection,
    connections,
    close_old_connections,
    transaction,
)

from django.test import TransactionTestCase

from collection.models import (
    CollectionRun,
    CollectionDispatch,
)

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_dispatch_requests import (
    create_collection_dispatch,
)

from sources.models import Source


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL concurrency tests required.",
)
class ConcurrentDispatchCreationTests(
    TransactionTestCase
):

    def setUp(self):
        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = self.create_collection()

    def create_collection(self):
        return create_manual_collection_request([
            {
                "source_id": self.source.id,
                "pdf_url": "https://example.com/paper.pdf",
                "title": "Concurrency Test Newspaper",
            }
        ])

    def run_concurrently(self, operations):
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

    def create_dispatch(self, run_id=None):
        dispatch, created = create_collection_dispatch(
            run_id or self.run.id
        )

        if dispatch is None:
            return None, None, created

        return (
            dispatch.id,
            dispatch.celery_task_id,
            created,
        )

    def test_four_concurrent_requests_create_one_dispatch(self):
        results = self.run_concurrently([
            self.create_dispatch
            for _ in range(4)
        ])

        self.assertEqual(
            sum(result[2] for result in results),
            1,
        )

        self.assertEqual(
            self.run.dispatches.count(),
            1,
        )

        self.assertEqual(
            len({result[0] for result in results}),
            1,
        )

        self.assertEqual(
            len({result[1] for result in results}),
            1,
        )

    def test_eight_concurrent_requests_create_one_dispatch(self):
        results = self.run_concurrently([
            self.create_dispatch
            for _ in range(8)
        ])

        self.assertEqual(
            sum(result[2] for result in results),
            1,
        )

        self.assertEqual(
            self.run.dispatches.count(),
            1,
        )

        self.assertEqual(
            len({result[0] for result in results}),
            1,
        )

        self.assertEqual(
            len({result[1] for result in results}),
            1,
        )

    def test_concurrent_existing_dispatch_reused(self):
        existing, created = create_collection_dispatch(
            self.run.id
        )

        self.assertTrue(created)

        results = self.run_concurrently([
            self.create_dispatch
            for _ in range(4)
        ])

        for dispatch_id, task_id, created in results:
            self.assertEqual(dispatch_id, existing.id)
            self.assertEqual(
                task_id,
                existing.celery_task_id,
            )
            self.assertFalse(created)

        self.assertEqual(
            self.run.dispatches.count(),
            1,
        )

    def test_concurrent_different_runs_are_independent(self):
        runs = [
            self.run,
            self.create_collection(),
            self.create_collection(),
            self.create_collection(),
        ]

        results = self.run_concurrently([
            lambda run_id=run.id: self.create_dispatch(
                run_id
            )
            for run in runs
        ])

        self.assertTrue(
            all(result[2] for result in results)
        )

        self.assertEqual(
            len({result[0] for result in results}),
            4,
        )

        self.assertEqual(
            len({result[1] for result in results}),
            4,
        )

        for run in runs:
            self.assertEqual(
                run.dispatches.count(),
                1,
            )

    def test_concurrent_exhausted_dispatch_not_replaced(self):
        existing = CollectionDispatch.objects.create(
            collection_run=self.run,
            celery_task_id=str(uuid4()),
            status=CollectionDispatch.Status.EXHAUSTED,
            attempt_count=5,
            max_attempts=5,
        )

        results = self.run_concurrently([
            self.create_dispatch
            for _ in range(4)
        ])

        self.assertEqual(
            results,
            [(None, None, False)] * 4,
        )

        self.assertEqual(
            self.run.dispatches.count(),
            1,
        )

        existing.refresh_from_db()

        self.assertEqual(
            existing.status,
            CollectionDispatch.Status.EXHAUSTED,
        )

        self.assertEqual(existing.attempt_count, 5)

    def test_concurrent_creation_does_not_claim_collection(self):
        self.run_concurrently([
            self.create_dispatch
            for _ in range(4)
        ])

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.PENDING,
        )

        self.assertIsNone(self.run.execution_token)
        self.assertIsNone(self.run.execution_started_at)
        self.assertIsNone(self.run.heartbeat_at)

        self.assertFalse(
            self.run.execution_attempts.exists()
        )

    def test_concurrent_creation_with_transaction_rollback(self):

        def rollback_operation():
            try:
                with transaction.atomic():
                    create_collection_dispatch(
                        self.run.id
                    )

                    raise RuntimeError(
                        "Simulated transaction rollback"
                    )

            except RuntimeError:
                return "rolled_back"

        results = self.run_concurrently([
            rollback_operation,
            self.create_dispatch,
        ])

        self.assertEqual(results[0], "rolled_back")

        self.assertEqual(
            self.run.dispatches.count(),
            1,
        )

        self.assertTrue(results[1][2])

        dispatch = self.run.dispatches.get()

        self.assertEqual(
            dispatch.id,
            results[1][0],
        )

        self.assertEqual(
            dispatch.celery_task_id,
            results[1][1],
        )

    def test_concurrent_retry_wait_preserves_attempt_metadata(self):
        existing = CollectionDispatch.objects.create(
            collection_run=self.run,
            celery_task_id=str(uuid4()),
            status=CollectionDispatch.Status.RETRY_WAIT,
            attempt_count=3,
            max_attempts=5,
            error_message="Simulated broker failure",
        )

        results = self.run_concurrently([
            self.create_dispatch
            for _ in range(4)
        ])

        for dispatch_id, task_id, created in results:
            self.assertEqual(dispatch_id, existing.id)
            self.assertEqual(
                task_id,
                existing.celery_task_id,
            )
            self.assertFalse(created)

        existing.refresh_from_db()

        self.assertEqual(existing.attempt_count, 3)
        self.assertEqual(existing.max_attempts, 5)

        self.assertEqual(
            existing.status,
            CollectionDispatch.Status.RETRY_WAIT,
        )

        self.assertEqual(
            existing.error_message,
            "Simulated broker failure",
        )

        self.assertEqual(
            self.run.dispatches.count(),
            1,
        )
