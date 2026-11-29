from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase

from sources.models import Source
from documents.models import (
    SourceDocument,
    ProcessingDispatch,
    ProcessingJob,
)
from documents.services.dispatch_requests import (
    create_processing_dispatch,
)
from documents.services.dispatch_submission import (
    submit_processing_dispatch_detailed,
)
from documents.services.processing_runner import (
    execute_document_processing,
)


class DispatchConcurrencyTests(TransactionTestCase):

    def setUp(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL required")

        source = Source.objects.create(
            name="Concurrency Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=source,
            title="Concurrency Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

    def run_concurrently(self, operation, workers=4):
        barrier = Barrier(workers)

        def execute():
            try:
                barrier.wait(timeout=15)
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(execute)
                for _ in range(workers)
            ]

            return [
                future.result(timeout=30)
                for future in futures
            ]

    def test_concurrent_dispatch_creation(self):
        document_id = self.document.id

        results = self.run_concurrently(
            lambda: create_processing_dispatch(document_id)
        )

        self.assertEqual(
            ProcessingDispatch.objects.filter(
                document=self.document
            ).count(),
            1,
        )

        self.assertEqual(
            sum(created for _, created in results),
            1,
        )

        self.assertEqual(
            len({dispatch.id for dispatch, _ in results}),
            1,
        )

    def test_concurrent_submission(self):
        dispatch, _ = create_processing_dispatch(
            self.document.id
        )

        with patch(
            "documents.services.dispatch_submission."
            "publish_processing_task"
        ) as publish:

            results = self.run_concurrently(
                lambda: submit_processing_dispatch_detailed(
                    dispatch.id
                )
            )

        publish.assert_called_once()

        self.assertEqual(
            sum(r["publication_succeeded"] for r in results),
            1,
        )

        dispatch.refresh_from_db()

        self.assertEqual(dispatch.attempt_count, 1)
        self.assertEqual(dispatch.status, "SUBMITTED")

    def test_concurrent_worker_claim(self):
        document_id = self.document.id

        dispatch, _ = create_processing_dispatch(
            document_id
        )

        with patch(
            "documents.services.dispatch_submission."
            "publish_processing_task"
        ):
            submit_processing_dispatch_detailed(dispatch.id)

        def process():
            try:
                return execute_document_processing(
                    document_id=document_id,
                    task_id=dispatch.celery_task_id,
                    dispatch_id=dispatch.id,
                )
            except FileNotFoundError:
                return {"processing_failed": True}

        with patch(
            "documents.services.processing_runner."
            "resolve_document_path",
            side_effect=FileNotFoundError("Test PDF missing"),
        ) as resolve:

            results = self.run_concurrently(process)

        resolve.assert_called_once()

        self.assertEqual(
            ProcessingJob.objects.filter(
                document=self.document
            ).count(),
            1,
        )

        self.assertEqual(
            sum(r.get("skipped", False) for r in results),
            3,
        )

        dispatch.refresh_from_db()
        self.assertEqual(dispatch.status, "CONSUMED")
