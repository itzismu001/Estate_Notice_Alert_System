from collection.test_execution_attempt_helpers import simulate_replacement_attempt

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError, transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_heartbeat import (
    DEFAULT_HEARTBEAT_INTERVAL,
    refresh_collection_heartbeat,
)


class CollectionHeartbeatTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id,
            worker_hostname="collection-worker@test",
            celery_task_id="collection-task-123",
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

        self.old_heartbeat = (
            timezone.now()
            - timedelta(minutes=10)
        )

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            heartbeat_at=self.old_heartbeat
        )

        self.run.refresh_from_db()

    def refresh(self, token):

        return refresh_collection_heartbeat(
            collection_run_id=self.run.id,
            execution_token=token,
        )

    def assert_heartbeat_unchanged(self):

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            self.old_heartbeat,
        )

    def test_default_heartbeat_interval(self):

        self.assertEqual(
            DEFAULT_HEARTBEAT_INTERVAL,
            30,
        )

    def test_valid_owner_refreshes_heartbeat(self):

        before = timezone.now()

        result = self.refresh(self.token)

        after = timezone.now()

        self.assertTrue(result)

        self.run.refresh_from_db()

        self.assertGreaterEqual(
            self.run.heartbeat_at,
            before,
        )

        self.assertLessEqual(
            self.run.heartbeat_at,
            after,
        )

        self.assertGreater(
            self.run.heartbeat_at,
            self.old_heartbeat,
        )

    def test_incorrect_token_rejected(self):

        result = self.refresh(uuid4())

        self.assertFalse(result)

        self.assert_heartbeat_unchanged()

    def test_missing_token_rejected(self):

        result = self.refresh(None)

        self.assertFalse(result)

        self.assert_heartbeat_unchanged()

    def test_invalid_token_type_rejected(self):

        result = self.refresh(str(self.token))

        self.assertFalse(result)

        self.assert_heartbeat_unchanged()

    def test_revoked_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            ownership_revoked_at=timezone.now()
        )

        result = self.refresh(self.token)

        self.assertFalse(result)

        self.assert_heartbeat_unchanged()

    def test_replaced_owner_rejected(self):

        new_token = uuid4()

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            execution_token=new_token
        )

        result = self.refresh(self.token)

        self.assertFalse(result)

        self.assert_heartbeat_unchanged()

    def test_replacement_owner_can_refresh(self):

        new_token = uuid4()

        simulate_replacement_attempt(
            self.run.id,
            new_token,
        )

        result = self.refresh(new_token)

        self.assertTrue(result)

        self.run.refresh_from_db()

        self.assertGreater(
            self.run.heartbeat_at,
            self.old_heartbeat,
        )

    def test_non_running_collection_rejected(self):

        for status in (
            CollectionRun.Status.PENDING,
            CollectionRun.Status.COMPLETED,
            CollectionRun.Status.FAILED,
            CollectionRun.Status.PARTIAL,
        ):

            with self.subTest(status=status):

                CollectionRun.objects.filter(
                    pk=self.run.id
                ).update(status=status)

                result = self.refresh(self.token)

                self.assertFalse(result)

                self.assert_heartbeat_unchanged()

    def test_deleted_collection_rejected(self):

        run_id = self.run.id

        self.run.delete()

        result = refresh_collection_heartbeat(
            collection_run_id=run_id,
            execution_token=self.token,
        )

        self.assertFalse(result)

    def test_heartbeat_preserves_other_metadata(self):

        before = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        result = self.refresh(self.token)

        self.assertTrue(result)

        after = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        before.pop("heartbeat_at")
        after.pop("heartbeat_at")

        self.assertEqual(before, after)

    def test_database_failure_is_propagated(self):

        with patch(
            "collection.services.collection_heartbeat."
            "lock_collection_execution_owner",
            side_effect=OperationalError(
                "Simulated database failure"
            ),
        ):

            with self.assertRaises(OperationalError):

                self.refresh(self.token)

        self.assert_heartbeat_unchanged()

    def test_failed_heartbeat_save_rolls_back(self):

        with patch.object(
            CollectionRun,
            "save",
            side_effect=OperationalError(
                "Simulated heartbeat save failure"
            ),
        ):

            with self.assertRaises(OperationalError):

                self.refresh(self.token)

        self.assert_heartbeat_unchanged()

    def test_heartbeat_respects_outer_transaction(self):

        with transaction.atomic():

            result = self.refresh(self.token)

            self.assertTrue(result)

            self.run.refresh_from_db()

            self.assertGreater(
                self.run.heartbeat_at,
                self.old_heartbeat,
            )

            transaction.set_rollback(True)

        self.assert_heartbeat_unchanged()

    def test_repeated_heartbeat_updates(self):

        first_time = timezone.now()

        second_time = (
            first_time
            + timedelta(seconds=30)
        )

        with patch(
            "collection.services.collection_heartbeat."
            "timezone.now",
            return_value=first_time,
        ):

            self.assertTrue(
                self.refresh(self.token)
            )

        with patch(
            "collection.services.collection_heartbeat."
            "timezone.now",
            return_value=second_time,
        ):

            self.assertTrue(
                self.refresh(self.token)
            )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.heartbeat_at,
            second_time,
        )
