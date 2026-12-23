from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
)


class MonitoringScheduleTests(TestCase):

    def test_schedule_disabled_by_default(self):
        schedule = MonitoringSchedule.objects.create(
            name="Daily Monitoring",
        )

        self.assertFalse(schedule.is_enabled)

    def test_default_timezone(self):
        schedule = MonitoringSchedule.objects.create(
            name="Daily Monitoring",
        )

        self.assertEqual(
            schedule.timezone,
            "Asia/Kolkata",
        )

    def test_invalid_timezone_rejected(self):
        schedule = MonitoringSchedule(
            name="Invalid Schedule",
            timezone="Invalid/Timezone",
        )

        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_duplicate_schedule_name_rejected(self):
        MonitoringSchedule.objects.create(
            name="Daily Monitoring",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MonitoringSchedule.objects.create(
                    name="Daily Monitoring",
                )


class MonitoringRunTests(TestCase):

    def setUp(self):
        self.schedule = MonitoringSchedule.objects.create(
            name="Daily Monitoring",
        )

        self.monitoring_date = date(2026, 12, 23)

    def test_default_run_status(self):
        run = MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=self.monitoring_date,
        )

        self.assertEqual(
            run.status,
            MonitoringRun.Status.PENDING,
        )

    def test_duplicate_daily_run_rejected(self):
        MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=self.monitoring_date,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MonitoringRun.objects.create(
                    schedule=self.schedule,
                    monitoring_date=self.monitoring_date,
                )

    def test_invalid_property_count_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MonitoringRun.objects.create(
                    schedule=self.schedule,
                    monitoring_date=self.monitoring_date,
                    total_properties=2,
                    processed_properties=3,
                )

    def test_invalid_document_count_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MonitoringRun.objects.create(
                    schedule=self.schedule,
                    monitoring_date=self.monitoring_date,
                    total_documents=2,
                    completed_documents=2,
                    failed_documents=1,
                )
