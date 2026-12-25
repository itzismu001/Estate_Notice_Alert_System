from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient

from companies.models import Company
from properties.models import Property
from notices.models import Notice
from matching.models import (
    PropertyMatch,
    PropertyMatchEvidence,
)
from monitoring.models import PropertyMatchReviewHistory


class InternalMatchingAPITests(TestCase):

    base = "/api/v1/internal/property-matches/"

    @classmethod
    def setUpTestData(cls):

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.manager = User.objects.create_user(
            username="matching_manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="matching_employee",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="matching_customer",
        )

        cls.unassigned = User.objects.create_user(
            username="matching_unassigned",
            is_staff=True,
        )

        cls.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        cls.employee.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        cls.company = Company.objects.create(
            company_code="MATCHTEST001",
            name="Synthetic Matching Test Company",
            contact_person="Demo Manager",
            email="matching@example.com",
            phone="+12025550101",
            address="Test Address",
            city="Bengaluru",
            postal_code="560001",
            status="ACTIVE",
        )

        cls.property = Property.objects.create(
            company=cls.company,
            property_code="MATCHPROP001",
            project_name="Synthetic Matching Property",
            property_type="RESIDENTIAL",
            current_owner="Demo Owner",
            state="Karnataka",
            district="Demo District",
            taluk="Demo Taluk",
            village="Demo Village",
            monitoring_status="PAUSED",
        )

        cls.notice = Notice.objects.create(
            title="Synthetic property notice",
            notice_type="GENERAL_PROPERTY_NOTICE",
            notice_text="Survey Number 124/2.",
            confidence="HIGH",
            status="APPROVED",
        )

        cls.match = PropertyMatch.objects.create(
            property=cls.property,
            notice=cls.notice,
            match_level="POTENTIAL",
            match_score=75,
            review_status="PENDING_REVIEW",
            match_summary="Synthetic comparison for API testing.",
        )

        cls.evidence = PropertyMatchEvidence.objects.create(
            match=cls.match,
            field_name="survey_number",
            registered_value="124/2",
            extracted_value="124/2",
            normalized_registered_value="124/2",
            normalized_extracted_value="124/2",
            comparison_status="EXACT",
            source_text="Survey Number 124/2",
            explanation="Synthetic identifier comparison.",
        )

    def setUp(self):
        self.client = APIClient()
        self.detail = f"{self.base}{self.match.pk}/"

    def review(
        self,
        decision="REJECTED",
        expected_status="PENDING_REVIEW",
        remarks="Synthetic review test.",
    ):
        return self.client.post(
            self.detail + "review/",
            {
                "decision": decision,
                "expected_status": expected_status,
                "remarks": remarks,
                "confirm": True,
            },
            format="json",
        )

    def test_anonymous_denied(self):
        response = self.client.get(self.base)
        self.assertIn(response.status_code, [401, 403])

    def test_customer_denied(self):
        self.client.force_login(self.customer)
        self.assertEqual(
            self.client.get(self.base).status_code,
            403,
        )

    def test_unassigned_staff_denied(self):
        self.client.force_login(self.unassigned)
        self.assertEqual(
            self.client.get(self.base).status_code,
            403,
        )

    def test_employee_list(self):
        self.client.force_login(self.employee)

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            self.match.pk,
        )
        self.assertIn("no-store", response["Cache-Control"])

    def test_employee_detail(self):
        self.client.force_login(self.employee)

        response = self.client.get(self.detail)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["property_code"],
            "MATCHPROP001",
        )
        self.assertEqual(response.data["match_score"], 75)

    def test_employee_evidence(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.detail + "evidence/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        self.assertEqual(
            response.data["results"][0]["comparison_status"],
            "EXACT",
        )

    def test_employee_history(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.detail + "history/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_employee_review_denied(self):
        self.client.force_login(self.employee)

        self.assertEqual(
            self.review().status_code,
            403,
        )

    def test_direct_permission_escalation_denied(self):

        self.employee.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="monitoring",
                codename="review_propertymatch",
            )
        )

        self.client.force_login(self.employee)

        self.assertEqual(
            self.review().status_code,
            403,
        )

    def test_manager_rejects_match(self):
        self.client.force_login(self.manager)

        response = self.review()

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.match.refresh_from_db()

        self.assertEqual(
            self.match.review_status,
            "REJECTED",
        )

        self.assertTrue(
            PropertyMatchReviewHistory.objects.filter(
                match=self.match,
                administrator=self.manager,
                new_status="REJECTED",
            ).exists()
        )

        history = self.client.get(
            self.detail + "history/"
        )

        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data["count"], 1)

    def test_manager_requests_information(self):
        self.client.force_login(self.manager)

        response = self.review("NEEDS_INFORMATION")

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.match.refresh_from_db()

        self.assertEqual(
            self.match.review_status,
            "NEEDS_INFORMATION",
        )

    def test_stale_status_rejected(self):
        self.client.force_login(self.manager)

        self.assertEqual(
            self.review("NEEDS_INFORMATION").status_code,
            200,
        )

        self.assertEqual(
            self.review().status_code,
            400,
        )

    def test_duplicate_final_review_denied(self):
        self.client.force_login(self.manager)

        self.assertEqual(self.review().status_code, 200)
        self.assertEqual(self.review().status_code, 400)

        self.assertEqual(
            PropertyMatchReviewHistory.objects.filter(
                match=self.match
            ).count(),
            1,
        )

    def test_ineligible_confirmation_denied(self):
        self.client.force_login(self.manager)

        response = self.review("CONFIRMED")

        self.assertEqual(response.status_code, 400)

        self.match.refresh_from_db()

        self.assertEqual(
            self.match.review_status,
            "PENDING_REVIEW",
        )

    def test_missing_remarks_denied(self):
        self.client.force_login(self.manager)

        self.assertEqual(
            self.review(remarks=" ").status_code,
            400,
        )

    def test_invalid_decision_denied(self):
        self.client.force_login(self.manager)

        self.assertEqual(
            self.review("DELETE").status_code,
            400,
        )

    def test_status_filter(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.base,
            {"review_status": "PENDING_REVIEW"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_company_filter(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.base,
            {"company_id": self.company.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_search_filter(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.base,
            {"search": "MATCHPROP001"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_invalid_filter(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.base,
            {"company_id": "invalid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_missing_match(self):
        self.client.force_login(self.employee)

        response = self.client.get(
            self.base + "999999999/"
        )

        self.assertEqual(response.status_code, 404)

    def test_delete_denied(self):
        self.client.force_login(self.manager)

        response = self.client.delete(self.detail)

        self.assertIn(response.status_code, [403, 405])

        self.assertTrue(
            PropertyMatch.objects.filter(
                pk=self.match.pk
            ).exists()
        )

    def test_missing_csrf_rejected(self):

        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.manager)

        response = client.post(
            self.detail + "review/",
            {
                "decision": "REJECTED",
                "expected_status": "PENDING_REVIEW",
                "remarks": "CSRF test",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)


class InternalMatchingConfirmationTests(TestCase):

    def setUp(self):

        from monitoring.test_match_review import (
            PropertyMatchReviewTests,
        )

        PropertyMatchReviewTests.setUp(self)

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        self.user.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        self.client = APIClient()
        self.client.force_login(self.user)

        self.url = (
            f"/api/v1/internal/property-matches/"
            f"{self.match_id}/review/"
        )

    def test_confirmation_generates_alert(self):

        from monitoring.models import CompanyAlert

        response = self.client.post(
            self.url,
            {
                "decision": "CONFIRMED",
                "expected_status": "PENDING_REVIEW",
                "remarks": "Verified synthetic matching evidence.",
                "confirm": True,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        match = PropertyMatch.objects.get(pk=self.match_id)

        self.assertEqual(
            match.review_status,
            "CONFIRMED",
        )

        alert = CompanyAlert.objects.get(match=match)

        self.assertEqual(
            alert.company_id,
            match.property.company_id,
        )

    def test_missing_confirmation_blocks_alert(self):

        from monitoring.models import CompanyAlert

        response = self.client.post(
            self.url,
            {
                "decision": "CONFIRMED",
                "expected_status": "PENDING_REVIEW",
                "remarks": "Synthetic verification test.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            CompanyAlert.objects.filter(
                match_id=self.match_id
            ).exists()
        )

    def test_conflicting_match_confirmation_denied(self):

        from monitoring.models import CompanyAlert

        PropertyMatch.objects.filter(
            pk=self.match_id
        ).update(match_level="CONFLICT")

        response = self.client.post(
            self.url,
            {
                "decision": "CONFIRMED",
                "expected_status": "PENDING_REVIEW",
                "remarks": "Synthetic conflict protection test.",
                "confirm": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertIn(
            "Conflicting matches cannot be confirmed",
            response.data["error"],
        )

        self.assertFalse(
            CompanyAlert.objects.filter(
                match_id=self.match_id
            ).exists()
        )
