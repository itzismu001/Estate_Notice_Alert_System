from datetime import timedelta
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
)

from collection.services.collection_heartbeat import (
    refresh_collection_heartbeat,
)


class AttemptHeartbeatSynchronizationTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token
        self.attempt = self.run.execution_attempts.get()

        old_time = timezone.now() - timedelta(minutes=2)

        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(heartbeat_at=old_time)

        CollectionExecutionAttempt.objects.filter(
            pk=self.attempt.pk
        ).update(heartbeat_at=old_time)

        self.run.refresh_from_db()
        self.attempt.refresh_from_db()

    def refresh(self, token=None):

        return refresh_collection_heartbeat(
            collection_run_id=self.run.id,
            execution_token=(
                self.token if token is None else token
            ),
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

    def assert_synchronized(self):

        self.run.refresh_from_db()
        self.attempt.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            self.attempt.heartbeat_at,
        )

    def test_both_heartbeats_updated(self):

        previous = self.run.heartbeat_at

        self.assertTrue(self.refresh())
        self.assert_synchronized()

        self.assertGreater(
            self.run.heartbeat_at,
            previous,
        )

    def test_exact_timestamp_synchronization(self):

        now = timezone.now()

        with patch(
            "collection.services.collection_heartbeat."
            "timezone.now",
            return_value=now,
        ):
            self.assertTrue(self.refresh())

        self.assert_synchronized()

        self.assertEqual(
            self.attempt.heartbeat_at,
            now,
        )

    def test_repeated_heartbeats(self):

        for _ in range(5):
            self.assertTrue(self.refresh())
            self.assert_synchronized()

    def test_invalid_token_changes_nothing(self):

        before = self.snapshot()

        self.assertFalse(self.refresh(uuid4()))

        self.assertEqual(before, self.snapshot())

    def test_revoked_attempt_changes_nothing(self):

        self.attempt.ownership_revoked_at = timezone.now()

        self.attempt.save(
            update_fields=["ownership_revoked_at"]
        )

        before = self.snapshot()

        self.assertFalse(self.refresh())

        self.assertEqual(before, self.snapshot())

    def test_revoked_run_changes_nothing(self):

        self.run.ownership_revoked_at = timezone.now()

        self.run.save(
            update_fields=["ownership_revoked_at"]
        )

        before = self.snapshot()

        self.assertFalse(self.refresh())

        self.assertEqual(before, self.snapshot())

    def test_abandoned_attempt_changes_nothing(self):

        self.attempt.status = (
            CollectionExecutionAttempt.Status.ABANDONED
        )

        self.attempt.save(update_fields=["status"])

        before = self.snapshot()

        self.assertFalse(self.refresh())

        self.assertEqual(before, self.snapshot())

    def test_completed_attempt_changes_nothing(self):

        self.attempt.status = (
            CollectionExecutionAttempt.Status.COMPLETED
        )

        self.attempt.save(update_fields=["status"])

        before = self.snapshot()

        self.assertFalse(self.refresh())

        self.assertEqual(before, self.snapshot())

    def test_missing_attempt_rejected(self):

        self.attempt.delete()

        previous = self.run.heartbeat_at

        self.assertFalse(self.refresh())

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            previous,
        )

    def test_attempt_write_failure_rolls_back_run(self):

        before = self.snapshot()

        with patch.object(
            CollectionExecutionAttempt,
            "save",
            side_effect=DatabaseError(
                "Simulated attempt heartbeat failure"
            ),
        ):
            with self.assertRaises(DatabaseError):
                self.refresh()

        self.assertEqual(before, self.snapshot())

    def test_run_write_failure_changes_nothing(self):

        before = self.snapshot()

        with patch.object(
            CollectionRun,
            "save",
            side_effect=DatabaseError(
                "Simulated run heartbeat failure"
            ),
        ):
            with self.assertRaises(DatabaseError):
                self.refresh()

        self.assertEqual(before, self.snapshot())

    def test_outer_transaction_rollback(self):

        before = self.snapshot()

        with transaction.atomic():

            self.assertTrue(self.refresh())

            self.assert_synchronized()

            transaction.set_rollback(True)

        self.assertEqual(before, self.snapshot())

    def test_other_metadata_preserved(self):

        before_run, before_attempt = self.snapshot()

        self.assertTrue(self.refresh())

        after_run, after_attempt = self.snapshot()

        before_run.pop("heartbeat_at")
        after_run.pop("heartbeat_at")

        before_attempt.pop("heartbeat_at")
        after_attempt.pop("heartbeat_at")

        before_attempt.pop("updated_at")
        after_attempt.pop("updated_at")

        self.assertEqual(before_run, after_run)

        self.assertEqual(
            before_attempt,
            after_attempt,
        )
