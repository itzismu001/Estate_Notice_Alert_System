from datetime import timedelta
from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    SourceDocument,
)

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)

from documents.services.dispatch_submission import (
    submit_processing_dispatch,
)

from documents.services.interrupted_dispatch_recovery import (
    recover_interrupted_dispatch,
)


PUBLISH_PATH = (
    "documents.services.dispatch_submission."
    "publish_processing_task"
)


class DispatchRaceTests(TransactionTestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Dispatch Race Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Dispatch Race Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

    def simulate_interrupted_submission(self):

        ProcessingDispatch.objects.filter(
            pk=self.dispatch.id
        ).update(
            last_attempt_at=timezone.now()
            - timedelta(seconds=300)
        )

        result = recover_interrupted_dispatch(
            self.dispatch.id,
            dry_run=False,
        )

        self.assertTrue(result["changed"])

    def simulate_consumption(self):

        ProcessingDispatch.objects.filter(
            pk=self.dispatch.id
        ).update(
            status=ProcessingDispatch.Status.CONSUMED,
            consumed_at=timezone.now(),
            next_retry_at=None,
            error_message="",
        )

    def test_late_success_preserves_recovery_state(self):

        def delayed_publish(dispatch):
            self.simulate_interrupted_submission()

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

        self.assertEqual(self.dispatch.attempt_count, 1)
        self.assertIsNotNone(self.dispatch.next_retry_at)

    def test_late_failure_preserves_recovery_state(self):

        def delayed_publish(dispatch):
            self.simulate_interrupted_submission()
            raise ConnectionError("Late Redis failure")

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

        self.assertIn(
            "publication outcome unknown",
            self.dispatch.error_message,
        )

        self.assertEqual(self.dispatch.attempt_count, 1)

    def test_late_success_preserves_consumed_state(self):

        def delayed_publish(dispatch):
            self.simulate_consumption()

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertIsNotNone(self.dispatch.consumed_at)

    def test_late_failure_preserves_consumed_state(self):

        def delayed_publish(dispatch):
            self.simulate_consumption()
            raise ConnectionError("Late Redis failure")

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertEqual(self.dispatch.error_message, "")
        self.assertIsNone(self.dispatch.next_retry_at)

    def test_old_success_cannot_overwrite_new_attempt(self):

        def delayed_publish(dispatch):

            self.simulate_interrupted_submission()

            ProcessingDispatch.objects.filter(
                pk=self.dispatch.id
            ).update(
                status=ProcessingDispatch.Status.SUBMITTING,
                attempt_count=2,
                last_attempt_at=timezone.now(),
                next_retry_at=None,
            )

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTING,
        )

        self.assertEqual(self.dispatch.attempt_count, 2)
        self.assertIsNone(self.dispatch.submitted_at)

    def test_old_failure_cannot_overwrite_new_attempt(self):

        def delayed_publish(dispatch):

            self.simulate_interrupted_submission()

            ProcessingDispatch.objects.filter(
                pk=self.dispatch.id
            ).update(
                status=ProcessingDispatch.Status.SUBMITTING,
                attempt_count=2,
                last_attempt_at=timezone.now(),
                next_retry_at=None,
                error_message="New attempt in progress",
            )

            raise ConnectionError("Old publisher failed")

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTING,
        )

        self.assertEqual(self.dispatch.attempt_count, 2)

        self.assertEqual(
            self.dispatch.error_message,
            "New attempt in progress",
        )

        self.assertIsNone(self.dispatch.next_retry_at)

    def test_late_success_preserves_exhausted_state(self):

        self.dispatch.attempt_count = 4
        self.dispatch.save()

        def delayed_publish(dispatch):
            self.simulate_interrupted_submission()

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.EXHAUSTED,
        )

        self.assertEqual(self.dispatch.attempt_count, 5)
        self.assertIsNone(self.dispatch.next_retry_at)

    def test_late_failure_preserves_cancelled_state(self):

        def delayed_publish(dispatch):

            SourceDocument.objects.filter(
                pk=self.document.id
            ).update(
                status=SourceDocument.Status.COMPLETED
            )

            self.simulate_interrupted_submission()

            raise ConnectionError("Late Redis failure")

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

        self.assertIsNone(self.dispatch.next_retry_at)

    def test_task_identity_survives_interrupted_publication(self):

        original_task_id = self.dispatch.celery_task_id

        def delayed_publish(dispatch):
            self.simulate_interrupted_submission()

        with patch(
            PUBLISH_PATH,
            side_effect=delayed_publish,
        ):
            submit_processing_dispatch(
                self.dispatch.id
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.celery_task_id,
            original_task_id,
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            0,
        )
