from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionDispatch,
)

from collection.services.collection_requests import (
    create_manual_collection_request,
    create_scheduled_collection_request,
)

from collection.services.collection_dispatch_requests import (
    create_collection_dispatch,
    ACTIVE_DISPATCH_STATUSES,
    has_valid_task_identity,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from sources.models import Source


class CollectionDispatchRequestTests(TestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = create_manual_collection_request([
            {
                "source_id": self.source.id,
                "pdf_url": "https://example.com/paper.pdf",
                "title": "Test Newspaper",
            }
        ])

    def create_dispatch_record(self, **kwargs):
        defaults = {
            "collection_run": self.run,
            "celery_task_id": str(uuid4()),
        }
        defaults.update(kwargs)

        return CollectionDispatch.objects.create(
            **defaults
        )

    def test_create_initial_dispatch(self):
        dispatch, created = create_collection_dispatch(
            self.run.id
        )

        self.assertTrue(created)
        self.assertIsNotNone(dispatch)

        self.assertEqual(
            dispatch.status,
            CollectionDispatch.Status.PENDING,
        )

        self.assertEqual(
            dispatch.collection_run_id,
            self.run.id,
        )

    def test_unique_uuid_task_identity(self):
        dispatch, _ = create_collection_dispatch(
            self.run.id
        )

        self.assertEqual(
            UUID(dispatch.celery_task_id).version,
            4,
        )

    def test_initial_publication_metadata(self):
        dispatch, _ = create_collection_dispatch(
            self.run.id
        )

        self.assertEqual(dispatch.attempt_count, 0)
        self.assertEqual(dispatch.max_attempts, 5)
        self.assertEqual(
            dispatch.execution_retry_count,
            0,
        )

        self.assertIsNone(dispatch.next_retry_at)
        self.assertIsNone(dispatch.last_attempt_at)
        self.assertIsNone(dispatch.submitted_at)
        self.assertIsNone(dispatch.consumed_at)

    def test_repeated_creation_reuses_dispatch(self):
        first, first_created = create_collection_dispatch(
            self.run.id
        )

        second, second_created = create_collection_dispatch(
            self.run.id
        )

        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(first.id, second.id)

        self.assertEqual(
            first.celery_task_id,
            second.celery_task_id,
        )

        self.assertEqual(self.run.dispatches.count(), 1)

    def test_all_active_statuses_reused(self):
        for status in ACTIVE_DISPATCH_STATUSES:
            with self.subTest(status=status):

                self.run.dispatches.all().delete()

                existing = self.create_dispatch_record(
                    status=status,
                )

                dispatch, created = (
                    create_collection_dispatch(
                        self.run.id
                    )
                )

                self.assertFalse(created)
                self.assertEqual(
                    dispatch.id,
                    existing.id,
                )

    def test_terminal_dispatches_not_replaced(self):
        for status in (
            CollectionDispatch.Status.EXHAUSTED,
            CollectionDispatch.Status.CANCELLED,
            CollectionDispatch.Status.CONSUMED,
        ):
            with self.subTest(status=status):

                self.run.dispatches.all().delete()

                self.create_dispatch_record(
                    status=status,
                )

                self.assertEqual(
                    create_collection_dispatch(
                        self.run.id
                    ),
                    (None, False),
                )

                self.assertEqual(
                    self.run.dispatches.count(),
                    1,
                )

    def test_nonpending_runs_rejected(self):
        for status in (
            CollectionRun.Status.RUNNING,
            CollectionRun.Status.COMPLETED,
            CollectionRun.Status.FAILED,
            CollectionRun.Status.PARTIAL,
        ):
            with self.subTest(status=status):

                CollectionRun.objects.filter(
                    pk=self.run.pk,
                ).update(status=status)

                self.assertEqual(
                    create_collection_dispatch(
                        self.run.id
                    ),
                    (None, False),
                )

        self.assertFalse(self.run.dispatches.exists())

    def test_legacy_request_rejected(self):
        legacy = CollectionRun.objects.create()

        self.assertEqual(
            create_collection_dispatch(legacy.id),
            (None, False),
        )

        self.assertFalse(legacy.dispatches.exists())

    def test_invalid_payload_rejected(self):
        CollectionRun.objects.filter(
            pk=self.run.pk,
        ).update(request_payload={})

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_unsupported_schema_rejected(self):
        CollectionRun.objects.filter(
            pk=self.run.pk,
        ).update(request_schema_version=99)

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_inactive_source_rejected(self):
        self.source.is_active = False
        self.source.save(update_fields=["is_active"])

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_valid_scheduled_request(self):
        scheduled = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=timezone.localdate(),
        )

        dispatch, created = create_collection_dispatch(
            scheduled.id
        )

        self.assertTrue(created)
        self.assertEqual(
            dispatch.collection_run_id,
            scheduled.id,
        )

    def test_historical_scheduled_request_rejected(self):
        scheduled = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=(
                timezone.localdate() - timedelta(days=1)
            ),
        )

        self.assertEqual(
            create_collection_dispatch(scheduled.id),
            (None, False),
        )

    def test_future_scheduled_request_rejected(self):
        scheduled = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=(
                timezone.localdate() + timedelta(days=1)
            ),
        )

        self.assertEqual(
            create_collection_dispatch(scheduled.id),
            (None, False),
        )

    def test_incorrect_active_generation_rejected(self):
        self.create_dispatch_record(
            execution_retry_count=1,
        )

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_invalid_existing_task_identity_rejected(self):
        self.create_dispatch_record(
            celery_task_id="invalid-task-id",
        )

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_blank_existing_task_identity_rejected(self):
        self.create_dispatch_record(
            celery_task_id="",
        )

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_ambiguous_generation_history_rejected(self):
        self.create_dispatch_record(
            status=CollectionDispatch.Status.CANCELLED,
        )

        self.create_dispatch_record(
            status=CollectionDispatch.Status.PENDING,
        )

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_inconsistent_execution_metadata_rejected(self):
        CollectionRun.objects.filter(
            pk=self.run.pk,
        ).update(heartbeat_at=timezone.now())

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_previously_claimed_run_rejected(self):
        _, claimed = claim_collection_run(self.run.id)
        self.assertTrue(claimed)

        CollectionRun.objects.filter(
            pk=self.run.pk,
        ).update(status=CollectionRun.Status.PENDING)

        self.assertEqual(
            create_collection_dispatch(self.run.id),
            (None, False),
        )

    def test_replacement_dispatch_uses_new_task_identity(self):
        with patch(
            "collection.services."
            "collection_dispatch_requests."
            "get_collection_retry_state",
            return_value={
                "allowed": True,
                "retry_count": 1,
                "max_retries": 3,
                "previous_attempt_id": 1,
                "reason": "retry_available",
            },
        ):
            replacement, created = create_collection_dispatch(self.run.id)

        self.assertTrue(created)
        self.assertEqual(replacement.execution_retry_count, 1)
        self.assertTrue(has_valid_task_identity(replacement.celery_task_id))

    def test_outer_transaction_rollback(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():

                dispatch, created = (
                    create_collection_dispatch(
                        self.run.id
                    )
                )

                self.assertTrue(created)
                self.assertIsNotNone(dispatch)

                raise RuntimeError("Simulated rollback")

        self.assertFalse(self.run.dispatches.exists())

    def test_collection_run_remains_unchanged(self):
        before = CollectionRun.objects.filter(
            pk=self.run.pk,
        ).values().get()

        create_collection_dispatch(self.run.id)

        after = CollectionRun.objects.filter(
            pk=self.run.pk,
        ).values().get()

        self.assertEqual(before, after)

    def test_no_execution_attempt_created(self):
        create_collection_dispatch(self.run.id)

        self.assertFalse(
            self.run.execution_attempts.exists()
        )

    def test_no_celery_publication(self):
        with patch(
            "celery.app.task.Task.apply_async"
        ) as publish:

            dispatch, created = (
                create_collection_dispatch(self.run.id)
            )

            self.assertTrue(created)
            self.assertIsNotNone(dispatch)
            publish.assert_not_called()

    def test_missing_collection_run(self):
        with self.assertRaises(
            CollectionRun.DoesNotExist
        ):
            create_collection_dispatch(99999999)

    def test_task_identity_validation(self):
        self.assertTrue(
            has_valid_task_identity(str(uuid4()))
        )

        for value in (
            "",
            None,
            123,
            "invalid",
            str(uuid4()).upper(),
        ):
            with self.subTest(value=value):
                self.assertFalse(
                    has_valid_task_identity(value)
                )
