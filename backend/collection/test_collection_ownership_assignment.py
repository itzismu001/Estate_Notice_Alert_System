from uuid import UUID, uuid4

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)


class CollectionOwnershipAssignmentTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

    def test_claim_assigns_execution_token(self):

        run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.assertIsInstance(
            run.execution_token,
            UUID,
        )

        self.assertEqual(
            run.status,
            CollectionRun.Status.RUNNING,
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.execution_token,
            run.execution_token,
        )

    def test_claim_initializes_heartbeat(self):

        before = timezone.now()

        run, claimed = claim_collection_run(
            self.run.id
        )

        after = timezone.now()

        self.assertTrue(claimed)

        self.assertGreaterEqual(
            run.heartbeat_at,
            before,
        )

        self.assertLessEqual(
            run.heartbeat_at,
            after,
        )

        self.assertEqual(
            run.heartbeat_at,
            run.execution_started_at,
        )

    def test_claim_records_worker_identity(self):

        run, claimed = claim_collection_run(
            self.run.id,
            worker_hostname="collection-worker@test",
            celery_task_id="collection-task-123",
        )

        self.assertTrue(claimed)

        run.refresh_from_db()

        self.assertEqual(
            run.worker_hostname,
            "collection-worker@test",
        )

        self.assertEqual(
            run.celery_task_id,
            "collection-task-123",
        )

    def test_claim_without_worker_identity(self):

        run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.assertEqual(run.worker_hostname, "")
        self.assertEqual(run.celery_task_id, "")

        self.assertIsNotNone(
            run.execution_token
        )

    def test_duplicate_claim_preserves_token(self):

        first, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            self.run.id
        )

        self.assertFalse(claimed)

        self.assertEqual(
            first.execution_token,
            second.execution_token,
        )

    def test_duplicate_claim_preserves_heartbeat(self):

        first, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            self.run.id
        )

        self.assertFalse(claimed)

        self.assertEqual(
            first.heartbeat_at,
            second.heartbeat_at,
        )

        self.assertEqual(
            first.execution_started_at,
            second.execution_started_at,
        )

    def test_duplicate_claim_preserves_worker_identity(self):

        first, claimed = claim_collection_run(
            self.run.id,
            worker_hostname="worker-a",
            celery_task_id="task-a",
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            self.run.id,
            worker_hostname="worker-b",
            celery_task_id="task-b",
        )

        self.assertFalse(claimed)

        self.assertEqual(
            second.worker_hostname,
            "worker-a",
        )

        self.assertEqual(
            second.celery_task_id,
            "task-a",
        )

    def test_distinct_runs_receive_distinct_tokens(self):

        another = CollectionRun.objects.create()

        first, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            another.id
        )

        self.assertTrue(claimed)

        self.assertNotEqual(
            first.execution_token,
            second.execution_token,
        )

    def test_terminal_runs_cannot_be_claimed(self):

        for status in (
            CollectionRun.Status.COMPLETED,
            CollectionRun.Status.FAILED,
            CollectionRun.Status.PARTIAL,
        ):

            with self.subTest(status=status):

                original = CollectionRun.objects.create(
                    status=status,
                    execution_token=uuid4(),
                    heartbeat_at=timezone.now(),
                )

                result, claimed = claim_collection_run(
                    original.id
                )

                self.assertFalse(claimed)

                self.assertEqual(
                    result.execution_token,
                    original.execution_token,
                )

                self.assertEqual(
                    result.heartbeat_at,
                    original.heartbeat_at,
                )

    def test_claim_rejects_previous_revocation(self):

        revoked_at = timezone.now()
        self.run.ownership_revoked_at = revoked_at
        self.run.save(update_fields=["ownership_revoked_at"])

        before = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        run, claimed = claim_collection_run(self.run.id)

        self.assertFalse(claimed)
        self.assertEqual(run.status, "PENDING")
        self.assertEqual(run.ownership_revoked_at, revoked_at)
        self.assertFalse(run.execution_attempts.exists())

        self.assertEqual(
            before,
            CollectionRun.objects.values().get(pk=self.run.id),
        )

    def test_claim_rejects_previous_execution_token(self):

        old_token = uuid4()
        self.run.execution_token = old_token
        self.run.save(update_fields=["execution_token"])

        before = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        run, claimed = claim_collection_run(self.run.id)

        self.assertFalse(claimed)
        self.assertEqual(run.status, "PENDING")
        self.assertEqual(run.execution_token, old_token)
        self.assertFalse(run.execution_attempts.exists())

        self.assertEqual(
            before,
            CollectionRun.objects.values().get(pk=self.run.id),
        )

    def test_claim_clears_previous_publication_error(self):

        self.run.error_message = (
            "Publication outcome unknown"
        )

        self.run.save(
            update_fields=["error_message"]
        )

        run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.assertEqual(
            run.error_message,
            "",
        )
