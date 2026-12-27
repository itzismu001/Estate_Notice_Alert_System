from collection.test_execution_attempt_helpers import simulate_replacement_attempt

from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    CollectionLifecycleError,
    claim_collection_run,
    finalize_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)


class CollectionFinalizationOwnershipTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id,
            worker_hostname="worker@test",
            celery_task_id="test-task",
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

    def finalize(self, **overrides):

        arguments = {
            "execution_token": self.token,
            "successful": 1,
            "failed": 0,
        }

        arguments.update(overrides)

        return finalize_collection_run(
            self.run.id,
            **arguments,
        )

    def assert_rejected_without_changes(
        self, **overrides
    ):

        before = CollectionRun.objects.filter(
            pk=self.run.id
        ).values().get()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.finalize(**overrides)

        after = CollectionRun.objects.filter(
            pk=self.run.id
        ).values().get()

        self.assertEqual(before, after)

    def test_valid_owner_completes_collection(self):

        result = self.finalize()

        self.assertEqual(result.status, "COMPLETED")
        self.assertEqual(result.total_documents, 1)
        self.assertEqual(result.successful_documents, 1)
        self.assertEqual(result.failed_documents, 0)
        self.assertIsNotNone(result.finished_at)

    def test_valid_owner_can_record_failure(self):

        result = self.finalize(
            successful=0,
            failed=2,
            error_message="Download failed",
        )

        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.total_documents, 2)
        self.assertEqual(result.failed_documents, 2)
        self.assertEqual(
            result.error_message,
            "Download failed",
        )

    def test_valid_owner_can_record_partial_result(self):

        result = self.finalize(
            successful=2,
            failed=1,
        )

        self.assertEqual(result.status, "PARTIAL")
        self.assertEqual(result.total_documents, 3)

    def test_omitted_token_rejected(self):

        with self.assertRaises(TypeError):

            finalize_collection_run(
                self.run.id,
                successful=1,
                failed=0,
            )

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "RUNNING")

    def test_missing_token_rejected(self):

        self.assert_rejected_without_changes(
            execution_token=None
        )

    def test_incorrect_token_rejected(self):

        self.assert_rejected_without_changes(
            execution_token=uuid4()
        )

    def test_string_token_rejected(self):

        self.assert_rejected_without_changes(
            execution_token=str(self.token)
        )

    def test_revoked_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            ownership_revoked_at=timezone.now()
        )

        self.assert_rejected_without_changes()

    def test_replaced_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            execution_token=uuid4()
        )

        self.assert_rejected_without_changes()

    def test_replacement_owner_can_finalize(self):

        replacement_token = uuid4()

        simulate_replacement_attempt(
            self.run.id,
            replacement_token,
        )

        self.assert_rejected_without_changes()

        result = self.finalize(
            execution_token=replacement_token
        )

        self.assertEqual(result.status, "COMPLETED")

    def test_duplicate_finalization_rejected(self):

        self.finalize()

        self.assert_rejected_without_changes(
            successful=99
        )

    def test_nonrunning_statuses_rejected(self):

        for status in [
            "PENDING",
            "COMPLETED",
            "FAILED",
            "PARTIAL",
        ]:

            with self.subTest(status=status):

                CollectionRun.objects.filter(
                    pk=self.run.id
                ).update(status=status)

                self.assert_rejected_without_changes()

    def test_untracked_running_collection_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(execution_token=None)

        self.assert_rejected_without_changes()

    def test_invalid_counts_do_not_change_state(self):

        with self.assertRaises(
            CollectionLifecycleError
        ):

            self.finalize(
                successful=-1
            )

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "RUNNING")
        self.assertIsNone(self.run.finished_at)

    def test_execution_metadata_preserved(self):

        result = self.finalize()

        self.assertEqual(
            result.execution_token,
            self.token,
        )

        self.assertEqual(
            result.execution_started_at,
            self.run.execution_started_at,
        )

        self.assertEqual(
            result.heartbeat_at,
            self.run.heartbeat_at,
        )

        self.assertEqual(
            result.worker_hostname,
            "worker@test",
        )

        self.assertEqual(
            result.celery_task_id,
            "test-task",
        )

    def test_database_failure_rolls_back(self):

        original_save = CollectionRun.save

        def save_then_fail(instance, *args, **kwargs):

            original_save(instance, *args, **kwargs)

            raise DatabaseError(
                "Simulated database failure"
            )

        with patch.object(
            CollectionRun,
            "save",
            save_then_fail,
        ):

            with self.assertRaises(DatabaseError):

                self.finalize()

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "RUNNING")
        self.assertEqual(self.run.total_documents, 0)
        self.assertIsNone(self.run.finished_at)

    def test_outer_transaction_rollback(self):

        with self.assertRaises(RuntimeError):

            with transaction.atomic():

                self.finalize()

                raise RuntimeError(
                    "Rollback outer transaction"
                )

        self.run.refresh_from_db()

        self.assertEqual(self.run.status, "RUNNING")
        self.assertIsNone(self.run.finished_at)
