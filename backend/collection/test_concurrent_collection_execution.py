from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    CollectionLifecycleError,
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_runner import (
    execute_collection_run,
)

from collection.tasks import execute_collection_run_task

from sources.models import Source


class ConcurrentCollectionExecutionTests(
    TransactionTestCase
):

    def setUp(self):

        self.assertEqual(
            connection.vendor,
            "postgresql",
        )

        self.collection_run = (
            CollectionRun.objects.create()
        )

        self.source = Source.objects.create(
            name="Concurrent Collection Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

    def execute_concurrently(self, operation):

        barrier = Barrier(4)

        def worker(index):

            connections.close_all()

            try:

                barrier.wait(timeout=15)

                return operation(index)

            finally:

                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=4
        ) as executor:

            futures = [
                executor.submit(worker, index)
                for index in range(4)
            ]

            return [
                future.result(timeout=60)
                for future in futures
            ]

    def test_only_one_worker_claims_run(self):

        def operation(index):

            run, claimed = claim_collection_run(
                self.collection_run.id
            )

            return claimed

        results = self.execute_concurrently(
            operation
        )

        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 3)

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "RUNNING",
        )

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_concurrent_runner_downloads_once(
        self,
        mock_download,
    ):

        def operation(index):

            run = CollectionRun.objects.get(
                pk=self.collection_run.id
            )

            source = Source.objects.get(
                pk=self.source.id
            )

            result = execute_collection_run(
                run,
                [{
                    "source": source,
                    "pdf_url": (
                        "https://example.com/sample.pdf"
                    ),
                    "title": "Concurrent Newspaper",
                }],
            )

            return result.status

        results = self.execute_concurrently(
            operation
        )

        mock_download.assert_called_once()

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "COMPLETED",
        )

        self.assertEqual(
            self.collection_run.total_documents,
            1,
        )

        self.assertEqual(
            self.collection_run.successful_documents,
            1,
        )

        self.assertEqual(
            self.collection_run.failed_documents,
            0,
        )

        self.assertTrue(
            all(
                status in ["RUNNING", "COMPLETED"]
                for status in results
            )
        )

    @patch(
        "collection.services.collection_runner."
        "download_and_register_pdf"
    )
    def test_concurrent_manual_tasks_execute_once(
        self,
        mock_download,
    ):

        def operation(index):

            return execute_collection_run_task.run(
                self.collection_run.id,
                [{
                    "source_id": self.source.id,
                    "pdf_url": (
                        "https://example.com/sample.pdf"
                    ),
                    "title": "Concurrent Newspaper",
                    "publication_date": "2026-12-01",
                }],
            )

        results = self.execute_concurrently(
            operation
        )

        executed = [
            result for result in results
            if not result.get("skipped", False)
        ]

        skipped = [
            result for result in results
            if result.get("skipped", False)
        ]

        self.assertEqual(len(executed), 1)
        self.assertEqual(len(skipped), 3)

        mock_download.assert_called_once()

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "COMPLETED",
        )

        self.assertEqual(
            self.collection_run.successful_documents,
            1,
        )

    def test_concurrent_finalization_only_once(self):

        owned_run, claimed = claim_collection_run(
            self.collection_run.id
        )
        assert claimed

        def operation(index):

            try:

                result = finalize_collection_run(
                    self.collection_run.id,
                    execution_token=owned_run.execution_token,
                    successful=index + 1,
                    failed=0,
                )

                return (
                    True,
                    result.successful_documents,
                )

            except CollectionExecutionOwnershipLost:

                return False, None

        results = self.execute_concurrently(
            operation
        )

        successful = [
            result for result in results
            if result[0]
        ]

        rejected = [
            result for result in results
            if not result[0]
        ]

        self.assertEqual(len(successful), 1)
        self.assertEqual(len(rejected), 3)

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "COMPLETED",
        )

        self.assertEqual(
            self.collection_run.successful_documents,
            successful[0][1],
        )

        self.assertIsNotNone(
            self.collection_run.finished_at
        )

    def test_completed_run_rejects_all_workers(self):

        owned_run, claimed = claim_collection_run(
            self.collection_run.id
        )
        assert claimed

        original = finalize_collection_run(
            self.collection_run.id,
            execution_token=owned_run.execution_token,
            successful=1,
            failed=0,
        )

        def operation(index):

            run, claimed = claim_collection_run(
                self.collection_run.id
            )

            return claimed

        results = self.execute_concurrently(
            operation
        )

        self.assertEqual(results.count(False), 4)

        self.collection_run.refresh_from_db()

        self.assertEqual(
            self.collection_run.status,
            "COMPLETED",
        )

        self.assertEqual(
            self.collection_run.finished_at,
            original.finished_at,
        )
