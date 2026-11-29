import json

from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from sources.models import Source

from documents.models import (
    ProcessingDispatch,
    ProcessingJob,
    SourceDocument,
)

from documents.services.abandoned_job_recovery import (
    AbandonedJobRecoveryError,
    recover_abandoned_job,
    recover_abandoned_jobs,
)

from documents.services.processing_heartbeat import (
    refresh_processing_heartbeat,
)


SERVICE = "documents.services.abandoned_job_recovery"


class AbandonedJobRecoveryTests(TestCase):

    def setUp(self):

        source = Source.objects.create(
            name="Automatic Recovery Test Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.document = SourceDocument.objects.create(
            source=source,
            title="Automatic Recovery Test PDF",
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
            retry_count=0,
            max_retries=3,
        )

    def recover(self, **kwargs):

        options = {
            "document_id": self.document.id,
            "job_id": self.job.id,
            "execution_token": self.job.execution_token,
            "dry_run": False,
        }

        options.update(kwargs)

        return recover_abandoned_job(**options)

    def assert_original_state(self):

        self.document.refresh_from_db()
        self.job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.PROCESSING,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertIsNone(
            self.job.ownership_revoked_at
        )

        self.assertFalse(
            ProcessingDispatch.objects.filter(
                document=self.document
            ).exists()
        )

    def test_recovery_creates_persistent_dispatch(self):

        result = self.recover()

        self.assertTrue(result["recovered"])
        self.assertTrue(result["dispatch_created"])
        self.assertFalse(result["task_submitted"])

        self.document.refresh_from_db()
        self.job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.FAILED,
        )

        self.assertIsNotNone(
            self.job.ownership_revoked_at
        )

        dispatch = ProcessingDispatch.objects.get(
            document=self.document
        )

        self.assertEqual(
            dispatch.status,
            ProcessingDispatch.Status.PENDING,
        )

        self.assertEqual(dispatch.attempt_count, 0)
        self.assertEqual(result["next_retry_count"], 1)

    def test_dry_run_preserves_database(self):

        result = self.recover(dry_run=True)

        self.assertTrue(result["eligible"])
        self.assertTrue(result["would_recover"])
        self.assertFalse(result["recovered"])

        self.assert_original_state()

    def test_fresh_heartbeat_skipped(self):

        self.job.heartbeat_at = timezone.now()
        self.job.save()

        result = self.recover()

        self.assertEqual(
            result["reason"],
            "heartbeat_fresh",
        )

        self.assert_original_state()

    def test_missing_heartbeat_skipped(self):

        self.job.heartbeat_at = None
        self.job.save()

        result = self.recover()

        self.assertEqual(
            result["reason"],
            "heartbeat_missing",
        )

        self.assert_original_state()

    def test_wrong_token_skipped(self):

        result = self.recover(
            execution_token=uuid4()
        )

        self.assertEqual(
            result["reason"],
            "execution_ownership_lost",
        )

        self.assert_original_state()

    def test_retry_exhaustion(self):

        self.job.retry_count = 3
        self.job.save()

        result = self.recover()

        self.assertTrue(result["recovered"])
        self.assertFalse(result["retry_allowed"])

        self.document.refresh_from_db()
        self.job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.FAILED,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.FAILED,
        )

        self.assertFalse(
            ProcessingDispatch.objects.exists()
        )

    def test_duplicate_recovery_is_skipped(self):

        first = self.recover()
        second = self.recover()

        self.assertTrue(first["recovered"])
        self.assertFalse(second["recovered"])

        self.assertEqual(
            ProcessingDispatch.objects.count(),
            1,
        )

    def test_competing_pending_job_blocks_recovery(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.PENDING,
        )

        result = self.recover()

        self.assertEqual(
            result["reason"],
            "competing_active_jobs",
        )

        self.assert_original_state()

    def test_competing_running_job_blocks_recovery(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
        )

        result = self.recover()

        self.assertFalse(result["recovered"])

        self.assert_original_state()

    def test_dispatch_failure_rolls_back_recovery(self):

        with patch(
            SERVICE + ".create_processing_dispatch",
            side_effect=RuntimeError(
                "Simulated dispatch failure"
            ),
        ):
            with self.assertRaises(RuntimeError):
                self.recover()

        self.assert_original_state()

    def test_blocked_dispatch_rolls_back_recovery(self):

        with patch(
            SERVICE + ".create_processing_dispatch",
            return_value=(None, False),
        ):
            with self.assertRaises(
                AbandonedJobRecoveryError
            ):
                self.recover()

        self.assert_original_state()

    def test_old_worker_cannot_refresh_heartbeat(self):

        token = self.job.execution_token

        self.recover()

        refreshed = refresh_processing_heartbeat(
            document_id=self.document.id,
            job_id=self.job.id,
            execution_token=token,
        )

        self.assertFalse(refreshed)

    def test_original_execution_identity_preserved(self):

        token = self.job.execution_token
        heartbeat = self.job.heartbeat_at
        started = self.job.started_at

        self.recover()

        self.job.refresh_from_db()

        self.assertEqual(
            self.job.execution_token,
            token,
        )

        self.assertEqual(
            self.job.heartbeat_at,
            heartbeat,
        )

        self.assertEqual(
            self.job.started_at,
            started,
        )

    def test_batch_dry_run(self):

        report = recover_abandoned_jobs()

        self.assertTrue(report["dry_run"])
        self.assertEqual(report["selected"], 1)
        self.assertEqual(report["eligible"], 1)
        self.assertEqual(report["recovered"], 0)

        self.assert_original_state()

    def test_batch_apply(self):

        report = recover_abandoned_jobs(
            dry_run=False
        )

        self.assertEqual(report["recovered"], 1)
        self.assertEqual(report["dispatches_created"], 1)
        self.assertEqual(report["errors"], 0)

    def test_command_defaults_to_dry_run(self):

        output = StringIO()

        call_command(
            "recover_abandoned_jobs",
            stdout=output,
        )

        report = json.loads(output.getvalue())

        self.assertTrue(report["dry_run"])

        self.assert_original_state()

    def test_recovery_does_not_publish_to_celery(self):

        with patch(
            "documents.tasks."
            "process_source_document_task.apply_async"
        ) as publish:

            self.recover()

        publish.assert_not_called()

    def test_invalid_threshold_rejected(self):

        with self.assertRaises(ValueError):
            self.recover(stale_seconds=299)

        self.assert_original_state()

    def test_historical_failures_exhaust_retry_limit(self):

        for _ in range(3):
            ProcessingJob.objects.create(
                document=self.document,
                job_type=ProcessingJob.JobType.NOTICE_DETECTION,
                status=ProcessingJob.Status.FAILED,
                retry_count=0,
                max_retries=3,
            )

        # Ensure the running attempt is the latest job.
        self.job.delete()

        self.job = ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.RUNNING,
            execution_token=uuid4(),
            heartbeat_at=(
                timezone.now() - timedelta(minutes=10)
            ),
            retry_count=0,
            max_retries=3,
        )

        result = self.recover()

        self.assertTrue(result["recovered"])
        self.assertFalse(result["retry_allowed"])
        self.assertEqual(result["next_retry_count"], 4)

        self.document.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.FAILED,
        )

        self.assertFalse(
            ProcessingDispatch.objects.exists()
        )

    def test_heartbeat_refresh_after_candidate_selection(self):

        from documents.services.abandoned_job_detection import (
            get_abandoned_jobs,
        )

        candidates = get_abandoned_jobs()

        self.assertEqual(len(candidates), 1)

        refreshed = refresh_processing_heartbeat(
            document_id=self.document.id,
            job_id=self.job.id,
            execution_token=self.job.execution_token,
        )

        self.assertTrue(refreshed)

        result = recover_abandoned_job(
            document_id=candidates[0].document_id,
            job_id=candidates[0].id,
            execution_token=candidates[0].execution_token,
            dry_run=False,
        )

        self.assertFalse(result["recovered"])
        self.assertEqual(
            result["reason"],
            "heartbeat_fresh",
        )

        self.assert_original_state()

    def test_exhausted_dispatch_rolls_back_recovery(self):

        dispatch = ProcessingDispatch.objects.create(
            document=self.document,
            status=ProcessingDispatch.Status.EXHAUSTED,
            celery_task_id=str(uuid4()),
            attempt_count=5,
            max_attempts=5,
        )

        with self.assertRaises(AbandonedJobRecoveryError):
            self.recover()

        self.document.refresh_from_db()
        self.job.refresh_from_db()
        dispatch.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.PROCESSING,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertIsNone(
            self.job.ownership_revoked_at
        )

        self.assertEqual(
            dispatch.status,
            ProcessingDispatch.Status.EXHAUSTED,
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(), 1
        )

    def test_replacement_dispatch_has_new_task_identity(self):

        original_task_id = str(uuid4())

        self.job.celery_task_id = original_task_id
        self.job.save()

        original_dispatch = ProcessingDispatch.objects.create(
            document=self.document,
            status=ProcessingDispatch.Status.CONSUMED,
            celery_task_id=original_task_id,
            attempt_count=1,
            consumed_at=timezone.now(),
        )

        result = self.recover()

        replacement = ProcessingDispatch.objects.get(
            pk=result["dispatch_id"]
        )

        original_dispatch.refresh_from_db()

        self.assertNotEqual(
            replacement.celery_task_id,
            original_task_id,
        )

        self.assertEqual(
            original_dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertEqual(
            replacement.status,
            ProcessingDispatch.Status.PENDING,
        )

    def test_dry_run_performs_no_database_writes(self):

        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            result = self.recover(dry_run=True)

        self.assertTrue(result["would_recover"])

        forbidden = {
            "INSERT",
            "UPDATE",
            "DELETE",
            "TRUNCATE",
            "ALTER",
            "CREATE",
            "DROP",
        }

        for query in queries.captured_queries:
            sql = query["sql"].strip().upper()
            operation = sql.split()[0]

            self.assertNotIn(operation, forbidden)
            self.assertNotIn("NEXTVAL(", sql)
            self.assertNotIn("SETVAL(", sql)

        self.assert_original_state()

    def test_dry_run_does_not_create_dispatch(self):

        with patch(
            SERVICE + ".create_processing_dispatch"
        ) as create_dispatch:

            result = self.recover(dry_run=True)

        create_dispatch.assert_not_called()

        self.assertTrue(result["would_recover"])
        self.assert_original_state()

    def test_dry_run_does_not_save_models(self):

        with (
            patch.object(ProcessingJob, "save") as job_save,
            patch.object(SourceDocument, "save") as document_save,
            patch.object(ProcessingDispatch, "save") as dispatch_save,
        ):
            result = self.recover(dry_run=True)

        job_save.assert_not_called()
        document_save.assert_not_called()
        dispatch_save.assert_not_called()

        self.assertTrue(result["would_recover"])
        self.assert_original_state()

    def assert_active_dispatch_blocks_recovery(self, status):

        dispatch = ProcessingDispatch.objects.create(
            document=self.document,
            status=status,
            celery_task_id=str(uuid4()),
        )

        for dry_run in (True, False):

            result = self.recover(dry_run=dry_run)

            self.assertFalse(result["recovered"])
            self.assertFalse(result["eligible"])

            self.assertEqual(
                result["reason"],
                "active_processing_dispatch",
            )

        self.document.refresh_from_db()
        self.job.refresh_from_db()
        dispatch.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.PROCESSING,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertIsNone(self.job.ownership_revoked_at)
        self.assertEqual(dispatch.status, status)
        self.assertEqual(ProcessingDispatch.objects.count(), 1)

    def test_pending_dispatch_blocks_recovery(self):

        self.assert_active_dispatch_blocks_recovery(
            ProcessingDispatch.Status.PENDING
        )

    def test_submitting_dispatch_blocks_recovery(self):

        self.assert_active_dispatch_blocks_recovery(
            ProcessingDispatch.Status.SUBMITTING
        )

    def test_submitted_dispatch_blocks_recovery(self):

        self.assert_active_dispatch_blocks_recovery(
            ProcessingDispatch.Status.SUBMITTED
        )

    def test_retry_wait_dispatch_blocks_recovery(self):

        self.assert_active_dispatch_blocks_recovery(
            ProcessingDispatch.Status.RETRY_WAIT
        )

    def test_non_latest_processing_job_blocks_recovery(self):

        ProcessingJob.objects.create(
            document=self.document,
            job_type=ProcessingJob.JobType.NOTICE_DETECTION,
            status=ProcessingJob.Status.FAILED,
        )

        for dry_run in (True, False):

            result = self.recover(dry_run=dry_run)

            self.assertFalse(result["recovered"])
            self.assertFalse(result["eligible"])

            self.assertEqual(
                result["reason"],
                "not_latest_processing_job",
            )

        self.assert_original_state()

    def test_reused_dispatch_rolls_back_recovery(self):

        existing_dispatch = ProcessingDispatch.objects.create(
            document=self.document,
            status=ProcessingDispatch.Status.CONSUMED,
            celery_task_id=str(uuid4()),
            attempt_count=1,
        )

        with patch(
            SERVICE + ".create_processing_dispatch",
            return_value=(existing_dispatch, False),
        ):
            with self.assertRaises(AbandonedJobRecoveryError):
                self.recover()

        self.document.refresh_from_db()
        self.job.refresh_from_db()
        existing_dispatch.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.PROCESSING,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertIsNone(self.job.ownership_revoked_at)

        self.assertEqual(
            existing_dispatch.status,
            ProcessingDispatch.Status.CONSUMED,
        )

        self.assertEqual(ProcessingDispatch.objects.count(), 1)

    def test_dry_run_and_apply_retry_states_match(self):

        preview = self.recover(dry_run=True)
        applied = self.recover()

        for key in (
            "retry_allowed",
            "next_retry_count",
            "max_retries",
            "retry_reason",
            "new_document_status",
            "reason",
        ):
            self.assertEqual(preview[key], applied[key])

        self.assertTrue(applied["recovered"])

    def test_exhausted_dispatch_dry_run_is_blocked(self):

        ProcessingDispatch.objects.create(
            document=self.document,
            status=ProcessingDispatch.Status.EXHAUSTED,
            celery_task_id=str(uuid4()),
            attempt_count=5,
            max_attempts=5,
        )

        with patch(
            SERVICE + ".create_processing_dispatch"
        ) as create_dispatch:

            with self.assertRaises(AbandonedJobRecoveryError):
                self.recover(dry_run=True)

        create_dispatch.assert_not_called()

        self.document.refresh_from_db()
        self.job.refresh_from_db()

        self.assertEqual(
            self.document.status,
            SourceDocument.Status.PROCESSING,
        )

        self.assertEqual(
            self.job.status,
            ProcessingJob.Status.RUNNING,
        )

        self.assertIsNone(self.job.ownership_revoked_at)
        self.assertEqual(ProcessingDispatch.objects.count(), 1)

    def test_exhausted_retry_preview_matches_apply(self):

        self.job.retry_count = 3
        self.job.save()

        preview = self.recover(dry_run=True)

        self.assert_original_state()

        applied = self.recover()

        self.assertFalse(preview["retry_allowed"])
        self.assertFalse(applied["retry_allowed"])

        self.assertEqual(
            preview["next_retry_count"],
            applied["next_retry_count"],
        )

        self.assertEqual(
            preview["new_document_status"],
            SourceDocument.Status.FAILED,
        )

        self.assertEqual(
            applied["new_document_status"],
            SourceDocument.Status.FAILED,
        )

        self.assertFalse(ProcessingDispatch.objects.exists())
