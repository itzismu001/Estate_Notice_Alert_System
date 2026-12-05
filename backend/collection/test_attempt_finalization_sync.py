from unittest.mock import patch
from uuid import uuid4

from django.db import transaction, DatabaseError
from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
    finalize_collection_run,
    CollectionLifecycleError,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from collection.services.collection_heartbeat import (
    refresh_collection_heartbeat,
)


class AttemptFinalizationSynchronizationTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
            worker_hostname="test-worker",
            celery_task_id="test-task",
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

        self.attempt = self.run.execution_attempts.get()

    def finalize(
        self,
        successful=1,
        failed=0,
        error_message="",
        token=None,
    ):

        return finalize_collection_run(
            collection_run_id=self.run.id,
            execution_token=(
                self.token if token is None else token
            ),
            successful=successful,
            failed=failed,
            error_message=error_message,
        )

    def snapshot(self):

        return (
            CollectionRun.objects.values().get(
                pk=self.run.pk
            ),
            CollectionExecutionAttempt.objects.values().get(
                pk=self.attempt.pk
            ),
        )

    def assert_synchronized(self, expected_status):

        self.run.refresh_from_db()
        self.attempt.refresh_from_db()

        self.assertEqual(
            self.run.status,
            expected_status,
        )

        self.assertEqual(
            self.attempt.status,
            expected_status,
        )

        self.assertIsNotNone(
            self.run.finished_at
        )

        self.assertEqual(
            self.run.finished_at,
            self.attempt.finished_at,
        )

        self.assertEqual(
            self.run.error_message,
            self.attempt.error_message,
        )

    def test_success_synchronizes_both_records(self):

        self.finalize(successful=3)

        self.assert_synchronized("COMPLETED")

        self.assertEqual(
            self.run.successful_documents,
            3,
        )

    def test_failure_synchronizes_both_records(self):

        self.finalize(
            successful=0,
            failed=2,
            error_message="Download failed",
        )

        self.assert_synchronized("FAILED")

        self.assertEqual(
            self.attempt.error_message,
            "Download failed",
        )

    def test_partial_synchronizes_both_records(self):

        self.finalize(
            successful=2,
            failed=1,
            error_message="One download failed",
        )

        self.assert_synchronized("PARTIAL")

        self.assertEqual(
            self.run.total_documents,
            3,
        )

    def test_success_clears_error_message(self):

        self.finalize(
            error_message="Ignored success error",
        )

        self.assert_synchronized("COMPLETED")

        self.assertEqual(
            self.attempt.error_message,
            "",
        )

    def test_exact_finished_timestamp(self):

        now = timezone.now()

        with patch(
            "collection.services.collection_lifecycle."
            "timezone.now",
            return_value=now,
        ):
            self.finalize()

        self.assert_synchronized("COMPLETED")

        self.assertEqual(
            self.attempt.finished_at,
            now,
        )

    def test_invalid_token_changes_nothing(self):

        before = self.snapshot()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            self.finalize(token=uuid4())

        self.assertEqual(before, self.snapshot())

    def test_revoked_attempt_changes_nothing(self):

        self.attempt.ownership_revoked_at = timezone.now()

        self.attempt.save(
            update_fields=["ownership_revoked_at"]
        )

        before = self.snapshot()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            self.finalize()

        self.assertEqual(before, self.snapshot())

    def test_revoked_run_changes_nothing(self):

        self.run.ownership_revoked_at = timezone.now()

        self.run.save(
            update_fields=["ownership_revoked_at"]
        )

        before = self.snapshot()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            self.finalize()

        self.assertEqual(before, self.snapshot())

    def test_duplicate_finalization_rejected(self):

        self.finalize()

        before = self.snapshot()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            self.finalize()

        self.assertEqual(before, self.snapshot())

    def test_invalid_counts_change_nothing(self):

        before = self.snapshot()

        with self.assertRaises(
            CollectionLifecycleError
        ):
            self.finalize(
                successful=0,
                failed=0,
            )

        self.assertEqual(before, self.snapshot())

    def test_attempt_write_failure_rolls_back_run(self):

        before = self.snapshot()

        with patch.object(
            CollectionExecutionAttempt,
            "save",
            side_effect=DatabaseError(
                "Simulated attempt finalization failure"
            ),
        ):
            with self.assertRaises(DatabaseError):
                self.finalize()

        self.assertEqual(before, self.snapshot())

    def test_run_write_failure_changes_nothing(self):

        before = self.snapshot()

        with patch.object(
            CollectionRun,
            "save",
            side_effect=DatabaseError(
                "Simulated run finalization failure"
            ),
        ):
            with self.assertRaises(DatabaseError):
                self.finalize()

        self.assertEqual(before, self.snapshot())

    def test_outer_transaction_rollback(self):

        before = self.snapshot()

        with transaction.atomic():

            self.finalize()

            self.assert_synchronized("COMPLETED")

            transaction.set_rollback(True)

        self.assertEqual(before, self.snapshot())

    def test_heartbeat_rejected_after_finalization(self):

        self.finalize()

        before = self.snapshot()

        refreshed = refresh_collection_heartbeat(
            collection_run_id=self.run.id,
            execution_token=self.token,
        )

        self.assertFalse(refreshed)

        self.assertEqual(before, self.snapshot())

    def test_execution_metadata_preserved(self):

        before_run, before_attempt = self.snapshot()

        self.finalize()

        after_run, after_attempt = self.snapshot()

        for field in (
            "status",
            "finished_at",
            "error_message",
            "total_documents",
            "successful_documents",
            "failed_documents",
        ):
            before_run.pop(field)
            after_run.pop(field)

        for field in (
            "status",
            "finished_at",
            "error_message",
            "updated_at",
        ):
            before_attempt.pop(field)
            after_attempt.pop(field)

        self.assertEqual(
            before_run,
            after_run,
        )

        self.assertEqual(
            before_attempt,
            after_attempt,
        )

    def test_missing_attempt_rejected(self):

        self.attempt.delete()

        before = CollectionRun.objects.values().get(
            pk=self.run.pk
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            self.finalize()

        self.assertEqual(
            before,
            CollectionRun.objects.values().get(
                pk=self.run.pk
            ),
        )
