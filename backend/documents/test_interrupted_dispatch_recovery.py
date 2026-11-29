import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TransactionTestCase
from django.utils import timezone

from sources.models import Source
from documents.models import ProcessingDispatch, SourceDocument

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)
from documents.services.dispatch_submission import (
    submit_processing_dispatch,
)
from documents.services.interrupted_dispatch_recovery import (
    get_interrupted_dispatches,
    recover_interrupted_dispatch,
)

PUBLISH_PATH = (
    "documents.tasks.process_source_document_task.apply_async"
)


class InterruptedDispatchRecoveryTests(TransactionTestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Interrupted Recovery Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Interrupted Recovery PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

        self.mark_submitting()

    def mark_submitting(self, age=300, attempts=1):
        self.dispatch.status = ProcessingDispatch.Status.SUBMITTING
        self.dispatch.attempt_count = attempts
        self.dispatch.last_attempt_at = (
            timezone.now() - timedelta(seconds=age)
        )
        self.dispatch.next_retry_at = None
        self.dispatch.save()

    def recover(self, dry_run=False):
        result = recover_interrupted_dispatch(
            self.dispatch.id,
            dry_run=dry_run,
        )
        self.dispatch.refresh_from_db()
        return result

    def test_stale_submission_selected(self):
        self.assertEqual(
            [item.id for item in get_interrupted_dispatches()],
            [self.dispatch.id],
        )

    def test_recent_submission_excluded(self):
        self.mark_submitting(age=30)
        self.assertEqual(get_interrupted_dispatches(), [])

    def test_other_statuses_excluded(self):
        for status in ProcessingDispatch.Status.values:
            if status == ProcessingDispatch.Status.SUBMITTING:
                continue
            with self.subTest(status=status):
                self.dispatch.status = status
                self.dispatch.save()
                self.assertEqual(get_interrupted_dispatches(), [])

    def test_document_filter(self):
        self.assertEqual(
            get_interrupted_dispatches(
                document_id=self.document.id + 10000
            ),
            [],
        )
        self.assertEqual(
            len(get_interrupted_dispatches(
                document_id=self.document.id
            )),
            1,
        )

    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):
            get_interrupted_dispatches(stale_seconds=30)

    def test_invalid_limit(self):
        for limit in [0, -1, 1001]:
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    get_interrupted_dispatches(limit=limit)

    def test_missing_timestamp_fallback(self):
        ProcessingDispatch.objects.filter(
            pk=self.dispatch.id
        ).update(
            last_attempt_at=None,
            updated_at=timezone.now() - timedelta(seconds=300),
        )

        self.assertEqual(len(get_interrupted_dispatches()), 1)
        self.recover()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

    def test_dry_run_preserves_state(self):
        result = self.recover(dry_run=True)
        self.assertEqual(result["action"], "would_recover")
        self.assertFalse(result["changed"])
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTING,
        )
        self.assertIsNone(self.dispatch.next_retry_at)

    def test_stale_submission_recovered(self):
        result = self.recover()
        self.assertTrue(result["changed"])
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )
        self.assertIsNotNone(self.dispatch.next_retry_at)
        self.assertIn(
            "publication outcome unknown",
            self.dispatch.error_message,
        )

    def test_task_identity_preserved(self):
        task_id = self.dispatch.celery_task_id
        self.recover()
        self.assertEqual(self.dispatch.celery_task_id, task_id)

    def test_attempt_count_preserved(self):
        self.mark_submitting(attempts=2)
        self.recover()
        self.assertEqual(self.dispatch.attempt_count, 2)

    def test_retry_backoff(self):
        self.mark_submitting(attempts=2)
        before = timezone.now()
        self.recover()
        after = timezone.now()

        self.assertGreaterEqual(
            self.dispatch.next_retry_at,
            before + timedelta(seconds=60),
        )
        self.assertLessEqual(
            self.dispatch.next_retry_at,
            after + timedelta(seconds=60),
        )

    def test_exhausted_submission(self):
        self.mark_submitting(attempts=5)
        self.recover()
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.EXHAUSTED,
        )
        self.assertIsNone(self.dispatch.next_retry_at)

    def test_completed_document_cancelled(self):
        self.document.status = SourceDocument.Status.COMPLETED
        self.document.save()
        self.recover()
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

    def test_processing_document_cancelled(self):
        self.document.status = SourceDocument.Status.PROCESSING
        self.document.save()
        self.recover()
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

    def test_recent_submission_skipped_after_lock(self):
        self.mark_submitting(age=10)
        result = self.recover()
        self.assertFalse(result["changed"])
        self.assertEqual(
            result["reason"],
            "submission_not_stale",
        )

    def test_consumed_dispatch_protected(self):
        self.dispatch.status = ProcessingDispatch.Status.CONSUMED
        self.dispatch.consumed_at = timezone.now()
        self.dispatch.save()

        result = self.recover()
        self.assertEqual(result["action"], "skipped")
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

    def test_submitted_dispatch_protected(self):
        self.dispatch.status = ProcessingDispatch.Status.SUBMITTED
        self.dispatch.submitted_at = timezone.now()
        self.dispatch.save()

        result = self.recover()
        self.assertEqual(result["action"], "skipped")
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )

    def test_repeated_recovery_safe(self):
        first = self.recover()
        second = self.recover()
        self.assertTrue(first["changed"])
        self.assertFalse(second["changed"])

    def test_recovery_does_not_publish(self):
        with patch(PUBLISH_PATH) as publish:
            self.recover()
            publish.assert_not_called()

    def test_recovery_does_not_create_job(self):
        self.recover()
        self.document.refresh_from_db()
        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )
        self.assertEqual(
            self.document.processing_jobs.count(),
            0,
        )

    def test_recovered_dispatch_can_be_submitted(self):
        task_id = self.dispatch.celery_task_id
        self.recover()

        ProcessingDispatch.objects.filter(
            pk=self.dispatch.id
        ).update(
            next_retry_at=timezone.now() - timedelta(seconds=1)
        )

        with patch(PUBLISH_PATH) as publish:
            submitted = submit_processing_dispatch(
                self.dispatch.id
            )

        self.assertTrue(submitted)
        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )
        self.assertEqual(self.dispatch.attempt_count, 2)

        publish.assert_called_once_with(
            args=[self.document.id],
            kwargs={"dispatch_id": self.dispatch.id},
            task_id=task_id,
            retry=False,
        )

    def test_command_default_dry_run(self):
        output = StringIO()
        call_command(
            "recover_interrupted_dispatches",
            stdout=output,
        )
        report = json.loads(output.getvalue())
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["would_recover"], 1)
        self.assertEqual(report["recovered"], 0)

        self.dispatch.refresh_from_db()
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTING,
        )

    def test_command_apply(self):
        output = StringIO()
        call_command(
            "recover_interrupted_dispatches",
            "--apply",
            stdout=output,
        )
        report = json.loads(output.getvalue())
        self.assertFalse(report["dry_run"])
        self.assertEqual(report["recovered"], 1)

        self.dispatch.refresh_from_db()
        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

    def test_command_invalid_threshold(self):
        with self.assertRaises(CommandError):
            call_command(
                "recover_interrupted_dispatches",
                "--stale-seconds", "10",
            )

    def test_command_invalid_limit(self):
        with self.assertRaises(CommandError):
            call_command(
                "recover_interrupted_dispatches",
                "--limit", "0",
            )

    def test_command_invalid_document(self):
        with self.assertRaises(CommandError):
            call_command(
                "recover_interrupted_dispatches",
                "--document-id", "-1",
            )
