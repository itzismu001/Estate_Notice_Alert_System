from datetime import timedelta
from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    SourceDocument,
    ProcessingJob,
)

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)

from documents.services.dispatch_submission import (
    calculate_retry_delay,
    submit_processing_dispatch,
)


PUBLISH_PATH = (
    "documents.services.dispatch_submission."
    "publish_processing_task"
)


class DispatchSubmissionTests(TransactionTestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Submission Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Submission Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

    def test_successful_submission(self):

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertTrue(result)
        self.assertEqual(self.dispatch.status, "SUBMITTED")
        self.assertEqual(self.dispatch.attempt_count, 1)
        self.assertIsNotNone(self.dispatch.submitted_at)
        self.assertIsNone(self.dispatch.next_retry_at)
        self.assertEqual(self.dispatch.error_message, "")

        publish.assert_called_once()

    def test_redis_failure_preserves_dispatch(self):

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError("Redis unavailable"),
        ):

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertFalse(result)
        self.assertEqual(self.dispatch.status, "RETRY_WAIT")
        self.assertEqual(self.dispatch.attempt_count, 1)
        self.assertIsNotNone(self.dispatch.next_retry_at)
        self.assertIn("ConnectionError", self.dispatch.error_message)
        self.assertNotIn("Redis unavailable", self.dispatch.error_message)

    def test_queue_failure_preserves_document(self):

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError("Redis unavailable"),
        ):

            submit_processing_dispatch(self.dispatch.id)

        self.document.refresh_from_db()

        self.assertEqual(self.document.status, "DOWNLOADED")

        self.assertEqual(
            ProcessingJob.objects.filter(
                document=self.document
            ).count(),
            0,
        )

    def test_retry_before_due_time_is_blocked(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.RETRY_WAIT
        )

        self.dispatch.next_retry_at = (
            timezone.now() + timedelta(minutes=5)
        )

        self.dispatch.save()

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.assertFalse(result)
        publish.assert_not_called()

    def test_due_retry_is_submitted(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.RETRY_WAIT
        )

        self.dispatch.attempt_count = 1

        self.dispatch.next_retry_at = (
            timezone.now() - timedelta(seconds=1)
        )

        self.dispatch.save()

        original_task_id = self.dispatch.celery_task_id

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertTrue(result)
        self.assertEqual(self.dispatch.status, "SUBMITTED")
        self.assertEqual(self.dispatch.attempt_count, 2)

        self.assertEqual(
            self.dispatch.celery_task_id,
            original_task_id,
        )

        publish.assert_called_once()

    def test_maximum_submission_attempts(self):

        self.dispatch.attempt_count = 4
        self.dispatch.save()

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError("Redis unavailable"),
        ):

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertFalse(result)
        self.assertEqual(self.dispatch.attempt_count, 5)
        self.assertEqual(self.dispatch.status, "EXHAUSTED")
        self.assertIsNone(self.dispatch.next_retry_at)

    def test_exhausted_dispatch_cannot_be_submitted(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.EXHAUSTED
        )

        self.dispatch.attempt_count = 5
        self.dispatch.save()

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.assertFalse(result)
        publish.assert_not_called()

    def test_exhausted_dispatch_cannot_be_recreated(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.EXHAUSTED
        )

        self.dispatch.attempt_count = 5
        self.dispatch.save()

        dispatch, created = create_processing_dispatch(
            self.document.id
        )

        self.assertIsNone(dispatch)
        self.assertFalse(created)

        self.assertEqual(
            ProcessingDispatch.objects.filter(
                document=self.document
            ).count(),
            1,
        )

    def test_duplicate_submission_is_blocked(self):

        with patch(PUBLISH_PATH) as publish:

            first = submit_processing_dispatch(
                self.dispatch.id
            )

            second = submit_processing_dispatch(
                self.dispatch.id
            )

        self.assertTrue(first)
        self.assertFalse(second)
        publish.assert_called_once()

    def test_completed_document_cancels_dispatch(self):

        self.document.status = (
            SourceDocument.Status.COMPLETED
        )

        self.document.save()

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertFalse(result)
        self.assertEqual(self.dispatch.status, "CANCELLED")
        publish.assert_not_called()

    def test_submitting_dispatch_is_not_submitted_again(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.SUBMITTING
        )

        self.dispatch.attempt_count = 1
        self.dispatch.last_attempt_at = timezone.now()
        self.dispatch.save()

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.assertFalse(result)
        publish.assert_not_called()

    def test_submission_does_not_create_processing_job(self):

        with patch(PUBLISH_PATH):

            submit_processing_dispatch(self.dispatch.id)

        self.assertEqual(
            self.document.processing_jobs.count(),
            0,
        )

    def test_exponential_backoff(self):

        expected = {
            1: 30,
            2: 60,
            3: 120,
            4: 240,
            5: 480,
            6: 900,
            7: 900,
        }

        for attempt, delay in expected.items():

            with self.subTest(attempt=attempt):

                self.assertEqual(
                    calculate_retry_delay(attempt),
                    delay,
                )

    def test_retry_delay_is_persisted(self):

        before = timezone.now()

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError("Redis unavailable"),
        ):

            submit_processing_dispatch(self.dispatch.id)

        after = timezone.now()

        self.dispatch.refresh_from_db()

        self.assertGreaterEqual(
            self.dispatch.next_retry_at,
            before + timedelta(seconds=30),
        )

        self.assertLessEqual(
            self.dispatch.next_retry_at,
            after + timedelta(seconds=30),
        )

    def test_processing_retry_limit_cancels_dispatch(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.FAILED,
            retry_count=3,
            max_retries=3,
        )

        with patch(PUBLISH_PATH) as publish:

            result = submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertFalse(result)
        self.assertEqual(self.dispatch.status, "CANCELLED")
        publish.assert_not_called()
