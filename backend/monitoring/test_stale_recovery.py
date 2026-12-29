from unittest.mock import patch as coverage_patch
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from monitoring.models import MonitoringRun, MonitoringSchedule
from monitoring.services.stale_recovery import (
    recover_stale_monitoring_runs,
)


class StaleMonitoringRecoveryTests(TestCase):

    def setUp(self):
        self.schedule = MonitoringSchedule.objects.create(
            name="Recovery test",
            is_enabled=True,
        )

        self.run = MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=timezone.localdate(),
            status="RUNNING",
            started_at=timezone.now() - timedelta(hours=1),
        )

    def test_default_is_dry_run(self):
        report = recover_stale_monitoring_runs()

        self.assertTrue(report["dry_run"])
        self.assertEqual(report["recovered_results"], 0)
        self.assertFalse(report["automatic_alert_allowed"])

    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            recover_stale_monitoring_runs(limit=0)

    def test_invalid_stale_threshold(self):
        with self.assertRaises(ValueError):
            recover_stale_monitoring_runs(stale_minutes=1)

    def test_run_without_stale_results_is_ignored(self):
        report = recover_stale_monitoring_runs(apply=True)

        self.assertEqual(report["runs_checked"], 0)

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, "RUNNING")


from companies.models import Company
from properties.models import Property
from monitoring.models import MonitoringResult, CompanyAlert


class FunctionalStaleRecoveryTests(TestCase):

    def setUp(self):
        company_fields = {
            field.name for field in Company._meta.fields
        }

        company_data = {
            "name": "Recovery Test Company",
            "status": "ACTIVE",
        }

        if "company_code" in company_fields:
            company_data["company_code"] = "RECOVERY-001"
        elif "code" in company_fields:
            company_data["code"] = "RECOVERY-001"

        self.company = Company.objects.create(**company_data)

        self.schedule = MonitoringSchedule.objects.create(
            name="Functional recovery",
            is_enabled=True,
        )

        self.run = MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=timezone.localdate(),
            status="RUNNING",
            started_at=timezone.now() - timedelta(hours=2),
        )

        self.stale = self.create_result("STALE-001")
        self.fresh = self.create_result("FRESH-001")

        MonitoringResult.objects.filter(
            pk=self.stale.pk
        ).update(
            updated_at=timezone.now() - timedelta(hours=1)
        )

    def create_result(self, code):
        property_obj = Property.objects.create(
            company=self.company,
            property_code=code,
            project_name="Recovery Test Property",
            property_type="RESIDENTIAL",
            current_owner="Test Owner",
            district="Bengaluru Rural",
            taluk="Devanahalli",
            village="Test Village",
            monitoring_status="ACTIVE",
        )

        return MonitoringResult.objects.create(
            monitoring_run=self.run,
            property=property_obj,
            status="RUNNING",
        )

    def test_dry_run_preserves_records(self):
        report = recover_stale_monitoring_runs()

        self.assertEqual(report["runs_checked"], 1)
        self.assertEqual(report["outcomes"][0]["stale_results"], 1)
        self.assertEqual(report["recovered_results"], 0)

        self.stale.refresh_from_db()
        self.assertEqual(self.stale.status, "RUNNING")

    def test_apply_recovers_only_stale_result(self):
        report = recover_stale_monitoring_runs(apply=True)

        self.assertEqual(report["recovered_results"], 1)

        self.stale.refresh_from_db()
        self.fresh.refresh_from_db()

        self.assertEqual(
            self.stale.status, "MATCHING_PENDING"
        )
        self.assertEqual(self.fresh.status, "RUNNING")
        self.assertIsNone(self.stale.processed_at)

    def test_repeated_recovery_is_idempotent(self):
        first = recover_stale_monitoring_runs(apply=True)
        second = recover_stale_monitoring_runs(apply=True)

        self.assertEqual(first["recovered_results"], 1)
        self.assertEqual(second["recovered_results"], 0)

    def test_recovery_does_not_generate_alerts(self):
        before = CompanyAlert.objects.count()

        recover_stale_monitoring_runs(apply=True)

        self.assertEqual(CompanyAlert.objects.count(), before)

    def test_finished_run_is_not_recovered(self):
        self.run.status = "COMPLETED"
        self.run.save()

        report = recover_stale_monitoring_runs(apply=True)

        self.assertEqual(report["recovered_results"], 0)


    def test_busy_pipeline_lock_prevents_recovery(self):
        from django.db import connection

        other = connection.copy()

        try:
            with other.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_lock(%s, %s)",
                    [817241, self.run.pk],
                )

            report = recover_stale_monitoring_runs(
                apply=True
            )

            self.assertEqual(report["recovered_results"], 0)
            self.assertEqual(
                report["outcomes"][0]["status"], "BUSY"
            )

            self.stale.refresh_from_db()
            self.assertEqual(self.stale.status, "RUNNING")

        finally:
            other.close()


    @coverage_patch(
        "monitoring.services.execution.calculate_run_coverage",
        return_value="COMPLETE",
    )
    def test_execution_respects_batch_limit(self, coverage):
        from unittest.mock import patch
        from django.test import override_settings
        from monitoring.services.execution import (
            execute_monitoring_run,
        )

        self.run.results.update(
            status="MATCHING_PENDING"
        )

        with override_settings(
            MONITORING_RESULT_BATCH_SIZE=1
        ):
            with patch(
                "monitoring.services.execution.execute_monitoring_result"
            ) as execute:
                execute.return_value = {
                    "status": "INCOMPLETE"
                }

                report = execute_monitoring_run(
                    self.run.pk
                )

        self.assertEqual(execute.call_count, 1)
        self.assertEqual(report["processed"], 1)


    def test_busy_lock_prevents_direct_execution(self):
        from django.db import connection
        from monitoring.services.execution import (
            execute_monitoring_run,
        )

        other = connection.copy()

        try:
            with other.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_lock(%s, %s)",
                    [817241, self.run.pk],
                )

            report = execute_monitoring_run(self.run.pk)

            self.assertEqual(report["status"], "SKIPPED")
            self.assertEqual(report["processed"], 0)

            self.stale.refresh_from_db()
            self.assertEqual(self.stale.status, "RUNNING")

        finally:
            other.close()
