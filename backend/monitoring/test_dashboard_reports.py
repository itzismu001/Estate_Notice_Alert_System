from django.contrib.auth import get_user_model
from django.test import TestCase

from companies.models import CompanyMembership

from monitoring import test_match_review as fixtures

from monitoring.services.dashboard import (
    get_company_dashboard,
)

from monitoring.services.reports import (
    generate_company_csv,
    generate_company_pdf,
    safe_csv_value,
)


class DashboardReportTests(TestCase):

    def setUp(self):
        fixtures.PropertyMatchReviewTests.setUp(self)

        fixtures.PropertyMatchReviewTests.review(self)

        self.customer = get_user_model().objects.create_user(
            username="dashboard-customer"
        )

        CompanyMembership.objects.create(
            company=self.prop.company,
            user=self.customer,
            role="VIEWER",
            is_active=True,
        )

    def test_company_dashboard(self):
        result = get_company_dashboard(self.customer)

        self.assertEqual(result["total_properties"], 1)
        self.assertEqual(result["active_properties"], 1)
        self.assertEqual(result["total_alerts"], 1)
        self.assertEqual(result["unread_alerts"], 1)

    def test_outsider_dashboard(self):
        outsider = get_user_model().objects.create_user(
            username="dashboard-outsider"
        )

        result = get_company_dashboard(outsider)

        self.assertEqual(result["total_properties"], 0)
        self.assertEqual(result["total_alerts"], 0)

    def test_csv_report(self):
        content = generate_company_csv(self.customer)

        self.assertIn("Property Code", content)
        self.assertIn("legal clearance", content)

    def test_pdf_report(self):
        content = generate_company_pdf(self.customer)

        self.assertTrue(content.startswith(b"%PDF"))

    def test_csv_formula_protection(self):
        self.assertEqual(
            safe_csv_value("=1+1"),
            "'=1+1",
        )


    def test_admin_dashboard_query_count(self):
        from monitoring.services.dashboard import (
            get_admin_monitoring_dashboard,
        )

        with self.assertNumQueries(1):
            report = get_admin_monitoring_dashboard()

        self.assertEqual(
            report["total_runs"],
            report["running_runs"]
            + report["completed_runs"]
            + report["partial_runs"]
            + report["failed_runs"]
            + report["pending_runs"],
        )

        self.assertIn("expected_property_checks", report)
