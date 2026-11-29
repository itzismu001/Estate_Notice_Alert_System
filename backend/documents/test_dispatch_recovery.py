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
)

from documents.services.dispatch_requests import (
    create_processing_dispatch,
)

from documents.services.dispatch_recovery import (
    get_due_dispatches,
    recover_due_dispatches,
)


PUBLISH_PATH = (
    "documents.tasks."
    "process_source_document_task.apply_async"
)


class DispatchRecoveryTests(TransactionTestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Recovery Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=self.source,
            title="Recovery Test PDF",
            status=SourceDocument.Status.DOWNLOADED,
        )

        self.dispatch, _ = create_processing_dispatch(
            self.document.id
        )

    def create_extra_dispatch(self, title):

        document = SourceDocument.objects.create(
            source=self.source,
            title=title,
            status=SourceDocument.Status.DOWNLOADED,
        )

        dispatch, _ = create_processing_dispatch(
            document.id
        )

        return dispatch

    def set_retry_wait(self, seconds):

        self.dispatch.status = (
            ProcessingDispatch.Status.RETRY_WAIT
        )

        self.dispatch.attempt_count = 1

        self.dispatch.last_attempt_at = timezone.now()

        self.dispatch.next_retry_at = (
            timezone.now()
            + timedelta(seconds=seconds)
        )

        self.dispatch.save()

    def test_pending_dispatch_is_selected(self):

        selected = get_due_dispatches()

        self.assertEqual(
            [item.id for item in selected],
            [self.dispatch.id],
        )

    def test_overdue_retry_is_selected(self):

        self.set_retry_wait(-60)

        selected = get_due_dispatches()

        self.assertEqual(
            [item.id for item in selected],
            [self.dispatch.id],
        )

    def test_future_retry_is_not_selected(self):

        self.set_retry_wait(300)

        self.assertEqual(
            get_due_dispatches(),
            [],
        )

    def test_terminal_and_inflight_statuses_are_excluded(self):

        statuses = [
            ProcessingDispatch.Status.SUBMITTING,
            ProcessingDispatch.Status.SUBMITTED,
            ProcessingDispatch.Status.CONSUMED,
            ProcessingDispatch.Status.EXHAUSTED,
            ProcessingDispatch.Status.CANCELLED,
        ]

        for status in statuses:

            with self.subTest(status=status):

                self.dispatch.status = status
                self.dispatch.save()

                self.assertEqual(
                    get_due_dispatches(),
                    [],
                )

    def test_document_filter(self):

        other = self.create_extra_dispatch(
            "Second Newspaper"
        )

        selected = get_due_dispatches(
            document_id=other.document_id
        )

        self.assertEqual(
            [item.id for item in selected],
            [other.id],
        )

    def test_batch_limit(self):

        self.create_extra_dispatch("Second PDF")
        self.create_extra_dispatch("Third PDF")

        selected = get_due_dispatches(limit=2)

        self.assertEqual(len(selected), 2)

        self.assertEqual(
            selected[0].id,
            self.dispatch.id,
        )

    def test_invalid_batch_limit(self):

        for limit in [0, -1, 1001]:

            with self.subTest(limit=limit):

                with self.assertRaises(ValueError):

                    get_due_dispatches(limit=limit)

    def test_dry_run_does_not_modify_dispatch(self):

        with patch(PUBLISH_PATH) as publish:

            report = recover_due_dispatches()

            publish.assert_not_called()

        self.assertTrue(report["dry_run"])
        self.assertEqual(report["selected"], 1)
        self.assertEqual(report["attempted"], 0)

        self.assertEqual(
            report["results"][0]["action"],
            "would_attempt_submission",
        )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.PENDING,
        )

        self.assertEqual(
            self.dispatch.attempt_count,
            0,
        )

    def test_pending_dispatch_is_submitted(self):

        with patch(PUBLISH_PATH) as publish:

            report = recover_due_dispatches(
                dry_run=False
            )

        self.assertEqual(report["selected"], 1)
        self.assertEqual(report["attempted"], 1)
        self.assertEqual(report["submitted"], 1)
        self.assertEqual(report["errors"], 0)

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.SUBMITTED,
        )

        publish.assert_called_once_with(
            args=[self.document.id],
            kwargs={"dispatch_id": self.dispatch.id},
            task_id=self.dispatch.celery_task_id,
            retry=False,
        )

    def test_due_retry_preserves_task_identity(self):

        self.set_retry_wait(-60)

        original_task_id = self.dispatch.celery_task_id

        with patch(PUBLISH_PATH):

            report = recover_due_dispatches(
                dry_run=False
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(report["submitted"], 1)

        self.assertEqual(
            self.dispatch.celery_task_id,
            original_task_id,
        )

        self.assertEqual(
            self.dispatch.attempt_count,
            2,
        )

    def test_redis_failure_schedules_another_retry(self):

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError(
                "Redis unavailable"
            ),
        ):

            report = recover_due_dispatches(
                dry_run=False
            )

        self.assertEqual(report["submitted"], 0)
        self.assertEqual(report["not_submitted"], 1)
        self.assertEqual(report["errors"], 0)

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.RETRY_WAIT,
        )

        self.assertIsNotNone(
            self.dispatch.next_retry_at
        )

        self.assertEqual(
            self.dispatch.attempt_count,
            1,
        )

    def test_recovery_respects_submission_limit(self):

        self.set_retry_wait(-60)

        self.dispatch.attempt_count = 4
        self.dispatch.max_attempts = 5
        self.dispatch.save()

        with patch(
            PUBLISH_PATH,
            side_effect=ConnectionError(
                "Redis unavailable"
            ),
        ):

            recover_due_dispatches(
                dry_run=False
            )

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.EXHAUSTED,
        )

        self.assertEqual(
            self.dispatch.attempt_count,
            5,
        )

        self.assertIsNone(
            self.dispatch.next_retry_at
        )

        self.assertEqual(
            get_due_dispatches(),
            [],
        )

    def test_repeated_recovery_does_not_duplicate_submission(self):

        with patch(PUBLISH_PATH) as publish:

            first = recover_due_dispatches(
                dry_run=False
            )

            second = recover_due_dispatches(
                dry_run=False
            )

            publish.assert_called_once()

        self.assertEqual(first["submitted"], 1)
        self.assertEqual(second["selected"], 0)

    def test_recovery_does_not_create_processing_jobs(self):

        with patch(PUBLISH_PATH):

            recover_due_dispatches(
                dry_run=False
            )

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertEqual(
            self.document.processing_jobs.count(),
            0,
        )

    def test_completed_document_cancels_dispatch(self):

        self.document.status = (
            SourceDocument.Status.COMPLETED
        )

        self.document.save()

        with patch(PUBLISH_PATH) as publish:

            report = recover_due_dispatches(
                dry_run=False
            )

            publish.assert_not_called()

        self.dispatch.refresh_from_db()

        self.assertEqual(
            self.dispatch.status,
            ProcessingDispatch.Status.CANCELLED,
        )

        self.assertEqual(
            report["not_submitted"],
            1,
        )

    def test_unexpected_error_does_not_stop_batch(self):

        self.create_extra_dispatch(
            "Additional Recovery PDF"
        )

        with patch(
            "documents.services.dispatch_recovery."
            "submit_processing_dispatch_detailed",
            side_effect=[
                RuntimeError("Simulated error"),
                {
                    "publication_succeeded": True,
                    "publication_outcome": "returned_successfully",
                    "reason": "submission_recorded",
                    "state_updated": True,
                    "current_status": "SUBMITTED",
                },
            ],
        ) as submit:

            report = recover_due_dispatches(
                dry_run=False
            )

        self.assertEqual(submit.call_count, 2)
        self.assertEqual(report["attempted"], 2)
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["submitted"], 1)

    def test_management_command_defaults_to_dry_run(self):

        output = StringIO()

        with patch(PUBLISH_PATH) as publish:

            call_command(
                "recover_dispatches",
                stdout=output,
            )

            publish.assert_not_called()

        report = json.loads(output.getvalue())

        self.assertTrue(report["dry_run"])
        self.assertEqual(report["selected"], 1)
        self.assertEqual(report["attempted"], 0)

    def test_management_command_apply(self):

        output = StringIO()

        with patch(PUBLISH_PATH) as publish:

            call_command(
                "recover_dispatches",
                "--apply",
                "--document-id",
                str(self.document.id),
                stdout=output,
            )

            publish.assert_called_once()

        report = json.loads(output.getvalue())

        self.assertFalse(report["dry_run"])
        self.assertEqual(report["submitted"], 1)

    def test_management_command_rejects_invalid_limit(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_dispatches",
                "--limit",
                "0",
            )

    def test_management_command_rejects_invalid_document(self):

        with self.assertRaises(CommandError):

            call_command(
                "recover_dispatches",
                "--document-id",
                "-1",
            )

    def test_management_command_reports_unexpected_errors(self):

        with patch(
            "documents.services.dispatch_recovery."
            "submit_processing_dispatch_detailed",
            side_effect=RuntimeError(
                "Simulated recovery failure"
            ),
        ):

            with self.assertRaises(CommandError):

                call_command(
                    "recover_dispatches",
                    "--apply",
                    stdout=StringIO(),
                )
