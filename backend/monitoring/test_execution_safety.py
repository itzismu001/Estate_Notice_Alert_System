from unittest.mock import patch, Mock

from django.test import SimpleTestCase

from monitoring.tasks import execute_monitoring_run_task
from monitoring.services.execution import _execute_monitoring_run


class MonitoringExecutionSafetyTests(SimpleTestCase):

    @patch(
        "monitoring.services.pipeline.run_monitoring_pipeline"
    )
    def test_direct_task_uses_pipeline(self, pipeline):
        pipeline.return_value = {
            "status": "WAITING_FOR_DOCUMENTS"
        }

        report = execute_monitoring_run_task.run(1)

        pipeline.assert_called_once_with(1)

        self.assertEqual(
            report["status"],
            "WAITING_FOR_DOCUMENTS",
        )

    @patch(
        "monitoring.services.execution.execute_monitoring_result"
    )
    @patch(
        "monitoring.services.execution.calculate_run_coverage"
    )
    @patch(
        "monitoring.services.execution.MonitoringRun.objects.get"
    )
    def test_incomplete_coverage_blocks_execution(
        self, get_run, coverage, execute
    ):
        run = Mock()
        run.status = "RUNNING"
        get_run.return_value = run

        for status in (
            "UNKNOWN",
            "PARTIAL",
            "UNAVAILABLE",
        ):
            coverage.return_value = status

            report = _execute_monitoring_run(1)

            self.assertEqual(
                report["status"],
                "WAITING_FOR_DOCUMENTS",
            )

            self.assertEqual(report["processed"], 0)

            self.assertFalse(
                report["automatic_alert_allowed"]
            )

        execute.assert_not_called()
        run.results.filter.assert_not_called()
