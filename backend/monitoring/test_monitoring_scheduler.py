from datetime import date, datetime, time, timezone

from django.test import TestCase

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
)

from monitoring.services.scheduler import (
    get_due_monitoring_schedules,
    create_due_monitoring_runs,
)


class MonitoringSchedulerTests(TestCase):

    def setUp(self):
        self.schedule = MonitoringSchedule.objects.create(
            name="Daily Monitoring Test",
            monitoring_time=time(8, 0),
            timezone="Asia/Kolkata",
            is_enabled=True,
        )

    def make_time(self, hour, minute=0):
        return datetime(
            2026, 12, 23,
            hour, minute,
            tzinfo=timezone.utc,
        )

    def test_before_scheduled_time(self):
        now = self.make_time(2, 29)

        result = get_due_monitoring_schedules(now)

        self.assertEqual(result, [])

    def test_exact_scheduled_time(self):
        now = self.make_time(2, 30)

        result = get_due_monitoring_schedules(now)

        self.assertEqual(len(result), 1)
        self.assertEqual(
            result[0]["schedule_id"],
            self.schedule.id,
        )

    def test_after_scheduled_time(self):
        now = self.make_time(4, 0)

        result = get_due_monitoring_schedules(now)

        self.assertEqual(len(result), 1)

    def test_disabled_schedule_excluded(self):
        self.schedule.is_enabled = False
        self.schedule.save()

        result = get_due_monitoring_schedules(
            self.make_time(4, 0)
        )

        self.assertEqual(result, [])

    def test_create_due_run(self):
        result = create_due_monitoring_runs(
            self.make_time(4, 0)
        )

        self.assertEqual(
            len(result["created_runs"]),
            1,
        )

        run = MonitoringRun.objects.get()

        self.assertEqual(
            run.monitoring_date,
            date(2026, 12, 23),
        )

        self.assertEqual(run.status, "PENDING")

    def test_duplicate_run_prevented(self):
        now = self.make_time(4, 0)

        create_due_monitoring_runs(now)

        second = create_due_monitoring_runs(now)

        self.assertEqual(
            MonitoringRun.objects.count(),
            1,
        )

        self.assertEqual(
            second["created_runs"],
            [],
        )

    def test_next_day_creates_new_run(self):
        create_due_monitoring_runs(
            self.make_time(4, 0)
        )

        next_day = datetime(
            2026, 12, 24,
            4, 0,
            tzinfo=timezone.utc,
        )

        create_due_monitoring_runs(next_day)

        self.assertEqual(
            MonitoringRun.objects.count(),
            2,
        )

    def test_local_date_used(self):
        self.schedule.monitoring_time = time(0, 0)
        self.schedule.save()

        now = self.make_time(20, 0)

        create_due_monitoring_runs(now)

        run = MonitoringRun.objects.get()

        self.assertEqual(
            run.monitoring_date,
            date(2026, 12, 24),
        )

    def test_multiple_due_schedules(self):
        MonitoringSchedule.objects.create(
            name="Second Schedule",
            monitoring_time=time(7, 0),
            timezone="Asia/Kolkata",
            is_enabled=True,
        )

        result = create_due_monitoring_runs(
            self.make_time(4, 0)
        )

        self.assertEqual(
            len(result["created_runs"]),
            2,
        )

    def test_existing_completed_run_not_recreated(self):
        MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=date(2026, 12, 23),
            status="COMPLETED",
        )

        result = create_due_monitoring_runs(
            self.make_time(4, 0)
        )

        self.assertEqual(
            result["created_runs"],
            [],
        )

        self.assertEqual(
            MonitoringRun.objects.count(),
            1,
        )

    def test_naive_datetime_rejected(self):
        with self.assertRaises(ValueError):
            get_due_monitoring_schedules(
                datetime(2026, 12, 23, 8, 0)
            )
