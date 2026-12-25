from datetime import date, time
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient

from monitoring.models import (
    MonitoringRun,
    MonitoringSchedule,
)


class MonitoringWorkspaceTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.manager = User.objects.create_user(
            username="reporting_manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="reporting_employee",
            is_staff=True,
        )

        cls.unassigned = User.objects.create_user(
            username="reporting_unassigned",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="reporting_customer",
        )

        cls.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        cls.employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        cls.schedule = MonitoringSchedule.objects.create(
            name="Synthetic reporting schedule",
            monitoring_time=time(9, 0),
            timezone="Asia/Kolkata",
            is_enabled=False,
        )

        cls.monitoring_run = MonitoringRun.objects.create(
            schedule=cls.schedule,
            monitoring_date=date(2026, 12, 25),
        )

    def setUp(self):
        self.client = APIClient()
        self.runs = "/api/monitoring/internal/runs/"
        self.schedules = "/api/monitoring/internal/schedules/"

    def test_authorized_read_access(self):

        for user in (self.manager, self.employee):

            with self.subTest(user=user.username):

                self.client.force_login(user)

                response = self.client.get(self.runs)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["count"], 1)
                self.assertEqual(
                    response.data["results"][0]["id"],
                    self.monitoring_run.pk,
                )
                self.assertIn(
                    "no-store",
                    response["Cache-Control"],
                )

                response = self.client.get(self.schedules)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.data["results"][0]["is_enabled"],
                    False,
                )

                self.client.logout()

    def test_unauthorized_access(self):

        for user in (self.unassigned, self.customer):

            self.client.force_login(user)

            for url in (self.runs, self.schedules):
                self.assertEqual(
                    self.client.get(url).status_code, 403
                )

            self.client.logout()

    def test_anonymous_access(self):

        for url in (self.runs, self.schedules):
            self.assertEqual(
                self.client.get(url).status_code, 403
            )

    def test_read_only_endpoints(self):

        for user in (self.manager, self.employee):

            self.client.force_login(user)

            for url in (self.runs, self.schedules):

                self.assertEqual(
                    self.client.post(url, {}).status_code,
                    405,
                )

            self.client.logout()

    def test_pagination_validation(self):

        self.client.force_login(self.manager)

        for url in (self.runs, self.schedules):

            self.assertEqual(
                self.client.get(
                    url + "?limit=101"
                ).status_code,
                400,
            )

            self.assertEqual(
                self.client.get(
                    url + "?offset=-1"
                ).status_code,
                400,
            )
