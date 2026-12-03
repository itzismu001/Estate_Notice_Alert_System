from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import (
    connection,
    connections,
    close_old_connections,
)

from django.test import TransactionTestCase

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)


@skipUnless(
    connection.vendor == "postgresql",
    "Requires PostgreSQL row-level locking.",
)
class ConcurrentCollectionOwnershipTests(
    TransactionTestCase
):

    def test_only_one_worker_obtains_ownership(self):

        run = CollectionRun.objects.create()

        barrier = Barrier(4)

        def attempt(index):

            close_old_connections()

            try:

                barrier.wait(timeout=15)

                result, claimed = claim_collection_run(
                    run.id,
                    worker_hostname=f"worker-{index}",
                    celery_task_id=f"task-{index}",
                )

                return {
                    "index": index,
                    "claimed": claimed,
                    "token": result.execution_token,
                    "hostname": result.worker_hostname,
                    "task_id": result.celery_task_id,
                    "heartbeat": result.heartbeat_at,
                }

            finally:

                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=4
        ) as executor:

            futures = [
                executor.submit(attempt, index)
                for index in range(4)
            ]

            results = [
                future.result(timeout=30)
                for future in futures
            ]

        winners = [
            result
            for result in results
            if result["claimed"]
        ]

        self.assertEqual(len(winners), 1)

        winner = winners[0]

        run.refresh_from_db()

        self.assertEqual(
            run.status,
            CollectionRun.Status.RUNNING,
        )

        self.assertIsNotNone(
            run.execution_token
        )

        self.assertEqual(
            run.execution_token,
            winner["token"],
        )

        self.assertEqual(
            run.worker_hostname,
            f'worker-{winner["index"]}',
        )

        self.assertEqual(
            run.celery_task_id,
            f'task-{winner["index"]}',
        )

        for result in results:

            self.assertEqual(
                result["token"],
                run.execution_token,
            )

            self.assertEqual(
                result["hostname"],
                run.worker_hostname,
            )

            self.assertEqual(
                result["task_id"],
                run.celery_task_id,
            )

            self.assertEqual(
                result["heartbeat"],
                run.heartbeat_at,
            )
