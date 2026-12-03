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

from collection.services.abandoned_collection_detection import (
    get_abandoned_collection_runs,
    inspect_abandoned_collection_runs,
)


class AbandonedDetectionBoundaryTests(TestCase):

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
        request_type=CollectionRun.RequestType.LEGACY,
        **updates,
    ):

        fields = {
            "request_type": request_type,
        }

        if request_type != CollectionRun.RequestType.LEGACY:

            fields.update({
                "request_schema_version": 1,
                "request_payload": {
                    "schema_version": 1,
                    "request_type": request_type,
                    "test_secret": "PRIVATE-PAYLOAD",
                },
            })

        run = CollectionRun.objects.create(
            **fields
        )

        run, claimed = claim_collection_run(
            run.id,
            heartbeat_enabled=True,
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

    def test_future_heartbeat_excluded(self):

        self.create_run(
            heartbeat_at=(
                self.now + timedelta(seconds=60)
            )
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_heartbeat_before_execution_start_excluded(self):

        self.create_run(
            execution_started_at=(
                self.now - timedelta(seconds=400)
            )
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_future_execution_start_excluded(self):

        self.create_run(
            execution_started_at=(
                self.now + timedelta(seconds=60)
            )
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_heartbeat_equal_to_execution_start_allowed(self):

        timestamp = (
            self.now - timedelta(seconds=600)
        )

        run = self.create_run(
            execution_started_at=timestamp,
            heartbeat_at=timestamp,
        )

        self.assertEqual(
            self.selected_ids(),
            [run.id],
        )

    def test_equal_heartbeats_ordered_by_id(self):

        first = self.create_run()

        second = self.create_run()

        self.assertEqual(
            self.selected_ids(),
            [first.id, second.id],
        )

    def test_legacy_execution_has_no_persistent_request(self):

        self.create_run()

        report = inspect_abandoned_collection_runs()

        self.assertEqual(
            report["selected"], 1
        )

        self.assertFalse(
            report["results"][0][
                "has_persistent_request"
            ]
        )

    def test_manual_execution_has_persistent_request(self):

        self.create_run(
            request_type=CollectionRun.RequestType.MANUAL
        )

        report = inspect_abandoned_collection_runs()

        self.assertTrue(
            report["results"][0][
                "has_persistent_request"
            ]
        )

        self.assertEqual(
            report["results"][0]["request_type"],
            CollectionRun.RequestType.MANUAL,
        )

    def test_scheduled_execution_has_persistent_request(self):

        self.create_run(
            request_type=CollectionRun.RequestType.SCHEDULED
        )

        report = inspect_abandoned_collection_runs()

        self.assertTrue(
            report["results"][0][
                "has_persistent_request"
            ]
        )

        self.assertEqual(
            report["results"][0]["request_type"],
            CollectionRun.RequestType.SCHEDULED,
        )

    def test_maximum_limit_accepted(self):

        run = self.create_run()

        self.assertEqual(
            self.selected_ids(limit=1000),
            [run.id],
        )

    def test_extreme_stale_threshold_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "supported datetime range",
        ):

            self.selected_ids(
                stale_seconds=10**30
            )

    def test_command_handles_threshold_overflow(self):

        with self.assertRaises(CommandError):

            call_command(
                "inspect_abandoned_collections",
                stale_seconds=10**30,
                stdout=StringIO(),
            )

    def test_sensitive_payload_not_in_command_output(self):

        run = self.create_run(
            request_type=CollectionRun.RequestType.MANUAL
        )

        output = StringIO()

        call_command(
            "inspect_abandoned_collections",
            stdout=output,
        )

        result = output.getvalue()

        self.assertNotIn(
            "PRIVATE-PAYLOAD",
            result,
        )

        self.assertNotIn(
            str(run.execution_token),
            result,
        )

    def test_subsecond_stale_boundary(self):

        self.create_run(
            heartbeat_at=(
                self.now
                - timedelta(seconds=300)
                + timedelta(microseconds=1)
            )
        )

        self.assertEqual(
            self.selected_ids(),
            [],
        )

    def test_repeated_inspection_preserves_records(self):

        self.create_run()

        before = list(
            CollectionRun.objects
            .order_by("id")
            .values()
        )

        first = inspect_abandoned_collection_runs()

        second = inspect_abandoned_collection_runs()

        after = list(
            CollectionRun.objects
            .order_by("id")
            .values()
        )

        self.assertEqual(first, second)

        self.assertEqual(before, after)
