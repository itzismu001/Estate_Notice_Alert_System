from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from rest_framework.test import APITestCase


class InternalReportingTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            username="report-admin",
            is_superuser=True,
            password="test-password",
            is_staff=True,
        )

        self.customer = User.objects.create_user(
            username="report-customer",
            password="test-password",
        )

        permissions = [
            ("monitoring", "view_monitoringrun"),
            ("monitoring", "view_monitoringresult"),
            ("monitoring", "view_monitoringreevaluation"),
            ("notices", "view_notice"),
            ("matching", "view_propertymatch"),
            ("monitoring", "review_propertymatch"),
            ("monitoring", "view_companyalert"),
            ("notifications", "view_companyalertdelivery"),
            ("companies", "view_company"),
        ]

        for app, codename in permissions:
            permission = Permission.objects.get(
                content_type__app_label=app,
                codename=codename,
            )
            self.admin.user_permissions.add(permission)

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
        self.admin.is_superuser = False
        self.admin.save(update_fields=["is_superuser"])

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


    def test_role_reporting_access(self):
        from django.contrib.auth.models import Group
        from django.core.management import call_command

        call_command("setup_internal_roles", apply=True)

        User = get_user_model()

        for role, group_name in (
            ("manager", "EstateGuard Managers"),
            ("employee", "EstateGuard Employees"),
        ):
            user = User.objects.create_user(
                username=f"report-{role}",
                password="test-password",
                is_staff=True,
            )

            user.groups.add(
                Group.objects.get(name=group_name)
            )

            self.client.force_login(user)

            for name in (
                "internal-monitoring-overview",
                "internal-monitoring-runs",
                "internal-monitoring-results",
                "internal-reevaluations",
                "internal-pending-reviews",
            ):
                response = self.client.get(
                    reverse(f"monitoring:{name}")
                )

                self.assertEqual(
                    response.status_code,
                    200,
                    (role, name, response.data),
                )

            for name in (
                "internal-monitoring-summary",
                "internal-company-deliveries",
            ):
                kwargs = (
                    {"company_id": 1}
                    if name == "internal-company-deliveries"
                    else {}
                )

                response = self.client.get(
                    reverse(
                        f"monitoring:{name}",
                        kwargs=kwargs,
                    )
                )

                self.assertEqual(
                    response.status_code,
                    200 if role == "manager" else 403,
                )

            self.client.logout()

    def test_employee_direct_permission_escalation_denied(self):
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from io import StringIO

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        employee = get_user_model().objects.create_user(
            username="report-restricted-employee",
            is_staff=True,
        )

        employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        employee.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="notifications",
                codename="view_companyalertdelivery",
            )
        )

        self.client.force_login(employee)

        response = self.client.get(
            reverse(
                "monitoring:internal-company-deliveries",
                kwargs={"company_id": 1},
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_reporting_is_read_only(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("monitoring:internal-pending-reviews"),
            {},
            format="json",
        )

        self.assertIn(response.status_code, (403, 405))


    def test_company_alert_status_filters(self):
        self.client.force_login(self.admin)

        url = reverse(
            "monitoring:internal-company-alerts",
            kwargs={"company_id": 1},
        )

        for status in ("ACTIVE", "WITHDRAWN"):
            response = self.client.get(
                url, {"status": status}
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["count"], 0)

        response = self.client.get(
            url, {"status": "INVALID"}
        )

        self.assertEqual(response.status_code, 400)

    def test_alert_validation_health_summary(self):
        from monitoring.models import AlertValidationState
        from django.utils import timezone

        AlertValidationState.objects.create(
            key="company-alerts",
            completed_cycles=3,
            last_checked_at=timezone.now(),
            last_report={
                "status": "PARTIAL",
                "checked": 10,
                "failed": 1,
                "errors": [
                    {"alert_id": 1, "error": "RuntimeError"}
                ],
            },
        )

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("monitoring:internal-monitoring-summary")
        )

        self.assertEqual(response.status_code, 200)

        health = response.data["alert_validation"]

        self.assertTrue(health["initialized"])
        self.assertEqual(health["completed_cycles"], 3)
        self.assertEqual(health["last_batch_checked"], 10)
        self.assertEqual(health["last_batch_failed"], 1)
        self.assertEqual(health["last_batch_status"], "PARTIAL")
        self.assertNotIn("errors", health)
        self.assertNotIn("cursor", health)


    def test_excessive_reporting_offset_denied(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("monitoring:internal-monitoring-runs"),
            {"offset": 100001},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

    def test_inactive_staff_reporting_denied(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        self.client.force_login(self.admin)

        for url in self.urls:
            response = self.client.get(url)

            self.assertIn(
                response.status_code,
                (401, 403),
            )

    def test_reporting_write_methods_denied(self):
        self.client.force_login(self.admin)

        for url in self.urls:
            for method in ("post", "put", "patch", "delete"):
                response = getattr(self.client, method)(
                    url,
                    {},
                    format="json",
                )

                self.assertIn(
                    response.status_code,
                    (403, 405),
                    (method, url),
                )
