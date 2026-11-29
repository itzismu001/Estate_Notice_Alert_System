from datetime import timedelta
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from sources.models import Source
from documents.models import ProcessingJob, SourceDocument

from documents.services.processing_heartbeat import (
    refresh_processing_heartbeat,
)

from documents.services.processing_recovery import (
    recover_interrupted_processing,
)


class ProcessingHeartbeatTests(TestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Heartbeat Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Heartbeat Test PDF",
            status=SourceDocument.Status.PROCESSING,
        )

        self.token = uuid4()

        self.job = ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=self.token,
            heartbeat_at=(
                timezone.now() - timedelta(minutes=2)
            ),
            started_at=timezone.now(),
        )

    def refresh_heartbeat(self, token=None):
        return refresh_processing_heartbeat(
            document_id=self.document.id,
            job_id=self.job.id,
            execution_token=(
                self.token if token is None else token
            ),
        )

    def test_valid_heartbeat_updated(self):
        previous = self.job.heartbeat_at

        self.assertTrue(self.refresh_heartbeat())
        self.job.refresh_from_db()

        self.assertGreater(
            self.job.heartbeat_at,
            previous,
        )

    def test_wrong_token_rejected(self):
        previous = self.job.heartbeat_at

        self.assertFalse(
            self.refresh_heartbeat(uuid4())
        )

        self.job.refresh_from_db()

        self.assertEqual(
            self.job.heartbeat_at,
            previous,
        )

    def test_missing_token_rejected(self):
        self.assertFalse(
            refresh_processing_heartbeat(
                self.document.id,
                self.job.id,
                None,
            )
        )

    def test_revoked_ownership_rejected(self):
        self.job.ownership_revoked_at = timezone.now()
        self.job.save()

        self.assertFalse(self.refresh_heartbeat())

    def test_failed_job_rejected(self):
        self.job.status = ProcessingJob.Status.FAILED
        self.job.save()

        self.assertFalse(self.refresh_heartbeat())

    def test_completed_job_rejected(self):
        self.job.status = ProcessingJob.Status.COMPLETED
        self.job.save()

        self.assertFalse(self.refresh_heartbeat())

    def test_non_processing_document_rejected(self):
        self.document.status = (
            SourceDocument.Status.DOWNLOADED
        )
        self.document.save()

        self.assertFalse(self.refresh_heartbeat())

    def test_recovered_worker_cannot_refresh_heartbeat(self):
        previous = self.job.heartbeat_at

        recover_interrupted_processing(
            self.document.id,
            dry_run=False,
            confirm_worker_stopped=True,
        )

        self.assertFalse(self.refresh_heartbeat())

        self.job.refresh_from_db()

        self.assertEqual(
            self.job.heartbeat_at,
            previous,
        )

    def test_heartbeat_preserves_execution_identity(self):
        original_token = self.job.execution_token
        original_started_at = self.job.started_at
        original_retry_count = self.job.retry_count

        self.assertTrue(self.refresh_heartbeat())
        self.job.refresh_from_db()

        self.assertEqual(
            self.job.execution_token,
            original_token,
        )

        self.assertEqual(
            self.job.started_at,
            original_started_at,
        )

        self.assertEqual(
            self.job.retry_count,
            original_retry_count,
        )

    def test_missing_job_rejected(self):
        self.assertFalse(
            refresh_processing_heartbeat(
                self.document.id,
                999999,
                self.token,
            )
        )
