from uuid import uuid4

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
    lock_collection_execution_owner,
)

from collection.services.registration_ownership import (
    lock_registration_owner,
)


class DualRecordOwnershipTests(TestCase):

    def setUp(self):
        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

        self.attempt = self.run.execution_attempts.get()

    def validate(self, token=None):
        with transaction.atomic():
            return lock_collection_execution_owner(
                collection_run_id=self.run.id,
                execution_token=(
                    self.token if token is None else token
                ),
            )

    def assert_rejected(self, token=None):
        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            self.validate(token)

    def test_valid_dual_record_owner(self):
        result = self.validate()
        self.assertEqual(result.pk, self.run.pk)

    def test_missing_attempt_rejected(self):
        self.attempt.delete()
        self.assert_rejected()

    def test_attempt_token_mismatch_rejected(self):
        self.attempt.execution_token = uuid4()
        self.attempt.save(
            update_fields=["execution_token"]
        )
        self.assert_rejected()

    def test_run_token_mismatch_rejected(self):
        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(execution_token=uuid4())

        self.assert_rejected()

    def test_completed_attempt_rejected(self):
        self.attempt.status = (
            CollectionExecutionAttempt.Status.COMPLETED
        )
        self.attempt.save(update_fields=["status"])
        self.assert_rejected()

    def test_failed_attempt_rejected(self):
        self.attempt.status = (
            CollectionExecutionAttempt.Status.FAILED
        )
        self.attempt.save(update_fields=["status"])
        self.assert_rejected()

    def test_partial_attempt_rejected(self):
        self.attempt.status = (
            CollectionExecutionAttempt.Status.PARTIAL
        )
        self.attempt.save(update_fields=["status"])
        self.assert_rejected()

    def test_abandoned_attempt_rejected(self):
        self.attempt.status = (
            CollectionExecutionAttempt.Status.ABANDONED
        )
        self.attempt.save(update_fields=["status"])
        self.assert_rejected()

    def test_revoked_attempt_rejected(self):
        self.attempt.ownership_revoked_at = timezone.now()

        self.attempt.save(
            update_fields=["ownership_revoked_at"]
        )

        self.assert_rejected()

    def test_finished_attempt_rejected(self):
        self.attempt.finished_at = timezone.now()

        self.attempt.save(
            update_fields=["finished_at"]
        )

        self.assert_rejected()

    def test_finished_run_rejected(self):
        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(finished_at=timezone.now())

        self.assert_rejected()

    def test_revoked_run_rejected(self):
        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(ownership_revoked_at=timezone.now())

        self.assert_rejected()

    def test_attempt_belonging_to_another_run_rejected(self):
        another_run = CollectionRun.objects.create()

        self.attempt.collection_run = another_run

        self.attempt.save(
            update_fields=["collection_run"]
        )

        self.assert_rejected()

    def test_invalid_token_rejected(self):
        self.assert_rejected(uuid4())

    def test_validation_does_not_modify_records(self):
        run_before = CollectionRun.objects.filter(
            pk=self.run.pk
        ).values().get()

        attempt_before = (
            CollectionExecutionAttempt.objects.filter(
                pk=self.attempt.pk
            ).values().get()
        )

        self.validate()

        self.assertEqual(
            run_before,
            CollectionRun.objects.filter(
                pk=self.run.pk
            ).values().get(),
        )

        self.assertEqual(
            attempt_before,
            CollectionExecutionAttempt.objects.filter(
                pk=self.attempt.pk
            ).values().get(),
        )

    def test_legacy_registration_with_history_rejected(self):
        legacy_run = CollectionRun.objects.create()

        CollectionExecutionAttempt.objects.create(
            collection_run=legacy_run,
            execution_token=uuid4(),
            status=(
                CollectionExecutionAttempt.Status.ABANDONED
            ),
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):
            with transaction.atomic():
                lock_registration_owner(
                    collection_run_id=legacy_run.pk,
                    execution_token=None,
                )

    def test_unclaimed_legacy_registration_allowed(self):
        legacy_run = CollectionRun.objects.create()

        with transaction.atomic():
            result = lock_registration_owner(
                collection_run_id=legacy_run.pk,
                execution_token=None,
            )

        self.assertEqual(result.pk, legacy_run.pk)
