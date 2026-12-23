from datetime import date
from unittest.mock import patch

from django.test import TestCase

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
)

from monitoring.services.orchestration import (
    create_monitoring_run,
    prepare_monitoring_run,
)

from monitoring.services.coverage import (
    initialize_expected_sources,
)

from monitoring.services.eligibility import (
    initialize_property_results,
)

from sources.models import Source


class MonitoringOrchestrationTests(TestCase):

    def setUp(self):

        self.schedule = MonitoringSchedule.objects.create(
            name="Orchestration Test",
            is_enabled=True,
        )

        self.monitoring_date = date(2026, 12, 23)

    def create_run(self):

        run, created = create_monitoring_run(
            self.schedule.id,
            self.monitoring_date,
        )

        return run

    def test_create_daily_run(self):

        run, created = create_monitoring_run(
            self.schedule.id,
            self.monitoring_date,
        )

        self.assertTrue(created)
        self.assertEqual(run.status, "PENDING")

    def test_duplicate_daily_run_prevented(self):

        first = self.create_run()

        second, created = create_monitoring_run(
            self.schedule.id,
            self.monitoring_date,
        )

        self.assertFalse(created)
        self.assertEqual(first.id, second.id)

    def test_disabled_schedule_rejected(self):

        self.schedule.is_enabled = False
        self.schedule.save()

        with self.assertRaises(ValueError):
            self.create_run()

    def test_prepare_empty_run(self):

        run = self.create_run()

        result = prepare_monitoring_run(run.id)

        self.assertEqual(result["status"], "RUNNING")
        self.assertEqual(result["coverage"], "UNKNOWN")
        self.assertEqual(result["total_properties"], 0)
        self.assertEqual(result["available_notices"], 0)

    def test_prepare_run_repeatedly(self):

        run = self.create_run()

        prepare_monitoring_run(run.id)

        run.refresh_from_db()

        original_started_at = run.started_at

        prepare_monitoring_run(run.id)

        run.refresh_from_db()

        self.assertEqual(
            run.started_at,
            original_started_at,
        )

    def test_completed_run_cannot_be_prepared(self):

        run = self.create_run()

        run.status = MonitoringRun.Status.COMPLETED
        run.save()

        with self.assertRaises(ValueError):
            prepare_monitoring_run(run.id)

    def test_empty_source_snapshot_preserved(self):

        run = self.create_run()

        initialize_expected_sources(run.id)

        source = Source.objects.create(
            name="New Newspaper",
            source_type="NEWSPAPER",
            is_active=True,
        )

        self.schedule.sources.add(source)

        initialize_expected_sources(run.id)

        run.refresh_from_db()

        self.assertTrue(run.sources_initialized)
        self.assertEqual(run.expected_sources, 0)
        self.assertEqual(run.documents.count(), 0)

    @patch(
        "monitoring.services.eligibility."
        "get_eligible_properties",
        return_value=[],
    )
    def test_empty_property_snapshot_preserved(
        self,
        service,
    ):

        run = self.create_run()

        initialize_property_results(run.id)
        initialize_property_results(run.id)

        run.refresh_from_db()

        self.assertTrue(run.properties_initialized)
        self.assertEqual(run.total_properties, 0)

        service.assert_called_once_with()

    def test_missing_newspaper_not_complete(self):

        source = Source.objects.create(
            name="Expected Newspaper",
            source_type="NEWSPAPER",
            is_active=True,
        )

        self.schedule.sources.add(source)

        run = self.create_run()

        result = prepare_monitoring_run(run.id)

        self.assertEqual(result["expected_sources"], 1)
        self.assertEqual(result["total_documents"], 0)
        self.assertEqual(result["coverage"], "UNKNOWN")
