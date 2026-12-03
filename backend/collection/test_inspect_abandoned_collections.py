import json

from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)


class InspectAbandonedCollectionsTests(TestCase):

    def create_run(
        self,
        *,
        age=600,
        monitored=True,
    ):

        run = CollectionRun.objects.create()

        run, claimed = claim_collection_run(
            run.id,
            heartbeat_enabled=monitored,
            worker_hostname="inspection-test-worker",
            celery_task_id="inspection-test-task",
        )

        self.assertTrue(claimed)

        now = timezone.now()

        CollectionRun.objects.filter(
            pk=run.id
        ).update(
            heartbeat_at=(
                now - timedelta(seconds=age)
            ),
            execution_started_at=(
                now - timedelta(seconds=age + 60)
            ),
        )

        run.refresh_from_db()

        return run

    def inspect(self, **kwargs):

        output = StringIO()

        call_command(
            "inspect_abandoned_collections",
            stdout=output,
            **kwargs,
        )

        return json.loads(
            output.getvalue()
        )

    def test_empty_report(self):

        report = self.inspect()

        self.assertTrue(
            report["read_only"]
        )

        self.assertEqual(
            report["selected"], 0
        )

        self.assertEqual(
            report["results"], []
        )

    def test_default_stale_threshold(self):

        report = self.inspect()

        self.assertEqual(
            report["stale_seconds"], 300
        )

    def test_stale_collection_reported(self):

        run = self.create_run()

        report = self.inspect()

        self.assertEqual(
            report["selected"], 1
        )

        self.assertEqual(
            report["results"][0][
                "collection_run_id"
            ],
            run.id,
        )

        self.assertFalse(
            report["results"][0][
                "worker_death_confirmed"
            ]
        )

    def test_healthy_collection_excluded(self):

        self.create_run(age=30)

        report = self.inspect()

        self.assertEqual(
            report["selected"], 0
        )

    def test_unmonitored_collection_excluded(self):

        self.create_run(
            monitored=False
        )

        report = self.inspect()

        self.assertEqual(
            report["selected"], 0
        )

    def test_specific_collection_filter(self):

        self.create_run()

        target = self.create_run()

        report = self.inspect(
            collection_run_id=target.id
        )

        self.assertEqual(
            report["selected"], 1
        )

        self.assertEqual(
            report["results"][0][
                "collection_run_id"
            ],
            target.id,
        )

    def test_unknown_collection_filter(self):

        report = self.inspect(
            collection_run_id=999999
        )

        self.assertEqual(
            report["selected"], 0
        )

    def test_custom_stale_threshold(self):

        self.create_run(age=600)

        older = self.create_run(age=1200)

        report = self.inspect(
            stale_seconds=900
        )

        self.assertEqual(
            report["selected"], 1
        )

        self.assertEqual(
            report["results"][0][
                "collection_run_id"
            ],
            older.id,
        )

    def test_limit_respected(self):

        self.create_run(age=600)

        older = self.create_run(age=1200)

        report = self.inspect(limit=1)

        self.assertEqual(
            report["selected"], 1
        )

        self.assertEqual(
            report["results"][0][
                "collection_run_id"
            ],
            older.id,
        )

    def test_invalid_stale_threshold(self):

        with self.assertRaises(CommandError):

            self.inspect(
                stale_seconds=299
            )

    def test_invalid_limit(self):

        for limit in (0, 1001):

            with self.subTest(limit=limit):

                with self.assertRaises(
                    CommandError
                ):

                    self.inspect(limit=limit)

    def test_invalid_collection_id(self):

        for run_id in (0, -1):

            with self.subTest(run_id=run_id):

                with self.assertRaises(
                    CommandError
                ):

                    self.inspect(
                        collection_run_id=run_id
                    )

    def test_sensitive_fields_excluded(self):

        self.create_run()

        report = self.inspect()

        result = report["results"][0]

        self.assertNotIn(
            "execution_token",
            result,
        )

        self.assertNotIn(
            "request_payload",
            result,
        )

    def test_database_records_unchanged(self):

        self.create_run()

        before = list(
            CollectionRun.objects
            .order_by("id")
            .values()
        )

        self.inspect()

        after = list(
            CollectionRun.objects
            .order_by("id")
            .values()
        )

        self.assertEqual(
            before, after
        )

    @patch(
        "collection.tasks."
        "execute_collection_run_task.delay"
    )
    @patch(
        "collection.tasks."
        "execute_scheduled_collection_task.delay"
    )
    def test_no_collection_tasks_submitted(
        self,
        scheduled_delay,
        manual_delay,
    ):

        self.create_run()

        self.inspect()

        scheduled_delay.assert_not_called()

        manual_delay.assert_not_called()
