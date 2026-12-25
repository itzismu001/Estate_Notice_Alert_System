from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from rest_framework.test import APITestCase


class InternalReportingTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            username="report-admin",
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
        self.client.force_authenticate(self.admin)

        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    "no-store",
                    response["Cache-Control"],
                )

    def test_customer_denied(self):
        self.client.force_authenticate(self.customer)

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

        self.admin = get_user_model().objects.get(
            pk=self.admin.pk
        )

        self.client.force_authenticate(self.admin)

        for url in self.urls:
            self.assertEqual(
                self.client.get(url).status_code, 403
            )

    def test_invalid_pagination(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(
            reverse("monitoring:internal-pending-reviews") + "?limit=101"
        )

        self.assertEqual(response.status_code, 400)

    def test_reevaluation_status_filter(self):

        self.client.force_authenticate(self.admin)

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
