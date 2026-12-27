from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)


class CollectionExecutionAttemptModelTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

    def create_attempt(self, **overrides):

        values = {
            "collection_run": self.run,
            "execution_token": uuid4(),
            "started_at": timezone.now(),
        }

        values.update(overrides)

        return CollectionExecutionAttempt.objects.create(
            **values
        )

    def test_default_values(self):

        attempt = self.create_attempt()

        self.assertEqual(attempt.retry_count, 0)
        self.assertEqual(attempt.max_retries, 3)
        self.assertEqual(
            attempt.status,
            CollectionExecutionAttempt.Status.RUNNING,
        )
        self.assertFalse(attempt.heartbeat_enabled)
        self.assertIsNone(attempt.finished_at)
        self.assertIsNone(attempt.ownership_revoked_at)

    def test_collection_relationship(self):

        attempt = self.create_attempt()

        self.assertEqual(
            self.run.execution_attempts.get(),
            attempt,
        )

    def test_execution_token_unique(self):

        attempt = self.create_attempt(
            status="FAILED",
        )

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.create_attempt(
                    retry_count=1,
                    execution_token=attempt.execution_token,
                )

    def test_duplicate_retry_number_rejected(self):

        self.create_attempt(status="FAILED")

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.create_attempt(retry_count=0)

    def test_second_running_attempt_rejected(self):

        self.create_attempt()

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.create_attempt(retry_count=1)

    def test_retry_after_abandoned_attempt(self):

        previous = self.create_attempt(
            status="ABANDONED",
            ownership_revoked_at=timezone.now(),
            finished_at=timezone.now(),
        )

        replacement = self.create_attempt(
            retry_count=1,
        )

        self.assertNotEqual(
            previous.execution_token,
            replacement.execution_token,
        )

        self.assertEqual(
            self.run.execution_attempts.count(),
            2,
        )

    def test_retry_limit_boundary(self):

        attempt = self.create_attempt(
            retry_count=3,
            max_retries=3,
        )

        self.assertEqual(attempt.retry_count, 3)

    def test_retry_limit_exceeded(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.create_attempt(
                    retry_count=4,
                    max_retries=3,
                )

    def test_zero_retries_allowed(self):

        attempt = self.create_attempt(
            retry_count=0,
            max_retries=0,
        )

        self.assertEqual(attempt.max_retries, 0)

    def test_negative_retry_rejected(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.create_attempt(retry_count=-1)

    def test_independent_collection_attempts(self):

        other_run = CollectionRun.objects.create()

        self.create_attempt()

        self.create_attempt(
            collection_run=other_run,
        )

        self.assertEqual(
            CollectionExecutionAttempt.objects.filter(
                status="RUNNING",
            ).count(),
            2,
        )

    def test_attempt_ordering(self):

        self.create_attempt(
            retry_count=1,
            status="FAILED",
        )

        self.create_attempt(
            retry_count=0,
            status="ABANDONED",
        )

        self.assertEqual(
            list(
                self.run.execution_attempts.values_list(
                    "retry_count",
                    flat=True,
                )
            ),
            [0, 1],
        )

    def test_string_representation(self):

        attempt = self.create_attempt()

        self.assertEqual(
            str(attempt),
            f"Collection {self.run.id} - Attempt 1 - RUNNING",
        )

    def test_cascade_delete(self):

        self.create_attempt()

        self.run.delete()

        self.assertEqual(
            CollectionExecutionAttempt.objects.count(),
            0,
        )
