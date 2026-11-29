from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from django.db import (
    close_old_connections,
    connection,
    connections,
)

from django.test import TransactionTestCase
from django.utils import timezone

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    ProcessingJob,
    SourceDocument,
)

from documents.services.abandoned_job_recovery import (
    recover_abandoned_job,
)


class AbandonedJobConcurrencyTests(TransactionTestCase):

    def setUp(self):

        if connection.vendor != "postgresql":
            self.skipTest(
                "PostgreSQL is required for concurrency testing."
            )

        source = Source.objects.create(
            name="Concurrent Recovery Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=source,
            title="Concurrent Recovery Test PDF",
            status=SourceDocument.Status.PROCESSING,
        )

        self.job = ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=(
                timezone.now() - timedelta(minutes=10)
            ),
            retry_count=0,
            max_retries=3,
        )

    def run_concurrent_recovery(self):

        barrier = Barrier(4)

        document_id = self.document.id
        job_id = self.job.id
        token = self.job.execution_token

        def recover():

            close_old_connections()

            try:
                barrier.wait(timeout=15)

                return recover_abandoned_job(
                    document_id=document_id,
                    job_id=job_id,
                    execution_token=token,
                    dry_run=False,
                )

            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as executor:

            futures = [
                executor.submit(recover)
                for _ in range(4)
            ]

            return [
                future.result(timeout=30)
                for future in futures
            ]

    def test_concurrent_recovery_creates_one_dispatch(self):

        results = self.run_concurrent_recovery()

        self.assertEqual(
            sum(result["recovered"] for result in results),
            1,
        )

        self.assertEqual(
            sum(result["dispatch_created"] for result in results),
            1,
        )

        self.assertEqual(
            ProcessingDispatch.objects.filter(
                document=self.document
            ).count(),
            1,
        )

        self.document.refresh_from_db()
        self.job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.FAILED,
        )

        self.assertIsNotNone(
            self.job.ownership_revoked_at
        )

    def test_concurrent_exhausted_recovery(self):

        self.job.retry_count = 3
        self.job.save()

        results = self.run_concurrent_recovery()

        self.assertEqual(
            sum(result["recovered"] for result in results),
            1,
        )

        self.assertFalse(
            ProcessingDispatch.objects.filter(
                document=self.document
            ).exists()
        )

        self.document.refresh_from_db()
        self.job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.FAILED,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.FAILED,
        )
