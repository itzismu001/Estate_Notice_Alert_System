from collection.test_execution_attempt_helpers import simulate_replacement_attempt

from uuid import uuid4

from django.db import transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)


class CollectionExecutionOwnershipTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id,
            worker_hostname="worker@test",
            celery_task_id="task-123",
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

    def validate(self, token):

        with transaction.atomic():

            return lock_collection_execution_owner(
                collection_run_id=self.run.id,
                execution_token=token,
            )

    def test_valid_execution_owner(self):

        result = self.validate(self.token)

        self.assertEqual(
            result.id,
            self.run.id,
        )

        self.assertEqual(
            result.execution_token,
            self.token,
        )

    def test_missing_execution_token_rejected(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.validate(None)

    def test_invalid_token_type_rejected(self):

        for token in (
            "",
            str(self.token),
            123,
            True,
        ):

            with self.subTest(token=token):

                with self.assertRaises(
                    CollectionExecutionOwnershipLost
                ):

                    self.validate(token)

    def test_incorrect_execution_token_rejected(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.validate(uuid4())

    def test_missing_collection_run_rejected(self):

        run_id = self.run.id

        self.run.delete()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            with transaction.atomic():

                lock_collection_execution_owner(
                    collection_run_id=run_id,
                    execution_token=self.token,
                )

    def test_non_running_status_rejected(self):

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

                with self.assertRaises(
                    CollectionExecutionOwnershipLost
                ):

                    self.validate(self.token)

    def test_revoked_execution_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            ownership_revoked_at=timezone.now()
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.validate(self.token)

    def test_replaced_execution_token_rejected(self):

        new_token = uuid4()

        simulate_replacement_attempt(
            self.run.id,
            new_token,
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.validate(self.token)

        result = self.validate(new_token)

        self.assertEqual(
            result.execution_token,
            new_token,
        )

    def test_untracked_running_execution_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            execution_token=None
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.validate(self.token)

    def test_validation_does_not_modify_metadata(self):

        before = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        self.validate(self.token)

        after = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        self.assertEqual(before, after)

    def test_stale_heartbeat_does_not_revoke_ownership(self):

        from datetime import timedelta

        old_heartbeat = (
            timezone.now()
            - timedelta(hours=1)
        )

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            heartbeat_at=old_heartbeat
        )

        result = self.validate(self.token)

        self.assertEqual(
            result.heartbeat_at,
            old_heartbeat,
        )

    def test_protected_write_with_valid_owner(self):

        with transaction.atomic():

            run = lock_collection_execution_owner(
                collection_run_id=self.run.id,
                execution_token=self.token,
            )

            run.error_message = "Protected update"

            run.save(
                update_fields=["error_message"]
            )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.error_message,
            "Protected update",
        )

    def test_invalid_owner_cannot_perform_protected_write(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            with transaction.atomic():

                run = lock_collection_execution_owner(
                    collection_run_id=self.run.id,
                    execution_token=uuid4(),
                )

                run.error_message = "Unauthorized update"

                run.save(
                    update_fields=["error_message"]
                )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.error_message,
            "",
        )


class CollectionOwnershipTransactionTests(
    TransactionTestCase
):

    def test_validation_requires_atomic_transaction(self):

        run = CollectionRun.objects.create()

        run, claimed = claim_collection_run(
            run.id
        )

        self.assertTrue(claimed)

        self.assertFalse(
            transaction.get_connection().in_atomic_block
        )

        with self.assertRaises(RuntimeError):

            lock_collection_execution_owner(
                collection_run_id=run.id,
                execution_token=run.execution_token,
            )
