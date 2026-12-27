from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)


class ExecutionAttemptClaimTests(TestCase):

    def setUp(self):
        self.run = CollectionRun.objects.create()

    def claim(self, **kwargs):
        return claim_collection_run(
            self.run.id,
            **kwargs,
        )

    def test_initial_claim_creates_attempt(self):
        run, claimed = self.claim()

        self.assertTrue(claimed)

        attempt = run.execution_attempts.get()

        self.assertEqual(attempt.retry_count, 0)
        self.assertEqual(attempt.max_retries, 3)
        self.assertEqual(attempt.status, "RUNNING")
        self.assertEqual(run.status, "RUNNING")

    def test_execution_tokens_match(self):
        run, claimed = self.claim()

        self.assertTrue(claimed)

        self.assertEqual(
            run.execution_attempts.get().execution_token,
            run.execution_token,
        )

    def test_execution_timestamps_match(self):
        run, claimed = self.claim()

        attempt = run.execution_attempts.get()

        self.assertEqual(
            attempt.started_at,
            run.execution_started_at,
        )

        self.assertEqual(
            attempt.heartbeat_at,
            run.heartbeat_at,
        )

    def test_worker_identity_preserved(self):
        run, claimed = self.claim(
            worker_hostname="worker-test",
            celery_task_id="task-test",
        )

        attempt = run.execution_attempts.get()

        self.assertEqual(
            attempt.worker_hostname,
            "worker-test",
        )

        self.assertEqual(
            attempt.celery_task_id,
            "task-test",
        )

    def test_monitored_execution(self):
        run, claimed = self.claim(
            heartbeat_enabled=True,
        )

        self.assertTrue(
            run.execution_attempts.get().heartbeat_enabled
        )

    def test_unmonitored_execution(self):
        run, claimed = self.claim()

        self.assertFalse(
            run.execution_attempts.get().heartbeat_enabled
        )

    def test_duplicate_claim_creates_no_attempt(self):
        first, claimed = self.claim()

        self.assertTrue(claimed)

        second, claimed = self.claim()

        self.assertFalse(claimed)

        self.assertEqual(
            first.execution_token,
            second.execution_token,
        )

        self.assertEqual(
            self.run.execution_attempts.count(),
            1,
        )

    def test_duplicate_claim_preserves_attempt(self):
        self.claim(
            worker_hostname="original-worker",
            celery_task_id="original-task",
        )

        before = self.run.execution_attempts.values().get()

        self.claim(
            worker_hostname="replacement-worker",
            celery_task_id="replacement-task",
        )

        after = self.run.execution_attempts.values().get()

        self.assertEqual(before, after)

    def test_nonpending_run_creates_no_attempt(self):
        for status in (
            "RUNNING",
            "COMPLETED",
            "FAILED",
            "PARTIAL",
        ):
            with self.subTest(status=status):

                CollectionRun.objects.filter(
                    pk=self.run.id
                ).update(status=status)

                run, claimed = self.claim()

                self.assertFalse(claimed)

                self.assertFalse(
                    run.execution_attempts.exists()
                )

    def test_attempt_creation_failure_rolls_back(self):
        before = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        with patch(
            "collection.services.collection_lifecycle."
            "CollectionExecutionAttempt.objects.create",
            side_effect=IntegrityError(
                "Simulated attempt creation failure"
            ),
        ):
            with self.assertRaises(IntegrityError):
                self.claim()

        after = CollectionRun.objects.values().get(
            pk=self.run.id
        )

        self.assertEqual(before, after)

        self.assertFalse(
            self.run.execution_attempts.exists()
        )

    def test_pending_run_with_old_token_blocked(self):
        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            execution_token=uuid4(),
        )

        run, claimed = self.claim()

        self.assertFalse(claimed)

        self.assertFalse(
            run.execution_attempts.exists()
        )

    def test_inconsistent_pending_metadata_blocked(self):
        cases = [
            ("heartbeat_enabled", True, False),
            ("heartbeat_at", timezone.now(), None),
            ("finished_at", timezone.now(), None),
            ("worker_hostname", "old-worker", ""),
            ("celery_task_id", "old-task", ""),
        ]

        for field, value, default in cases:
            with self.subTest(field=field):

                CollectionRun.objects.filter(
                    pk=self.run.id
                ).update(**{field: value})

                run, claimed = self.claim()

                self.assertFalse(claimed)

                self.assertFalse(
                    run.execution_attempts.exists()
                )

                CollectionRun.objects.filter(
                    pk=self.run.id
                ).update(**{field: default})

    def test_active_attempt_blocks_claim(self):
        CollectionExecutionAttempt.objects.create(
            collection_run=self.run,
            execution_token=uuid4(),
            started_at=timezone.now(),
        )

        run, claimed = self.claim()

        self.assertFalse(claimed)

        self.assertEqual(
            run.execution_attempts.count(),
            1,
        )

    def test_replacement_attempt_blocked(self):
        self.run.request_type = "MANUAL"
        self.run.request_schema_version = 1

        self.run.request_payload = {
            "schema_version": 1,
            "request_type": "MANUAL",
            "pdf_list": [],
        }

        self.run.save()

        CollectionExecutionAttempt.objects.create(
            collection_run=self.run,
            execution_token=uuid4(),
            started_at=timezone.now(),
            finished_at=timezone.now(),
            ownership_revoked_at=timezone.now(),
            status="ABANDONED",
        )

        run, claimed = self.claim()

        self.assertFalse(claimed)
        self.assertEqual(run.status, "PENDING")

        self.assertEqual(
            run.execution_attempts.count(),
            1,
        )

    def test_independent_runs_have_unique_tokens(self):
        first, claimed = self.claim()

        other = CollectionRun.objects.create()

        second, claimed = claim_collection_run(
            other.id
        )

        self.assertTrue(claimed)

        self.assertNotEqual(
            first.execution_token,
            second.execution_token,
        )

        self.assertEqual(
            CollectionExecutionAttempt.objects.count(),
            2,
        )
