from django.db import IntegrityError, transaction
from django.test import TestCase

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    ProcessingJob,
    SourceDocument,
)

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)


class DispatchRequestTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Dispatch Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Dispatch Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

    def test_create_persistent_dispatch(self):

        dispatch, created = create_processing_dispatch(
            self.document.id
        )

        self.assertTrue(created)
        self.assertEqual(dispatch.status, "PENDING")
        self.assertEqual(dispatch.attempt_count, 0)
        self.assertEqual(dispatch.max_attempts, 5)
        self.assertTrue(dispatch.celery_task_id)

    def test_duplicate_request_returns_existing_dispatch(self):

        first, first_created = create_processing_dispatch(
            self.document.id
        )

        second, second_created = create_processing_dispatch(
            self.document.id
        )

        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(first.id, second.id)
        self.assertEqual(
            ProcessingDispatch.objects.count(), 1
        )

    def test_completed_document_is_not_dispatched(self):

        self.document.status = SourceDocument.Status.COMPLETED
        self.document.save()

        dispatch, created = create_processing_dispatch(
            self.document.id
        )

        self.assertIsNone(dispatch)
        self.assertFalse(created)

    def test_processing_document_is_not_dispatched(self):

        self.document.status = SourceDocument.Status.PROCESSING
        self.document.save()

        dispatch, created = create_processing_dispatch(
            self.document.id
        )

        self.assertIsNone(dispatch)
        self.assertFalse(created)

    def test_pending_document_is_not_dispatched(self):

        self.document.status = SourceDocument.Status.PENDING
        self.document.save()

        dispatch, created = create_processing_dispatch(
            self.document.id
        )

        self.assertIsNone(dispatch)
        self.assertFalse(created)

    def test_dispatch_does_not_create_processing_job(self):

        create_processing_dispatch(self.document.id)

        self.assertEqual(
            self.document.processing_jobs.count(), 0
        )

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status, "DOWNLOADED"
        )

    def test_exhausted_processing_retries_block_dispatch(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.FAILED,
            retry_count=3,
            max_retries=3,
        )

        dispatch, created = create_processing_dispatch(
            self.document.id
        )

        self.assertIsNone(dispatch)
        self.assertFalse(created)

    def test_retry_wait_dispatch_is_reused(self):

        first, _ = create_processing_dispatch(
            self.document.id
        )

        first.status = ProcessingDispatch.Status.RETRY_WAIT
        first.save()

        second, created = create_processing_dispatch(
            self.document.id
        )

        self.assertFalse(created)
        self.assertEqual(first.id, second.id)

    def test_unique_active_dispatch_constraint(self):

        create_processing_dispatch(self.document.id)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProcessingDispatch.objects.create(
                    document=self.document,
                    celery_task_id="duplicate-active-test",
                )

    def test_invalid_max_attempts_constraint(self):

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProcessingDispatch.objects.create(
                    document=self.document,
                    celery_task_id="invalid-attempts-test",
                    max_attempts=0,
                )

    def test_unique_task_id_constraint(self):

        first, _ = create_processing_dispatch(
            self.document.id
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProcessingDispatch.objects.create(
                    document=self.document,
                    status=ProcessingDispatch.Status.CANCELLED,
                    celery_task_id=first.celery_task_id,
                )
