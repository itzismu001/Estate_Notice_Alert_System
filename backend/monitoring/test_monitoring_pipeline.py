from datetime import date
from unittest.mock import patch

from django.test import TestCase

from monitoring.models import MonitoringSchedule, MonitoringRun
from monitoring.services.pipeline import run_monitoring_pipeline


class MonitoringPipelineTests(TestCase):

    def setUp(self):
        schedule = MonitoringSchedule.objects.create(
            name="Pipeline test",
            is_enabled=True,
        )

        self.run = MonitoringRun.objects.create(
            schedule=schedule,
            monitoring_date=date.today(),
        )

    def test_wait_for_documents(self):
        result = run_monitoring_pipeline(self.run.pk)

        self.assertEqual(
            result["status"],
            "WAITING_FOR_DOCUMENTS",
        )

        self.assertFalse(
            result["automatic_alert_allowed"]
        )

    def test_completed_run_not_repeated(self):
        self.run.status = "COMPLETED"
        self.run.save()

        result = run_monitoring_pipeline(self.run.pk)

        self.assertEqual(result["status"], "COMPLETED")

    @patch(
        "monitoring.services.pipeline.execute_monitoring_run"
    )
    @patch(
        "monitoring.services.pipeline.calculate_run_coverage",
        return_value="COMPLETE",
    )
    def test_complete_coverage_starts_execution(
        self, coverage, execution
    ):
        execution.return_value = {"processed": 0}

        run_monitoring_pipeline(self.run.pk)

        execution.assert_called_once_with(self.run.pk)
