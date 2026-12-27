from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionExecutionAttempt,
)

from collection.services.collection_retry import (
    get_collection_retry_state,
)


class CollectionRetryTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create(
            request_type="MANUAL",
            request_schema_version=1,
            request_payload={
                "schema_version": 1,
                "request_type": "MANUAL",
                "pdf_list": [],
            },
        )

    def create_attempt(self, **overrides):

        values = {
            "collection_run": self.run,
            "execution_token": uuid4(),
            "started_at": timezone.now(),
            "status": "ABANDONED",
            "finished_at": timezone.now(),
            "ownership_revoked_at": timezone.now(),
        }

        values.update(overrides)

        return CollectionExecutionAttempt.objects.create(
            **values
        )

    def retry_state(self, **kwargs):

        return get_collection_retry_state(
            self.run,
            **kwargs,
        )

    def create_running_attempt(self):

        attempt = self.create_attempt(
            status="RUNNING",
            finished_at=None,
            ownership_revoked_at=None,
        )

        self.run.status = "RUNNING"
        self.run.execution_token = attempt.execution_token
        self.run.execution_started_at = attempt.started_at

        self.run.save()

        return attempt

    def test_initial_attempt(self):

        state = self.retry_state()

        self.assertTrue(state["allowed"])
        self.assertEqual(state["retry_count"], 0)
        self.assertEqual(state["max_retries"], 3)
        self.assertEqual(
            state["reason"],
            "initial_attempt",
        )

    def test_first_retry(self):

        self.create_attempt()

        state = self.retry_state()

        self.assertTrue(state["allowed"])
        self.assertEqual(state["retry_count"], 1)

    def test_second_retry(self):

        self.create_attempt(retry_count=1)

        state = self.retry_state()

        self.assertTrue(state["allowed"])
        self.assertEqual(state["retry_count"], 2)

    def test_third_retry(self):

        self.create_attempt(retry_count=2)

        state = self.retry_state()

        self.assertTrue(state["allowed"])
        self.assertEqual(state["retry_count"], 3)

    def test_retry_limit_reached(self):

        self.create_attempt(retry_count=3)

        state = self.retry_state()

        self.assertFalse(state["allowed"])
        self.assertEqual(
            state["reason"],
            "maximum_retries_reached",
        )

    def test_custom_retry_limit(self):

        self.create_attempt(
            retry_count=1,
            max_retries=1,
        )

        self.assertFalse(
            self.retry_state()["allowed"]
        )

    def test_zero_retries(self):

        self.create_attempt(max_retries=0)

        self.assertFalse(
            self.retry_state()["allowed"]
        )

    def test_active_attempt_blocks_retry(self):

        self.create_running_attempt()

        state = self.retry_state()

        self.assertFalse(state["allowed"])
        self.assertEqual(
            state["reason"],
            "active_collection_attempt",
        )

    def test_completed_attempt_blocks_retry(self):

        self.create_attempt(status="COMPLETED")

        self.assertFalse(
            self.retry_state()["allowed"]
        )

    def test_failed_attempt_blocks_automatic_retry(self):

        self.create_attempt(status="FAILED")

        self.assertFalse(
            self.retry_state()["allowed"]
        )

    def test_partial_attempt_blocks_retry(self):

        self.create_attempt(status="PARTIAL")

        self.assertFalse(
            self.retry_state()["allowed"]
        )

    def test_legacy_request_blocks_retry(self):

        self.run.request_type = "LEGACY"
        self.run.request_payload = None
        self.run.request_schema_version = 0
        self.run.save()

        self.create_attempt()

        state = self.retry_state()

        self.assertFalse(state["allowed"])
        self.assertEqual(
            state["reason"],
            "legacy_payload_unavailable",
        )

    def test_missing_payload_blocks_retry(self):

        self.create_attempt()

        # Simulate inconsistent in-memory metadata.
        self.run.request_payload = None

        state = self.retry_state()

        self.assertFalse(state["allowed"])
        self.assertEqual(
            state["reason"],
            "persistent_payload_missing",
        )

    def test_projected_abandonment(self):

        attempt = self.create_running_attempt()

        state = self.retry_state(
            assume_abandoned_attempt_id=attempt.id,
        )

        self.assertTrue(state["allowed"])
        self.assertEqual(state["retry_count"], 1)

        attempt.refresh_from_db()

        self.assertEqual(
            attempt.status,
            "RUNNING",
        )

    def test_invalid_projected_attempt(self):

        self.create_running_attempt()

        with self.assertRaises(ValueError):

            self.retry_state(
                assume_abandoned_attempt_id=999999,
            )

    def test_projected_token_mismatch(self):

        attempt = self.create_running_attempt()

        self.run.execution_token = uuid4()

        with self.assertRaises(ValueError):

            self.retry_state(
                assume_abandoned_attempt_id=attempt.id,
            )

    def test_projected_nonrunning_attempt(self):

        attempt = self.create_attempt()

        with self.assertRaises(ValueError):

            self.retry_state(
                assume_abandoned_attempt_id=attempt.id,
            )

    def test_latest_attempt_used(self):

        self.create_attempt(retry_count=0)
        latest = self.create_attempt(retry_count=1)

        state = self.retry_state()

        self.assertEqual(
            state["previous_attempt_id"],
            latest.id,
        )

        self.assertEqual(
            state["retry_count"],
            2,
        )

    def test_missing_history_for_running_run(self):

        self.run.status = "RUNNING"
        self.run.save()

        state = self.retry_state()

        self.assertFalse(state["allowed"])
        self.assertEqual(
            state["reason"],
            "missing_execution_history",
        )

    def test_nonpending_run_blocks_retry(self):

        self.create_attempt()

        self.run.status = "FAILED"
        self.run.save()

        self.assertFalse(
            self.retry_state()["allowed"]
        )

    def test_retry_calculation_does_not_modify_database(self):

        self.create_attempt()

        before_runs = list(
            CollectionRun.objects.values()
        )

        before_attempts = list(
            CollectionExecutionAttempt.objects.values()
        )

        self.retry_state()
        self.retry_state()

        self.assertEqual(
            before_runs,
            list(CollectionRun.objects.values()),
        )

        self.assertEqual(
            before_attempts,
            list(
                CollectionExecutionAttempt.objects.values()
            ),
        )
