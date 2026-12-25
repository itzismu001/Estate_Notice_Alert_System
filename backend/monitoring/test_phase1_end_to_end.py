from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from rest_framework.test import APITestCase

from monitoring.models import CompanyAlert
from matching.models import PropertyMatch

from notifications import test_recipient_integration as recipient_fixtures

from notifications.models import CompanyAlertDelivery

from notifications.company_recipient_resolution import (
    resolve_company_alert_recipients,
)

from notifications.company_delivery_automation import (
    execute_due_mock_deliveries,
)


@override_settings(
    WHATSAPP_DELIVERY_ENABLED=False,
    WHATSAPP_USE_MOCK_PROVIDER=True,
    COMPANY_CONTACT_MOCK_ENABLED=True,
    CELERY_BEAT_SCHEDULE={},
)
class Phase1EndToEndTests(APITestCase):

    def setUp(self):
        recipient_fixtures.RecipientIntegrationTests.setUp(self)

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        self.manager = User.objects.create_user(
            username="e2e-manager",
            is_staff=True,
        )

        self.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        self.employee = User.objects.create_user(
            username="e2e-employee",
            is_staff=True,
        )

        self.employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        self.customer = User.objects.create_user(
            username="e2e-customer"
        )

    def change(self, *args, **kwargs):
        return recipient_fixtures.RecipientIntegrationTests.change(
            self, *args, **kwargs
        )

    def grant(self, *args, **kwargs):
        return recipient_fixtures.RecipientIntegrationTests.grant(
            self, *args, **kwargs
        )

    def report(self, name, company=False, query=""):
        kwargs = (
            {"company_id": self.alert.company_id}
            if company else {}
        )

        return self.client.get(
            reverse(
                f"monitoring:{name}",
                kwargs=kwargs,
            ) + query
        )

    def test_populated_alert_delivery_workflow(self):

        self.assertEqual(
            CompanyAlert.objects.count(), 1
        )

        match = PropertyMatch.objects.get(
            pk=self.alert.match_id
        )

        self.assertEqual(
            match.review_status, "CONFIRMED"
        )

        self.assertEqual(
            self.alert.status, "ACTIVE"
        )

        print("Confirmed match and alert: PASSED")

        unconsented = resolve_company_alert_recipients(
            self.alert.pk
        )

        self.assertEqual(unconsented["created"], 0)

        email_consent = self.grant("EMAIL")
        self.grant("WHATSAPP")

        resolved = resolve_company_alert_recipients(
            self.alert.pk
        )

        self.assertEqual(resolved["created"], 2)

        repeated = resolve_company_alert_recipients(
            self.alert.pk
        )

        self.assertEqual(repeated["created"], 0)

        print("Consent and recipient selection: PASSED")

        self.change(
            "WITHDRAWN",
            email_consent.revision,
            "EMAIL",
        )

        result = execute_due_mock_deliveries()

        self.assertFalse(result["external_delivery"])
        self.assertEqual(result["executed"], 1)

        deliveries = CompanyAlertDelivery.objects.filter(
            alert=self.alert,
            recipient_key__startswith="CONTACT:",
        )

        email = deliveries.get(channel="EMAIL")
        whatsapp = deliveries.get(channel="WHATSAPP")

        self.assertEqual(email.status, "CANCELLED")
        self.assertEqual(email.attempt_count, 0)

        self.assertEqual(whatsapp.status, "MOCK_SENT")
        self.assertEqual(whatsapp.attempt_count, 1)

        self.assertTrue(
            whatsapp.provider_message_id.startswith("mock-")
        )

        self.assertIsNone(whatsapp.delivered_at)

        repeated = execute_due_mock_deliveries()

        self.assertEqual(repeated["executed"], 0)

        print("Mock delivery and consent withdrawal: PASSED")

        self.client.force_login(self.manager)

        response = self.report(
            "internal-company-alerts",
            company=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        self.assertEqual(
            response.data["results"][0]["id"],
            self.alert.pk,
        )

        response = self.report(
            "internal-company-deliveries",
            company=True,
        )

        self.assertEqual(response.status_code, 200)

        statuses = {
            row["status"]
            for row in response.data["results"]
        }

        self.assertIn("MOCK_SENT", statuses)
        self.assertIn("CANCELLED", statuses)

        for row in response.data["results"]:
            self.assertNotIn("recipient_address", row)
            self.assertNotIn("recipient_snapshot", row)

        response = self.report(
            "internal-monitoring-summary"
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["deliveries"]["MOCK_SENT"],
            1,
        )

        response = self.report(
            "internal-pending-reviews"
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotIn(
            match.pk,
            [row["id"] for row in response.data["results"]],
        )

        print("Populated manager reporting: PASSED")

        self.client.force_login(self.employee)

        response = self.report(
            "internal-company-alerts",
            company=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        for name in (
            "internal-monitoring-overview",
            "internal-monitoring-runs",
            "internal-monitoring-results",
            "internal-pending-reviews",
            "internal-reevaluations",
        ):
            self.assertEqual(
                self.report(name).status_code,
                200,
            )

        self.assertEqual(
            self.report(
                "internal-company-deliveries",
                company=True,
            ).status_code,
            403,
        )

        self.assertEqual(
            self.report(
                "internal-monitoring-summary"
            ).status_code,
            403,
        )

        print("Employee access restrictions: PASSED")

        self.client.force_login(self.customer)

        self.assertEqual(
            self.report(
                "internal-company-alerts",
                company=True,
            ).status_code,
            403,
        )

        self.assertEqual(
            self.report(
                "internal-monitoring-overview"
            ).status_code,
            403,
        )

        self.client.logout()

        self.assertIn(
            self.report(
                "internal-monitoring-summary"
            ).status_code,
            (401, 403),
        )

        print("Customer and anonymous access protection: PASSED")
        print("External notifications: NONE")
        print("POPULATED ALERT WORKFLOW: PASSED")


class Phase1MonitoringWorkflowTests(APITestCase):

    from monitoring import test_reevaluation as workflow_fixtures

    submit = workflow_fixtures.MonitoringReevaluationTests.submit
    create_document = (
        workflow_fixtures.MonitoringReevaluationTests.create_document
    )

    def setUp(self):
        self.workflow_fixtures.MonitoringReevaluationTests.setUp(self)

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        self.manager = User.objects.create_user(
            username="monitoring-e2e-manager",
            is_staff=True,
        )

        self.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        self.employee = User.objects.create_user(
            username="monitoring-e2e-employee",
            is_staff=True,
        )

        self.employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

    @override_settings(
        WHATSAPP_DELIVERY_ENABLED=False,
        WHATSAPP_USE_MOCK_PROVIDER=True,
        COMPANY_CONTACT_MOCK_ENABLED=False,
        CELERY_BEAT_SCHEDULE={},
    )
    def test_monitoring_to_manager_confirmation(self):

        from django.core.exceptions import ValidationError

        from monitoring.models import (
            MonitoringReevaluation,
            PropertyMatchReviewHistory,
        )

        from monitoring.services.reevaluation import (
            discover_reevaluations,
            execute_reevaluation,
        )

        from monitoring.services.match_review import (
            review_property_match,
        )

        self.assertEqual(
            discover_reevaluations(
                run_id=self.run.pk
            )["created"],
            0,
        )

        self.submit()

        self.assertEqual(
            discover_reevaluations(
                run_id=self.run.pk
            )["created"],
            1,
        )

        job = MonitoringReevaluation.objects.get()

        result = execute_reevaluation(job.pk)

        self.assertEqual(result["status"], "COMPLETED")

        job.refresh_from_db()
        match = job.match

        self.assertEqual(
            match.review_status, "PENDING_REVIEW"
        )

        self.assertFalse(CompanyAlert.objects.exists())

        print("Verified notice to pending match: PASSED")

        base = "/api/v1/internal/property-matches/"
        detail = f"{base}{match.pk}/"
        review = f"{detail}review/"

        payload = {
            "decision": "CONFIRMED",
            "expected_status": "PENDING_REVIEW",
            "remarks": "Synthetic evidence verified",
            "confirm": True,
        }

        self.client.force_login(self.employee)

        self.assertEqual(
            self.client.get(detail).status_code, 200
        )

        self.assertEqual(
            self.client.post(
                review, payload, format="json"
            ).status_code,
            403,
        )

        self.assertFalse(CompanyAlert.objects.exists())

        print("Employee confirmation blocked: PASSED")

        self.client.force_login(self.manager)

        for url in (
            detail,
            f"{detail}evidence/",
            f"{detail}history/",
        ):
            self.assertEqual(
                self.client.get(url).status_code,
                200,
            )

        response = self.client.get(
            reverse("monitoring:internal-monitoring-runs")
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            self.run.pk,
            [row["id"] for row in response.data["results"]],
        )

        response = self.client.get(
            reverse("monitoring:internal-monitoring-results"),
            {"run_id": self.run.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        self.assertEqual(
            response.data["results"][0]["id"],
            self.result.pk,
        )

        response = self.client.get(
            reverse("monitoring:internal-reevaluations"),
            {"status": "COMPLETED"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        print("Populated monitoring reports: PASSED")

        original_level = match.match_level

        PropertyMatch.objects.filter(pk=match.pk).update(
            match_level="CONFLICT"
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Conflicting property matches cannot be confirmed.",
        ):
            review_property_match(
                match_id=match.pk,
                administrator=self.manager,
                decision="CONFIRMED",
                remarks="Conflict protection test",
                expected_status="PENDING_REVIEW",
            )

        self.assertFalse(CompanyAlert.objects.exists())

        PropertyMatch.objects.filter(pk=match.pk).update(
            match_level=original_level
        )

        print("Transactional conflict protection: PASSED")

        response = self.client.post(
            review,
            {**payload, "confirm": False},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            review,
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        match.refresh_from_db()

        self.assertEqual(
            match.review_status, "CONFIRMED"
        )

        self.assertEqual(
            CompanyAlert.objects.filter(
                match=match
            ).count(),
            1,
        )

        self.assertEqual(
            PropertyMatchReviewHistory.objects.filter(
                match=match
            ).count(),
            1,
        )

        repeated = self.client.post(
            review,
            payload,
            format="json",
        )

        self.assertEqual(repeated.status_code, 400)
        self.assertEqual(CompanyAlert.objects.count(), 1)

        print("Manager confirmation and alert: PASSED")
        print("Duplicate confirmation blocked: PASSED")
        print("MONITORING WORKFLOW: PASSED")
