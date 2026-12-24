from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase

from rest_framework.test import APIClient

from companies.models import CompanyMembership
from monitoring import test_match_review as fixtures


class MonitoringAPITests(TestCase):

    def setUp(self):
        fixtures.PropertyMatchReviewTests.setUp(self)

        self.user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="monitoring",
                codename="view_monitoringrun",
            )
        )

        self.customer = get_user_model().objects.create_user(
            username="api-customer"
        )

        CompanyMembership.objects.create(
            company=self.prop.company,
            user=self.customer,
            role="VIEWER",
            is_active=True,
        )

        self.client = APIClient()
        self.base = "/api/monitoring/"

    def test_unauthenticated_access(self):
        response = self.client.get(
            self.base + "dashboard/"
        )

        self.assertIn(response.status_code, [401, 403])

    def test_customer_dashboard(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(
            self.base + "dashboard/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["total_properties"], 1
        )

    def test_customer_admin_access_blocked(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(
            self.base + "admin/dashboard/"
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_dashboard(self):
        self.client.force_authenticate(self.user)

        response = self.client.get(
            self.base + "admin/dashboard/"
        )

        self.assertEqual(response.status_code, 200)

    def test_review_and_customer_alert(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            self.base +
            f"admin/matches/{self.match_id}/review/",
            {
                "decision": "CONFIRMED",
                "remarks": "Evidence verified",
                "expected_status": "PENDING_REVIEW",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        alert_id = response.data["alert_id"]

        self.client.force_authenticate(self.customer)

        response = self.client.get(
            self.base + "alerts/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

        response = self.client.post(
            self.base + f"alerts/{alert_id}/read/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_read"])

    def test_report_downloads(self):
        self.client.force_authenticate(self.customer)

        csv_response = self.client.get(
            self.base + "reports/csv/"
        )

        pdf_response = self.client.get(
            self.base + "reports/pdf/"
        )

        self.assertEqual(csv_response.status_code, 200)
        self.assertEqual(pdf_response.status_code, 200)

        self.assertTrue(
            pdf_response.content.startswith(b"%PDF")
        )

    def test_invalid_report_dates(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(
            self.base + "reports/csv/?start_date=invalid"
        )

        self.assertEqual(response.status_code, 400)
