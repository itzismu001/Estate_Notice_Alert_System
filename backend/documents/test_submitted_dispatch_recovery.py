import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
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
    submit_processing_dispatch,
)

from documents.services.submitted_dispatch_recovery import (
    get_stale_submitted_dispatches,
    recover_submitted_dispatch,
)

from documents.services.processing_runner import (
    execute_document_processing,
)


PUBLISH_PATH = (
    "documents.tasks.process_source_document_task.apply_async"
)


class SubmittedDispatchRecoveryTests(TransactionTestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Submitted Recovery Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Submitted Recovery Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

        self.mark_submitted()

    def mark_submitted(self, age=7200, attempts=1):

        self.dispatch.status = (
            ProcessingDispatch.Status.SUBMITTED
        )

        self.dispatch.attempt_count = attempts

        self.dispatch.submitted_at = (
            timezone.now() - timedelta(seconds=age)
        )

        self.dispatch.last_attempt_at = (
            self.dispatch.submitted_at
        )

        self.dispatch.next_retry_at = None
        self.dispatch.save()

    def recover(self, dry_run=False, confirm=True):

        result = recover_submitted_dispatch(
            self.dispatch.id,
            dry_run=dry_run,
            confirm_recovery=confirm,
        )

        self.dispatch.refresh_from_db()

        return result

    def test_stale_submission_selected(self):

        self.assertEqual(
            [
                item.id
                for item in get_stale_submitted_dispatches()
            ],
            [self.dispatch.id],
        )

    def test_recent_submission_excluded(self):

        self.mark_submitted(age=600)

        self.assertEqual(
            get_stale_submitted_dispatches(),
            [],
        )

    def test_other_statuses_excluded(self):

        for status in ProcessingDispatch.Status.values:

            if status == ProcessingDispatch.Status.SUBMITTED:
                continue

            with self.subTest(status=status):

                self.dispatch.status = status
                self.dispatch.save()

                self.assertEqual(
                    get_stale_submitted_dispatches(),
                    [],
                )

    def test_document_filter(self):

        self.assertEqual(
            get_stale_submitted_dispatches(
                document_id=self.document.id + 10000
            ),
            [],
        )

        self.assertEqual(
            len(get_stale_submitted_dispatches(
                document_id=self.document.id
            )),
            1,
        )

    def test_invalid_threshold(self):

        with self.assertRaises(ValueError):

            get_stale_submitted_dispatches(
                stale_seconds=600
            )

    def test_invalid_limit(self):

        for limit in [0, -1, 1001]:

            with self.subTest(limit=limit):

                with self.assertRaises(ValueError):

                    get_stale_submitted_dispatches(
                        limit=limit
                    )

    def test_missing_timestamp_excluded(self):

        self.dispatch.submitted_at = None
        self.dispatch.save()

        self.assertEqual(
            get_stale_submitted_dispatches(),
            [],
        )

        result = self.recover()

        self.assertEqual(
            result["reason"],
            "missing_submission_timestamp",
        )

    def test_dry_run_preserves_state(self):

        result = self.recover(
            dry_run=True,
            confirm=False,
        )

        self.assertEqual(
            result["action"],
            "would_recover",
        )

        self.assertFalse(result["changed"])

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )

        self.assertIsNone(self.dispatch.next_retry_at)

    def test_recovery_requires_confirmation(self):

        with self.assertRaises(ValueError):

            self.recover(confirm=False)

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )

    def test_stale_submission_recovered(self):

        result = self.recover()

        self.assertTrue(result["changed"])

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

        self.assertIsNotNone(
            self.dispatch.next_retry_at
        )

    def test_message_loss_not_claimed_as_confirmed(self):

        result = self.recover()

        self.assertFalse(
            result["message_loss_confirmed"]
        )

        self.assertIn(
            "Broker message loss is unverified",
            self.dispatch.error_message,
        )

    def test_task_identity_preserved(self):

        original_task_id = self.dispatch.celery_task_id

        self.recover()

        self.assertEqual(
            self.dispatch.celery_task_id,
            original_task_id,
        )

    def test_attempt_count_preserved(self):

        self.mark_submitted(attempts=2)

        self.recover()

        self.assertEqual(
            self.dispatch.attempt_count,
            2,
        )

    def test_submission_timestamp_preserved(self):

        original_timestamp = self.dispatch.submitted_at

        self.recover()

        self.assertEqual(
            self.dispatch.submitted_at,
            original_timestamp,
        )

    def test_retry_backoff(self):

        self.mark_submitted(attempts=2)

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

        self.mark_submitted(attempts=5)

        self.recover()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.EXHAUSTED,
        )

        self.assertIsNone(
            self.dispatch.next_retry_at
        )

    def test_completed_document_cancelled(self):

        self.document.status = (
            SourceDocument.Status.COMPLETED
        )

        self.document.save()

        self.recover()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

    def test_processing_document_cancelled(self):

        self.document.status = (
            SourceDocument.Status.PROCESSING
        )

        self.document.save()

        self.recover()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

    def test_active_processing_job_blocks_recovery(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            started_at=timezone.now(),
        )

        self.recover()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

    def test_recent_submission_skipped_after_lock(self):

        self.mark_submitted(age=60)

        result = self.recover()

        self.assertFalse(result["changed"])

        self.assertEqual(
            result["reason"],
            "submission_not_stale",
        )

    def test_consumed_dispatch_protected(self):

        self.dispatch.status = (
            ProcessingDispatch.Status.CONSUMED
        )

        self.dispatch.consumed_at = timezone.now()
        self.dispatch.save()

        result = self.recover()

        self.assertEqual(
            result["action"],
            "skipped",
        )

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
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

    def test_recovered_dispatch_can_be_resubmitted(self):

        original_task_id = self.dispatch.celery_task_id

        self.recover()

        ProcessingDispatch.objects.filter(
            pk=self.dispatch.id
        ).update(
            next_retry_at=timezone.now()
            - timedelta(seconds=1)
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

        self.assertEqual(
            self.dispatch.attempt_count,
            2,
        )

        publish.assert_called_once_with(
            args=[self.document.id],
            kwargs={"dispatch_id": self.dispatch.id},
            task_id=original_task_id,
            retry=False,
        )

    def test_original_message_can_claim_recovered_dispatch(self):

        self.recover()

        with patch(
            "documents.services.processing_runner."
            "resolve_document_path",
            side_effect=FileNotFoundError("Test PDF missing"),
        ):

            with self.assertRaises(FileNotFoundError):

                execute_document_processing(
                    document_id=self.document.id,
                    dispatch_id=self.dispatch.id,
                    task_id=self.dispatch.celery_task_id,
                )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            1,
        )

        duplicate = execute_document_processing(
            document_id=self.document.id,
            dispatch_id=self.dispatch.id,
            task_id=self.dispatch.celery_task_id,
        )

        self.assertTrue(duplicate["skipped"])

        self.assertEqual(
            duplicate["reason"],
            "dispatch_already_consumed",
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            1,
        )

    def test_command_default_dry_run(self):

        output = StringIO()

        call_command(
            "recover_submitted_dispatches",
            stdout=output,
        )

        report = json.loads(output.getvalue())

        self.assertTrue(report["dry_run"])

        self.assertEqual(
            report["would_recover"],
            1,
        )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )

    def test_command_requires_confirmation(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--apply",
                "--dispatch-id",
                str(self.dispatch.id),
            )

    def test_command_prevents_bulk_recovery(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--apply",
                "--confirm-recovery",
            )

    def test_command_confirmed_recovery(self):

        output = StringIO()

        call_command(
            "recover_submitted_dispatches",
            "--apply",
            "--confirm-recovery",
            "--dispatch-id",
            str(self.dispatch.id),
            stdout=output,
        )

        report = json.loads(output.getvalue())

        self.assertEqual(report["recovered"], 1)

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

    def test_command_invalid_threshold(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--stale-seconds",
                "600",
            )

    def test_command_invalid_limit(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--limit",
                "0",
            )

    def test_command_invalid_document(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--document-id",
                "-1",
            )

    def test_command_invalid_dispatch(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--dispatch-id",
                "-1",
            )

    def test_command_missing_dispatch(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_submitted_dispatches",
                "--dispatch-id",
                str(self.dispatch.id + 10000),
            )
