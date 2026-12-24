from datetime import date

from django.test import TestCase

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
)

from monitoring.services.execution import execute_monitoring_run


class MonitoringExecutionTests(TestCase):

    def setUp(self):
        self.schedule = MonitoringSchedule.objects.create(
            name="Execution test",
            is_enabled=True,
        )

        self.run = MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=date.today(),
            status="RUNNING",
        )

    def test_empty_run(self):
        result = execute_monitoring_run(self.run.pk)

        self.assertEqual(result["processed"], 0)
        self.assertEqual(result["errors"], [])
        self.assertFalse(result["automatic_alert_allowed"])

    def test_inactive_run_blocked(self):
        self.run.status = "COMPLETED"
        self.run.save()

        result = execute_monitoring_run(self.run.pk)

        self.assertEqual(result["status"], "BLOCKED")
