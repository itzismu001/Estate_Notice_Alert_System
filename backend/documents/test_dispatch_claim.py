from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    ProcessingJob,
    SourceDocument,
)

from documents.tasks import process_source_document_task

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)

from documents.services.processing_runner import (
    execute_document_processing,
)


RUNNER_PATH = "documents.services.processing_runner"


class DispatchClaimTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Worker Identity Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Worker Identity Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

        self.dispatch.status = (
            ProcessingDispatch.Status.SUBMITTED
        )

        self.dispatch.attempt_count = 1
        self.dispatch.last_attempt_at = timezone.now()
        self.dispatch.submitted_at = timezone.now()
        self.dispatch.save()

    def run_dispatch(self):

        return execute_document_processing(
            document_id=self.document.id,
            task_id=self.dispatch.celery_task_id,
            dispatch_id=self.dispatch.id,
        )

    def assert_no_processing_jobs(self):

        self.assertEqual(
            self.document.processing_jobs.count(),
            0,
        )

    def test_valid_dispatch_is_consumed(self):

        with patch(
            f"{RUNNER_PATH}.resolve_document_path",
            side_effect=FileNotFoundError("Test PDF missing"),
        ):

            with self.assertRaises(FileNotFoundError):
                self.run_dispatch()

        self.dispatch.refresh_from_db()
        self.document.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertIsNotNone(self.dispatch.consumed_at)

        job = self.document.processing_jobs.get()

        self.assertEqual(
            job.celery_task_id,
            self.dispatch.celery_task_id,
        )

        self.assertEqual(
            job.status,
            ProcessingJob.Status.FAILED,
        )

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.FAILED,
        )

    def test_wrong_task_identity_is_rejected(self):

        result = execute_document_processing(
            document_id=self.document.id,
            task_id="incorrect-task-id",
            dispatch_id=self.dispatch.id,
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "task_identity_mismatch",
        )

        self.assert_no_processing_jobs()

    def test_wrong_document_identity_is_rejected(self):

        other_document = SourceDocument.objects.create(
            source=self.source,
            title="Different PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        result = execute_document_processing(
            document_id=other_document.id,
            task_id=self.dispatch.celery_task_id,
            dispatch_id=self.dispatch.id,
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_not_found",
        )

        self.assertEqual(
            other_document.processing_jobs.count(),
            0,
        )

        self.assert_no_processing_jobs()

    def test_missing_dispatch_identity_is_rejected(self):

        with patch(
            "documents.tasks.execute_document_processing"
        ) as runner:

            result = process_source_document_task.run(
                self.document.id
            )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "missing_dispatch_identity",
        )

        runner.assert_not_called()

    def test_missing_task_identity_is_rejected(self):

        result = execute_document_processing(
            document_id=self.document.id,
            task_id="",
            dispatch_id=self.dispatch.id,
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "missing_dispatch_identity",
        )

        self.assert_no_processing_jobs()

    def test_duplicate_delivery_after_failure_is_blocked(self):

        with patch(
            f"{RUNNER_PATH}.resolve_document_path",
            side_effect=FileNotFoundError("Test failure"),
        ) as resolve:

            with self.assertRaises(FileNotFoundError):
                self.run_dispatch()

            result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_already_consumed",
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            1,
        )

        resolve.assert_called_once()

    def test_consumed_dispatch_is_rejected(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.CONSUMED
        )

        self.dispatch.consumed_at = timezone.now()
        self.dispatch.save()

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_already_consumed",
        )

        self.assert_no_processing_jobs()

    def test_cancelled_dispatch_is_rejected(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.CANCELLED
        )

        self.dispatch.save()

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_not_claimable",
        )

        self.assert_no_processing_jobs()

    def test_exhausted_dispatch_is_rejected(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.EXHAUSTED
        )

        self.dispatch.attempt_count = 5
        self.dispatch.save()

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_not_claimable",
        )

        self.assert_no_processing_jobs()

    def test_pending_dispatch_is_rejected(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.PENDING
        )

        self.dispatch.attempt_count = 0
        self.dispatch.save()

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_not_claimable",
        )

        self.assert_no_processing_jobs()

    def test_unattempted_dispatch_is_rejected(self):

        self.dispatch.attempt_count = 0
        self.dispatch.save()

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "dispatch_not_attempted",
        )

        self.assert_no_processing_jobs()

    def test_submitting_dispatch_can_be_claimed(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.SUBMITTING
        )

        self.dispatch.save()

        with patch(
            f"{RUNNER_PATH}.resolve_document_path",
            side_effect=FileNotFoundError("Test failure"),
        ):

            with self.assertRaises(FileNotFoundError):
                self.run_dispatch()

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            1,
        )

    def test_retry_wait_dispatch_can_be_claimed(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.RETRY_WAIT
        )

        self.dispatch.error_message = (
            "Ambiguous Redis submission failure"
        )

        self.dispatch.save()

        with patch(
            f"{RUNNER_PATH}.resolve_document_path",
            side_effect=FileNotFoundError("Test failure"),
        ):

            with self.assertRaises(FileNotFoundError):
                self.run_dispatch()

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertEqual(
            self.dispatch.error_message,
            "",
        )

        self.assertIsNone(self.dispatch.next_retry_at)

    def test_direct_runner_cannot_bypass_active_dispatch(self):

        result = execute_document_processing(
            document_id=self.document.id
        )

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "active_dispatch_requires_identity",
        )

        self.assert_no_processing_jobs()

    def test_job_creation_failure_rolls_back_consumption(self):

        with patch(
            f"{RUNNER_PATH}.ProcessingJob.objects.create",
            side_effect=IntegrityError("Test database failure"),
        ):

            with self.assertRaises(IntegrityError):
                self.run_dispatch()

        self.dispatch.refresh_from_db()
        self.document.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )

        self.assertIsNone(self.dispatch.consumed_at)

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assert_no_processing_jobs()

    def test_completed_document_cannot_be_processed(self):

        self.document.status = (
            SourceDocument.Status.COMPLETED
        )

        self.document.save()

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "document_not_downloaded",
        )

        self.assert_no_processing_jobs()

    def test_worker_respects_processing_retry_limit(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.FAILED,
            retry_count=3,
            max_retries=3,
        )

        result = self.run_dispatch()

        self.assertTrue(result["skipped"])

        self.assertEqual(
            result["reason"],
            "maximum_retries_reached",
        )

        self.dispatch.refresh_from_db()

        self.assertIsNone(self.dispatch.consumed_at)

        self.assertEqual(
            self.document.processing_jobs.count(),
            1,
        )

    def test_celery_task_forwards_dispatch_identity(self):

        with patch(
            "documents.tasks.execute_document_processing",
            return_value={"skipped": False},
        ) as runner:

            result = process_source_document_task.apply(
                args=[self.document.id],
                kwargs={"dispatch_id": self.dispatch.id},
                task_id=self.dispatch.celery_task_id,
            ).get()

        self.assertFalse(result["skipped"])

        runner.assert_called_once_with(
            document_id=self.document.id,
            task_id=self.dispatch.celery_task_id,
            dispatch_id=self.dispatch.id,
            worker_hostname=runner.call_args.kwargs[
                "worker_hostname"
            ],
            enable_heartbeat=True,
        )

        self.assertIsInstance(
            runner.call_args.kwargs["worker_hostname"],
            str,
        )
