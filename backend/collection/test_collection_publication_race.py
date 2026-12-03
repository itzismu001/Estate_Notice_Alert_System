from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connection, connections
from django.test import TransactionTestCase

from collection.models import CollectionRun

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_publication import (
    record_collection_publication_failure,
)

from sources.models import Source


class CollectionPublicationRaceTests(TransactionTestCase):

    def setUp(self):

        self.assertEqual(
            connection.vendor,
            "postgresql",
        )

        self.source = Source.objects.create(
            name="Publication Race Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = create_manual_collection_request([
            {
                "source_id": self.source.id,
                "pdf_url": (
                    "https://example.com/newspaper.pdf"
                ),
                "title": "Publication Race Newspaper",
                "publication_date": "2026-12-01",
            }
        ])

    def execute_concurrently(self, operations):

        barrier = Barrier(len(operations))

        def execute(operation):

            connections.close_all()

            try:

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
                future.result(timeout=60)
                for future in futures
            ]

    def test_publication_failure_and_claim_race(self):

        run_id = self.run.id

        def claim():

            run, claimed = claim_collection_run(
                run_id
            )

            return claimed

        def publication_failure():

            run, recorded = (
                record_collection_publication_failure(
                    run_id,
                    "Simulated Redis failure",
                )
            )

            return recorded

        results = self.execute_concurrently([
            claim,
            publication_failure,
        ])

        self.assertTrue(results[0])

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "RUNNING",
        )

        self.assertEqual(
            self.run.error_message,
            "",
        )

        self.assertIsNotNone(
            self.run.execution_started_at
        )

    def test_publication_failure_and_completion_race(
        self,
    ):

        run_id = self.run.id

        owned_run, claimed = claim_collection_run(run_id)
        assert claimed

        def complete():

            return finalize_collection_run(
                run_id,
                execution_token=owned_run.execution_token,
                successful=1,
                failed=0,
            ).status

        def publication_failure():

            run, recorded = (
                record_collection_publication_failure(
                    run_id,
                    "Late Redis failure",
                )
            )

            return recorded

        results = self.execute_concurrently([
            complete,
            publication_failure,
        ])

        self.assertEqual(
            results[0],
            "COMPLETED",
        )

        self.assertFalse(results[1])

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "COMPLETED",
        )

        self.assertEqual(
            self.run.successful_documents,
            1,
        )

        self.assertEqual(
            self.run.error_message,
            "",
        )

    def test_multiple_publication_failures_preserve_payload(
        self,
    ):

        run_id = self.run.id

        original_payload = self.run.request_payload

        def publication_failure():

            run, recorded = (
                record_collection_publication_failure(
                    run_id,
                    "Redis unavailable",
                )
            )

            return recorded

        results = self.execute_concurrently([
            publication_failure,
            publication_failure,
            publication_failure,
            publication_failure,
        ])

        self.assertEqual(
            results,
            [True, True, True, True],
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "PENDING",
        )

        self.assertEqual(
            self.run.request_payload,
            original_payload,
        )

        self.assertIsNone(
            self.run.finished_at
        )

    def test_multiple_workers_and_publication_failure(
        self,
    ):

        run_id = self.run.id

        def claim():

            run, claimed = claim_collection_run(
                run_id
            )

            return claimed

        def publication_failure():

            run, recorded = (
                record_collection_publication_failure(
                    run_id,
                    "Publication outcome unknown",
                )
            )

            return recorded

        results = self.execute_concurrently([
            claim,
            claim,
            claim,
            publication_failure,
        ])

        claim_results = results[:3]

        self.assertEqual(
            claim_results.count(True),
            1,
        )

        self.assertEqual(
            claim_results.count(False),
            2,
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            "RUNNING",
        )

        self.assertEqual(
            self.run.error_message,
            "",
        )

        self.assertIsNotNone(
            self.run.request_payload
        )
