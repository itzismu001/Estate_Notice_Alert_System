from unittest.mock import patch

from django.db import transaction
from django.test import TransactionTestCase

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    SourceDocument,
)

from documents.services.processing_dispatcher import (
    dispatch_document_processing,
)


PUBLISH_PATH = (
    "documents.tasks."
    "process_source_document_task.apply_async"
)


class DispatcherIntegrationTests(TransactionTestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Dispatcher Integration Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Dispatcher Integration PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

    def test_dispatch_is_persisted_before_commit(self):

        with patch(PUBLISH_PATH) as publish:

            with transaction.atomic():

                result = dispatch_document_processing(
                    self.document.id
                )

                self.assertTrue(result)

                dispatch = (
                    self.document.processing_dispatches.get()
                )

                self.assertEqual(
                    dispatch.status,
                    ProcessingDispatch.Status.PENDING,
                )

                publish.assert_not_called()

            dispatch.refresh_from_db()

            self.assertEqual(
                dispatch.status,
                ProcessingDispatch.Status.SUBMITTED,
            )

            publish.assert_called_once_with(
                args=[self.document.id],
                kwargs={"dispatch_id": dispatch.id},
                task_id=dispatch.celery_task_id,
                retry=False,
            )

    def test_transaction_rollback_prevents_publication(self):

        with patch(PUBLISH_PATH) as publish:

            with self.assertRaises(RuntimeError):

                with transaction.atomic():

                    dispatch_document_processing(
                        self.document.id
                    )

                    raise RuntimeError(
                        "Simulated transaction rollback"
                    )

            publish.assert_not_called()

        self.assertFalse(
            self.document.processing_dispatches.exists()
        )

    def test_duplicate_requests_reuse_dispatch(self):

        with patch(PUBLISH_PATH) as publish:

            first = dispatch_document_processing(
                self.document.id
            )

            second = dispatch_document_processing(
                self.document.id
            )

            self.assertTrue(first)
            self.assertTrue(second)

            publish.assert_called_once()

        self.assertEqual(
            self.document.processing_dispatches.count(),
            1,
        )

    def test_queue_failure_preserves_persistent_request(self):

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError("Redis unavailable"),
        ):

            result = dispatch_document_processing(
                self.document.id
            )

        self.assertTrue(result)

        dispatch = (
            self.document.processing_dispatches.get()
        )

        self.assertEqual(
            dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

        self.assertEqual(dispatch.attempt_count, 1)
        self.assertIsNotNone(dispatch.next_retry_at)

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            0,
        )

    def test_duplicate_request_does_not_bypass_backoff(self):

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError("Redis unavailable"),
        ) as publish:

            dispatch_document_processing(
                self.document.id
            )

            dispatch_document_processing(
                self.document.id
            )

            publish.assert_called_once()

        dispatch = (
            self.document.processing_dispatches.get()
        )

        self.assertEqual(
            dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

        self.assertEqual(dispatch.attempt_count, 1)

    def test_multiple_requests_in_same_transaction(self):

        with patch(PUBLISH_PATH) as publish:

            with transaction.atomic():

                first = dispatch_document_processing(
                    self.document.id
                )

                second = dispatch_document_processing(
                    self.document.id
                )

                self.assertTrue(first)
                self.assertTrue(second)

                self.assertEqual(
                    self.document.processing_dispatches.count(),
                    1,
                )

                publish.assert_not_called()

            publish.assert_called_once()

    def test_completed_document_is_not_dispatched(self):

        self.document.status = (
            SourceDocument.Status.COMPLETED
        )

        self.document.save()

        with patch(PUBLISH_PATH) as publish:

            result = dispatch_document_processing(
                self.document.id
            )

            self.assertFalse(result)
            publish.assert_not_called()

        self.assertFalse(
            self.document.processing_dispatches.exists()
        )
