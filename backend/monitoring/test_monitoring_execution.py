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

    def test_uninitialized_run_cannot_complete(self):
        from monitoring.services.finalization import (
            finalize_monitoring_run,
        )

        result = finalize_monitoring_run(self.run.pk)

        self.assertEqual(result["status"], "FAILED")

        self.run.refresh_from_db()

        self.assertIsNotNone(self.run.completed_at)

    def test_completed_run_cannot_be_recovered(self):
        from monitoring.services.recovery import (
            recover_monitoring_run,
        )

        self.run.status = "COMPLETED"
        self.run.save()

        result = recover_monitoring_run(self.run.pk)

        self.assertEqual(result["status"], "BLOCKED")

    def test_active_run_recovery(self):
        from monitoring.services.recovery import (
            recover_monitoring_run,
        )

        result = recover_monitoring_run(self.run.pk)

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["recovered_results"], 0)
