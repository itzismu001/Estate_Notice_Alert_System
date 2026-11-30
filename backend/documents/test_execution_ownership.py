from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from sources.models import Source
from documents.models import ProcessingJob, SourceDocument

from documents.services.execution_ownership import (
    ExecutionOwnershipLost,
    lock_execution_owner,
)

from documents.services.processing_runner import (
    execute_document_processing,
)

from documents.services.processing_recovery import (
    recover_interrupted_processing,
)


class ExecutionOwnershipTests(TestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Execution Ownership Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            region="Karnataka",
            language="English",
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Execution Ownership Test PDF",
            status=SourceDocument.Status.PROCESSING,
            file_path="test/sample.pdf",
        )

        self.token = uuid4()

        self.job = ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=self.token,
            heartbeat_at=timezone.now(),
            started_at=timezone.now(),
            worker_hostname="test-worker",
        )

    def validate_owner(self, token=None):
        with transaction.atomic():
            return lock_execution_owner(
                document_id=self.document.id,
                job_id=self.job.id,
                execution_token=(
                    self.token if token is None else token
                ),
            )

    def test_valid_execution_owner(self):
        document, job = self.validate_owner()

        self.assertEqual(document.id, self.document.id)
        self.assertEqual(job.id, self.job.id)
        self.assertEqual(job.execution_token, self.token)

    def test_wrong_execution_token_rejected(self):
        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner(uuid4())

    def test_missing_execution_token_rejected(self):
        with transaction.atomic():
            with self.assertRaises(ExecutionOwnershipLost):
                lock_execution_owner(
                    self.document.id,
                    self.job.id,
                    None,
                )

    def test_revoked_execution_rejected(self):
        self.job.ownership_revoked_at = timezone.now()
        self.job.save()

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

    def test_failed_job_rejected(self):
        self.job.status = ProcessingJob.Status.FAILED
        self.job.save()

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

    def test_completed_job_rejected(self):
        self.job.status = ProcessingJob.Status.COMPLETED
        self.job.save()

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

    def test_non_processing_document_rejected(self):
        self.document.status = SourceDocument.Status.DOWNLOADED
        self.document.save()

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

    def test_competing_running_job_rejected(self):
        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=timezone.now(),
        )

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

    def test_recovered_worker_loses_ownership(self):
        recover_interrupted_processing(
            self.document.id,
            dry_run=False,
            confirm_worker_stopped=True,
        )

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

    def test_old_worker_cannot_claim_new_attempt(self):
        recover_interrupted_processing(
            self.document.id,
            dry_run=False,
            confirm_worker_stopped=True,
        )

        self.document.status = SourceDocument.Status.PROCESSING
        self.document.save()

        new_job = ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=timezone.now(),
            retry_count=1,
        )

        with self.assertRaises(ExecutionOwnershipLost):
            self.validate_owner()

        with transaction.atomic():
            document, job = lock_execution_owner(
                self.document.id,
                new_job.id,
                new_job.execution_token,
            )

        self.assertEqual(job.id, new_job.id)


class StaleWorkerIntegrationTests(TestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Stale Worker Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Stale Worker Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
            file_path="test/sample.pdf",
        )

    def recover_and_start_new_attempt(self):
        recover_interrupted_processing(
            self.document.id,
            dry_run=False,
            confirm_worker_stopped=True,
        )

        self.document.refresh_from_db()

        self.document.status = SourceDocument.Status.PROCESSING
        self.document.save()

        self.new_job = ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=timezone.now(),
            started_at=timezone.now(),
            retry_count=1,
            worker_hostname="replacement-worker",
        )

    def assert_replacement_unchanged(self):
        self.document.refresh_from_db()
        self.new_job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.PROCESSING,
        )

        self.assertEqual(
            self.new_job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertIsNone(
            self.new_job.ownership_revoked_at
        )

        old_job = self.document.processing_jobs.exclude(
            pk=self.new_job.id
        ).get()

        self.assertEqual(
            old_job.status,
            ProcessingJob.Status.FAILED,
        )

        self.assertIsNotNone(
            old_job.ownership_revoked_at
        )

        self.assertIn(
            "Recovered manually",
            old_job.error_message,
        )

    @patch(
        "documents.services.processing_runner.save_document_pages"
    )
    @patch(
        "documents.services.processing_runner.process_pdf"
    )
    @patch(
        "documents.services.processing_runner.resolve_document_path"
    )
    def test_stale_success_cannot_save_results(
        self,
        mock_path,
        mock_process,
        mock_save,
    ):
        mock_path.return_value = Path("test/sample.pdf")

        def delayed_result(*args, **kwargs):
            self.recover_and_start_new_attempt()

            return {
                "total_pages": 1,
                "completed_pages": 1,
                "pages": [{}],
                "pipeline_version": "test",
                "total_notices": 0,
            }

        mock_process.side_effect = delayed_result

        result = execute_document_processing(
            self.document.id,
            task_id="old-worker-task",
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "execution_ownership_lost",
        )

        mock_save.assert_not_called()

        self.assert_replacement_unchanged()

    @patch(
        "documents.services.processing_runner.save_document_pages"
    )
    @patch(
        "documents.services.processing_runner.process_pdf"
    )
    @patch(
        "documents.services.processing_runner.resolve_document_path"
    )
    def test_stale_exception_cannot_mark_new_attempt_failed(
        self,
        mock_path,
        mock_process,
        mock_save,
    ):
        mock_path.return_value = Path("test/sample.pdf")

        def delayed_failure(*args, **kwargs):
            self.recover_and_start_new_attempt()
            raise RuntimeError("Old worker resumed and failed")

        mock_process.side_effect = delayed_failure

        result = execute_document_processing(
            self.document.id,
            task_id="old-worker-task",
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "execution_ownership_lost",
        )

        mock_save.assert_not_called()

        self.assert_replacement_unchanged()
