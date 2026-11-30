import json

from datetime import timedelta
from io import StringIO
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from sources.models import Source
from documents.models import ProcessingJob, SourceDocument

from documents.services.abandoned_job_detection import (
    get_abandoned_jobs,
    inspect_abandoned_jobs,
)


class AbandonedJobDetectionTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Abandoned Job Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Abandoned Job Test PDF",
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
            started_at=(
                timezone.now() - timedelta(minutes=20)
            ),
            worker_hostname="abandoned-test-worker",
        )

    def test_stale_job_detected(self):
        self.assertEqual(
            get_abandoned_jobs(),
            [self.job],
        )

    def test_fresh_heartbeat_excluded(self):
        self.job.heartbeat_at = timezone.now()
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_legacy_job_without_heartbeat_excluded(self):
        self.job.heartbeat_at = None
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_job_without_execution_token_excluded(self):
        self.job.execution_token = None
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_revoked_job_excluded(self):
        self.job.ownership_revoked_at = timezone.now()
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_completed_job_excluded(self):
        self.job.status = ProcessingJob.Status.COMPLETED
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_failed_job_excluded(self):
        self.job.status = ProcessingJob.Status.FAILED
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_pending_job_excluded(self):
        self.job.status = ProcessingJob.Status.PENDING
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_non_processing_document_excluded(self):
        self.document.status = (
            SourceDocument.Status.DOWNLOADED
        )
        self.document.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_other_job_type_excluded(self):
        self.job.job_type = ProcessingJob.JobType.OCR
        self.job.save()

        self.assertEqual(get_abandoned_jobs(), [])

    def test_document_filter(self):
        self.assertEqual(
            get_abandoned_jobs(
                document_id=self.document.id
            ),
            [self.job],
        )

        self.assertEqual(
            get_abandoned_jobs(document_id=999999),
            [],
        )

    def test_invalid_stale_threshold_rejected(self):
        with self.assertRaises(ValueError):
            get_abandoned_jobs(stale_seconds=299)

    def test_invalid_limit_rejected(self):
        for limit in [0, -1, 1001]:
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    get_abandoned_jobs(limit=limit)

    def test_custom_stale_threshold(self):
        self.assertEqual(
            get_abandoned_jobs(stale_seconds=3600),
            [],
        )

    def test_oldest_job_selected_first(self):

        older_document = SourceDocument.objects.create(
            source=self.source,
            title="Older abandoned PDF",
            status=SourceDocument.Status.PROCESSING,
        )

        older_job = ProcessingJob.objects.create(
            document=older_document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=(
                timezone.now() - timedelta(minutes=30)
            ),
        )

        self.assertEqual(
            get_abandoned_jobs(limit=1),
            [older_job],
        )

    def test_inspection_does_not_modify_records(self):

        original_job = ProcessingJob.objects.values().get(
            pk=self.job.id
        )

        original_document = (
            SourceDocument.objects.values().get(
                pk=self.document.id
            )
        )

        report = inspect_abandoned_jobs()

        self.assertTrue(report["read_only"])
        self.assertEqual(report["selected"], 1)

        result = report["results"][0]

        self.assertFalse(
            result["worker_death_confirmed"]
        )

        self.assertEqual(
            result["reason"],
            "heartbeat_expired",
        )

        self.assertGreaterEqual(
            result["heartbeat_age_seconds"],
            300,
        )

        self.assertEqual(
            ProcessingJob.objects.values().get(
                pk=self.job.id
            ),
            original_job,
        )

        self.assertEqual(
            SourceDocument.objects.values().get(
                pk=self.document.id
            ),
            original_document,
        )

    def test_management_command(self):

        output = StringIO()

        call_command(
            "inspect_abandoned_jobs",
            document_id=self.document.id,
            stdout=output,
        )

        result = json.loads(output.getvalue())

        self.assertTrue(result["read_only"])
        self.assertEqual(result["selected"], 1)

        self.assertEqual(
            result["results"][0]["job_id"],
            self.job.id,
        )

    def test_command_rejects_invalid_document_id(self):
        with self.assertRaises(CommandError):
            call_command(
                "inspect_abandoned_jobs",
                document_id=0,
            )

    def test_command_rejects_invalid_threshold(self):
        with self.assertRaises(CommandError):
            call_command(
                "inspect_abandoned_jobs",
                stale_seconds=60,
            )
