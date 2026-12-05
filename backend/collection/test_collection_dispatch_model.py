from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun, CollectionDispatch


class CollectionDispatchModelTests(TestCase):

    ACTIVE_STATUSES = [
        CollectionDispatch.Status.PENDING,
        CollectionDispatch.Status.SUBMITTING,
        CollectionDispatch.Status.SUBMITTED,
        CollectionDispatch.Status.RETRY_WAIT,
    ]

    TERMINAL_STATUSES = [
        CollectionDispatch.Status.CONSUMED,
        CollectionDispatch.Status.EXHAUSTED,
        CollectionDispatch.Status.CANCELLED,
    ]

    def setUp(self):
        self.run = CollectionRun.objects.create()

    def create_dispatch(self, **kwargs):
        defaults = {
            "collection_run": self.run,
            "celery_task_id": str(uuid4()),
        }
        defaults.update(kwargs)
        return CollectionDispatch.objects.create(**defaults)

    def test_default_status(self):
        dispatch = self.create_dispatch()

        self.assertEqual(
            dispatch.status,
            CollectionDispatch.Status.PENDING,
        )

    def test_default_publication_attempt_count(self):
        dispatch = self.create_dispatch()
        self.assertEqual(dispatch.attempt_count, 0)

    def test_default_max_attempts(self):
        dispatch = self.create_dispatch()
        self.assertEqual(dispatch.max_attempts, 5)

    def test_default_execution_retry_count(self):
        dispatch = self.create_dispatch()
        self.assertEqual(dispatch.execution_retry_count, 0)

    def test_default_optional_timestamps(self):
        dispatch = self.create_dispatch()

        self.assertIsNone(dispatch.next_retry_at)
        self.assertIsNone(dispatch.last_attempt_at)
        self.assertIsNone(dispatch.submitted_at)
        self.assertIsNone(dispatch.consumed_at)

    def test_default_error_message(self):
        dispatch = self.create_dispatch()
        self.assertEqual(dispatch.error_message, "")

    def test_duplicate_task_id_rejected(self):
        first = self.create_dispatch()
        other_run = CollectionRun.objects.create()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch(
                    collection_run=other_run,
                    celery_task_id=first.celery_task_id,
                )

    def test_duplicate_active_dispatch_rejected(self):
        self.create_dispatch()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch()

    def test_all_active_status_combinations_rejected(self):
        for first_status in self.ACTIVE_STATUSES:
            for second_status in self.ACTIVE_STATUSES:
                with self.subTest(
                    first=first_status,
                    second=second_status,
                ):
                    run = CollectionRun.objects.create()

                    self.create_dispatch(
                        collection_run=run,
                        status=first_status,
                    )

                    with self.assertRaises(IntegrityError):
                        with transaction.atomic():
                            self.create_dispatch(
                                collection_run=run,
                                status=second_status,
                            )

    def test_different_runs_can_have_active_dispatches(self):
        first = self.create_dispatch()
        other_run = CollectionRun.objects.create()

        second = self.create_dispatch(
            collection_run=other_run,
        )

        self.assertNotEqual(
            first.collection_run_id,
            second.collection_run_id,
        )

    def test_terminal_dispatch_allows_new_active_dispatch(self):
        for status in self.TERMINAL_STATUSES:
            with self.subTest(status=status):
                run = CollectionRun.objects.create()

                self.create_dispatch(
                    collection_run=run,
                    status=status,
                )

                new_dispatch = self.create_dispatch(
                    collection_run=run,
                )

                self.assertEqual(
                    new_dispatch.status,
                    CollectionDispatch.Status.PENDING,
                )

    def test_multiple_terminal_dispatches_allowed(self):
        for status in self.TERMINAL_STATUSES:
            self.create_dispatch(status=status)

        self.assertEqual(self.run.dispatches.count(), 3)

    def test_zero_max_attempts_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch(max_attempts=0)

    def test_negative_max_attempts_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch(max_attempts=-1)

    def test_negative_attempt_count_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch(attempt_count=-1)

    def test_negative_execution_retry_count_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch(
                    execution_retry_count=-1,
                )

    def test_attempt_count_above_limit_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_dispatch(
                    attempt_count=6,
                    max_attempts=5,
                )

    def test_attempt_count_equal_to_limit_allowed(self):
        dispatch = self.create_dispatch(
            attempt_count=5,
            max_attempts=5,
        )

        self.assertEqual(dispatch.attempt_count, 5)

    def test_invalid_attempt_update_rejected(self):
        dispatch = self.create_dispatch()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CollectionDispatch.objects.filter(
                    pk=dispatch.pk,
                ).update(attempt_count=6)

        dispatch.refresh_from_db()
        self.assertEqual(dispatch.attempt_count, 0)

    def test_terminal_to_active_conflict_rejected(self):
        terminal = self.create_dispatch(
            status=CollectionDispatch.Status.CONSUMED,
        )

        self.create_dispatch()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CollectionDispatch.objects.filter(
                    pk=terminal.pk,
                ).update(
                    status=CollectionDispatch.Status.PENDING,
                )

        terminal.refresh_from_db()

        self.assertEqual(
            terminal.status,
            CollectionDispatch.Status.CONSUMED,
        )

    def test_execution_retry_generation_persisted(self):
        dispatch = self.create_dispatch(
            execution_retry_count=2,
        )

        dispatch.refresh_from_db()

        self.assertEqual(
            dispatch.execution_retry_count,
            2,
        )

    def test_retry_timestamp_persisted(self):
        now = timezone.now()

        dispatch = self.create_dispatch(
            status=CollectionDispatch.Status.RETRY_WAIT,
            next_retry_at=now,
        )

        dispatch.refresh_from_db()
        self.assertEqual(dispatch.next_retry_at, now)

    def test_collection_run_reverse_relationship(self):
        dispatch = self.create_dispatch()

        self.assertEqual(
            self.run.dispatches.get(),
            dispatch,
        )

    def test_collection_deletion_cascades(self):
        dispatch = self.create_dispatch()
        dispatch_id = dispatch.pk

        self.run.delete()

        self.assertFalse(
            CollectionDispatch.objects.filter(
                pk=dispatch_id,
            ).exists()
        )

    def test_dispatch_string_representation(self):
        dispatch = self.create_dispatch()

        self.assertEqual(
            str(dispatch),
            (
                f"Dispatch {dispatch.id} - "
                f"Collection {self.run.id} - PENDING"
            ),
        )
