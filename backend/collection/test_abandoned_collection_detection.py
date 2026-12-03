from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.abandoned_collection_detection import (
    get_abandoned_collection_runs,
    inspect_abandoned_collection_runs,
)


class AbandonedCollectionDetectionTests(TestCase):

    def setUp(self):

        self.now = timezone.now()

        clock = patch(
            "collection.services."
            "abandoned_collection_detection.timezone.now",
            return_value=self.now,
        )

        clock.start()

        self.addCleanup(clock.stop)

    def create_run(
        self,
        *,
        age=600,
        monitored=True,
        **updates,
    ):

        run = CollectionRun.objects.create()

        run, claimed = claim_collection_run(
            run.id,
            heartbeat_enabled=monitored,
            worker_hostname="test-worker",
            celery_task_id="test-task-id",
        )

        self.assertTrue(claimed)

        values = {
            "heartbeat_at": (
                self.now - timedelta(seconds=age)
            ),
            "execution_started_at": (
                self.now - timedelta(seconds=age + 60)
            ),
        }

        values.update(updates)

        CollectionRun.objects.filter(
            pk=run.id
        ).update(**values)

        run.refresh_from_db()

        return run

    def selected_ids(self, **kwargs):

        return [
            run.id
            for run in get_abandoned_collection_runs(
                **kwargs
            )
        ]

    def test_stale_monitored_run_detected(self):

        run = self.create_run()

        self.assertEqual(
            self.selected_ids(),
            [run.id],
        )

    def test_healthy_run_excluded(self):

        self.create_run(age=30)

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_unmonitored_run_excluded(self):

        self.create_run(monitored=False)

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_missing_execution_token_excluded(self):

        self.create_run(
            execution_token=None
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_missing_heartbeat_excluded(self):

        self.create_run(
            heartbeat_at=None
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_missing_execution_start_excluded(self):

        self.create_run(
            execution_started_at=None
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_revoked_run_excluded(self):

        self.create_run(
            ownership_revoked_at=self.now
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_finished_run_excluded(self):

        self.create_run(
            finished_at=self.now
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_nonrunning_statuses_excluded(self):

        for status in (
            CollectionRun.Status.PENDING,
            CollectionRun.Status.COMPLETED,
            CollectionRun.Status.FAILED,
            CollectionRun.Status.PARTIAL,
        ):

            self.create_run(status=status)

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_exact_stale_boundary_included(self):

        run = self.create_run(age=300)

        self.assertEqual(
            self.selected_ids(),
            [run.id],
        )

    def test_before_stale_boundary_excluded(self):

        self.create_run(age=299)

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_custom_stale_threshold(self):

        self.create_run(age=600)

        older = self.create_run(age=1000)

        self.assertEqual(
            self.selected_ids(
                stale_seconds=900
            ),
            [older.id],
        )

    def test_specific_collection_run_filter(self):

        self.create_run()

        target = self.create_run()

        self.assertEqual(
            self.selected_ids(
                collection_run_id=target.id
            ),
            [target.id],
        )

    def test_oldest_heartbeat_selected_first(self):

        newer = self.create_run(age=400)

        older = self.create_run(age=900)

        self.assertEqual(
            self.selected_ids(),
            [older.id, newer.id],
        )

    def test_limit_respected(self):

        self.create_run(age=400)

        older = self.create_run(age=900)

        self.assertEqual(
            self.selected_ids(limit=1),
            [older.id],
        )

    def test_invalid_stale_threshold(self):

        for value in (
            0, 299, -1, True, "300", 300.5, None
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    self.selected_ids(
                        stale_seconds=value
                    )

    def test_invalid_limit(self):

        for value in (
            0, 1001, -1, True, "50", 1.5, None
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    self.selected_ids(limit=value)

    def test_invalid_collection_run_id(self):

        for value in (
            0, -1, True, "1", 1.5
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    self.selected_ids(
                        collection_run_id=value
                    )

    def test_inspection_report(self):

        run = self.create_run(age=600)

        report = inspect_abandoned_collection_runs()

        self.assertTrue(report["read_only"])

        self.assertEqual(report["selected"], 1)

        result = report["results"][0]

        self.assertEqual(
            result["collection_run_id"],
            run.id,
        )

        self.assertEqual(
            result["heartbeat_age_seconds"],
            600,
        )

        self.assertEqual(
            result["reason"],
            "heartbeat_expired",
        )

        self.assertFalse(
            result["worker_death_confirmed"]
        )

    def test_sensitive_fields_not_exposed(self):

        self.create_run()

        result = (
            inspect_abandoned_collection_runs()
            ["results"][0]
        )

        self.assertNotIn(
            "execution_token",
            result,
        )

        self.assertNotIn(
            "request_payload",
            result,
        )

    def test_inspection_does_not_modify_database(self):

        self.create_run()

        before = list(
            CollectionRun.objects
            .order_by("id")
            .values()
        )

        inspect_abandoned_collection_runs()

        after = list(
            CollectionRun.objects
            .order_by("id")
            .values()
        )

        self.assertEqual(before, after)

    def test_empty_inspection_report(self):

        report = inspect_abandoned_collection_runs()

        self.assertTrue(report["read_only"])

        self.assertEqual(report["selected"], 0)

        self.assertEqual(report["results"], [])
