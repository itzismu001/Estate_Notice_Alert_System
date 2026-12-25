from io import StringIO
from django.core.management import call_command
from django.contrib.auth.models import Group
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from rest_framework.test import APITestCase


class InternalReportingTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        self.admin = User.objects.create_user(
            username="report-admin",
            password="test-password",
            is_staff=True,
        )

        self.customer = User.objects.create_user(
            username="report-customer",
            password="test-password",
        )


        self.admin.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        self.employee = User.objects.create_user(
            username="report-employee",
            is_staff=True,
        )

        self.employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        self.urls = [
            reverse("monitoring:internal-reevaluations"),
            reverse("monitoring:internal-monitoring-summary"),
            reverse("monitoring:internal-pending-reviews"),
            reverse(
                "monitoring:internal-company-alerts",
                kwargs={"company_id": 1},
            ),
            reverse(
                "monitoring:internal-company-deliveries",
                kwargs={"company_id": 1},
            ),
        ]

    def test_authorized_staff(self):
        self.client.force_login(self.admin)

        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    "no-store",
                    response["Cache-Control"],
                )

    def test_customer_denied(self):
        self.client.force_login(self.customer)

        for url in self.urls:
            self.assertEqual(
                self.client.get(url).status_code, 403
            )

    def test_anonymous_denied(self):
        for url in self.urls:
            self.assertIn(
                self.client.get(url).status_code,
                [401, 403],
            )

    def test_staff_without_permissions_denied(self):
        self.admin.user_permissions.clear()
        self.admin.groups.clear()

        self.admin = get_user_model().objects.get(
            pk=self.admin.pk
        )

        self.client.force_login(self.admin)

        for url in self.urls:
            self.assertEqual(
                self.client.get(url).status_code, 403
            )

    def test_invalid_pagination(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("monitoring:internal-pending-reviews") + "?limit=101"
        )

        self.assertEqual(response.status_code, 400)

    def test_reevaluation_status_filter(self):

        self.client.force_login(self.admin)

        url = reverse("monitoring:internal-reevaluations")

        response = self.client.get(
            url + "?status=FAILED"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

        response = self.client.get(
            url + "?status=INVALID"
        )

        self.assertEqual(response.status_code, 400)


    def test_employee_reporting_access(self):
        self.client.force_login(self.employee)

        for url in self.urls[:-1]:
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(
                    response.status_code, 200, response.data
                )

        response = self.client.get(
            reverse("monitoring:internal-monitoring-summary")
        )

        self.assertIsNone(response.data["deliveries"])

    def test_employee_delivery_details_denied(self):
        self.client.force_login(self.employee)

        response = self.client.get(self.urls[-1])

        self.assertEqual(response.status_code, 403)

    def test_employee_direct_permission_escalation_denied(self):

        permission = Permission.objects.get(
            content_type__app_label="notifications",
            codename="view_companyalertdelivery",
        )

        self.employee.user_permissions.add(permission)

        self.client.force_login(self.employee)

        response = self.client.get(self.urls[-1])

        self.assertEqual(response.status_code, 403)

    def test_reporting_is_read_only(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.urls[1],
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 405)
