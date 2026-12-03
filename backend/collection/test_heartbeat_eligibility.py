from unittest.mock import patch

from django.test import TestCase, TransactionTestCase

from collection.models import CollectionRun

from collection.serializers import CollectionRunSerializer

from collection.services.collection_lifecycle import (
    CollectionLifecycleError,
    claim_collection_run,
    finalize_collection_run,
)

from collection.tasks import (
    execute_collection_run_task,
    execute_scheduled_collection_task,
)


class HeartbeatEligibilityTests(TestCase):

    def setUp(self):

        self.run = CollectionRun.objects.create()

    def test_default_monitoring_disabled(self):

        self.assertFalse(
            self.run.heartbeat_enabled
        )

    def test_default_claim_is_unmonitored(self):

        run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.assertFalse(run.heartbeat_enabled)

        self.assertIsNotNone(run.heartbeat_at)

        self.assertIsNotNone(run.execution_token)

    def test_monitored_claim(self):

        run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        run.refresh_from_db()

        self.assertTrue(run.heartbeat_enabled)

        self.assertIsNotNone(run.heartbeat_at)

    def test_explicit_unmonitored_claim(self):

        run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=False,
        )

        self.assertTrue(claimed)

        self.assertFalse(run.heartbeat_enabled)

    def test_invalid_monitoring_values(self):

        for value in (None, 1, 0, "true", "false"):

            with self.subTest(value=value):

                with self.assertRaises(
                    CollectionLifecycleError
                ):

                    claim_collection_run(
                        self.run.id,
                        heartbeat_enabled=value,
                    )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.PENDING,
        )

        self.assertIsNone(
            self.run.execution_token
        )

    def test_duplicate_claim_preserves_enabled(self):

        first, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=False,
        )

        self.assertFalse(claimed)

        self.assertTrue(second.heartbeat_enabled)

        self.assertEqual(
            first.execution_token,
            second.execution_token,
        )

    def test_duplicate_claim_preserves_disabled(self):

        first, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=False,
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        self.assertFalse(claimed)

        self.assertFalse(second.heartbeat_enabled)

        self.assertEqual(
            first.execution_token,
            second.execution_token,
        )

    def test_finalization_preserves_monitoring_history(self):

        run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        self.assertTrue(claimed)

        finalized = finalize_collection_run(
            run.id,
            execution_token=run.execution_token,
            successful=1,
            failed=0,
        )

        self.assertEqual(
            finalized.status,
            CollectionRun.Status.COMPLETED,
        )

        self.assertTrue(
            finalized.heartbeat_enabled
        )

    def test_serializer_exposes_monitoring_status(self):

        run, claimed = claim_collection_run(
            self.run.id,
            heartbeat_enabled=True,
        )

        serializer = CollectionRunSerializer(run)

        self.assertTrue(
            serializer.data["heartbeat_enabled"]
        )

        self.assertNotIn(
            "execution_token",
            serializer.data,
        )

    def test_serializer_monitoring_field_read_only(self):

        serializer = CollectionRunSerializer()

        self.assertTrue(
            serializer.fields[
                "heartbeat_enabled"
            ].read_only
        )

    @patch("collection.tasks.CollectionHeartbeatWorker")
    @patch("collection.tasks._execute_manual_collection")
    def test_manual_transaction_execution_unmonitored(
        self,
        execute,
        heartbeat,
    ):

        execute.return_value = {"test": True}

        execute_collection_run_task.run(
            self.run.id,
            [],
        )

        self.run.refresh_from_db()

        self.assertFalse(
            self.run.heartbeat_enabled
        )

        execute.assert_called_once()

        heartbeat.assert_not_called()

    @patch("collection.tasks.CollectionHeartbeatWorker")
    @patch("collection.tasks._execute_scheduled_collection")
    def test_scheduled_transaction_execution_unmonitored(
        self,
        execute,
        heartbeat,
    ):

        run = CollectionRun.objects.create(
            request_type=CollectionRun.RequestType.SCHEDULED,
            request_payload={"schema_version": 1},
            request_schema_version=1,
        )

        execute.return_value = {"test": True}

        execute_scheduled_collection_task.run(
            run.id
        )

        run.refresh_from_db()

        self.assertFalse(run.heartbeat_enabled)

        execute.assert_called_once()

        heartbeat.assert_not_called()


class AutocommitHeartbeatEligibilityTests(
    TransactionTestCase
):

    @patch("collection.tasks.CollectionHeartbeatWorker")
    @patch("collection.tasks._execute_manual_collection")
    def test_manual_autocommit_execution_monitored(
        self,
        execute,
        heartbeat,
    ):

        run = CollectionRun.objects.create()

        execute.return_value = {"test": True}

        execute_collection_run_task.run(
            run.id,
            [],
        )

        run.refresh_from_db()

        self.assertTrue(run.heartbeat_enabled)

        heartbeat.assert_called_once_with(
            collection_run_id=run.id,
            execution_token=run.execution_token,
        )

        heartbeat.return_value.__enter__.assert_called_once()

        execute.assert_called_once()

    @patch("collection.tasks.CollectionHeartbeatWorker")
    @patch("collection.tasks._execute_scheduled_collection")
    def test_scheduled_autocommit_execution_monitored(
        self,
        execute,
        heartbeat,
    ):

        run = CollectionRun.objects.create(
            request_type=CollectionRun.RequestType.SCHEDULED,
            request_payload={"schema_version": 1},
            request_schema_version=1,
        )

        execute.return_value = {"test": True}

        execute_scheduled_collection_task.run(
            run.id
        )

        run.refresh_from_db()

        self.assertTrue(run.heartbeat_enabled)

        heartbeat.assert_called_once_with(
            collection_run_id=run.id,
            execution_token=run.execution_token,
        )

        heartbeat.return_value.__enter__.assert_called_once()

        execute.assert_called_once()
