from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command

from rest_framework.test import APITestCase

from companies.models import (
    Company,
    CompanyRegistrationDraft,
    CompanyRegistrationHistory,
)


class CompanyDraftWorkflowTests(APITestCase):

    base = "/api/v1/internal/company-drafts/"

    @classmethod
    def setUpTestData(cls):

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.manager = User.objects.create_user(
            username="draft_manager", is_staff=True
        )

        cls.employee = User.objects.create_user(
            username="draft_employee", is_staff=True
        )

        cls.other = User.objects.create_user(
            username="other_employee", is_staff=True
        )

        cls.manager.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        group = Group.objects.get(name="EstateGuard Employees")

        cls.employee.groups.add(group)
        cls.other.groups.add(group)

    def setUp(self):

        self.client.force_login(self.employee)

        self.payload = {
            "company_code": "draft001",
            "name": "Skyline Developers",
            "contact_person": "Demo Manager",
            "email": "legal@example.com",
            "phone": "+12025550101",
            "address": "Demo Office",
            "city": "Bengaluru",
            "postal_code": "560001",
        }

    def create(self, payload=None):

        response = self.client.post(
            self.base,
            {"payload": self.payload if payload is None else payload},
            format="json",
        )

        self.assertEqual(
            response.status_code, 201, response.data
        )

        return response.data

    def action(self, draft, action, reason="Test review"):

        return self.client.post(
            f"{self.base}{draft['id']}/actions/",
            {
                "action": action,
                "expected_revision": draft["revision"],
                "reason": reason,
            },
            format="json",
        )

    def submit(self):

        draft = self.create()

        response = self.action(draft, "SUBMITTED")

        self.assertEqual(
            response.status_code, 200, response.data
        )

        return response.data

    def test_employee_creates_draft_only(self):

        self.create()

        self.assertEqual(Company.objects.count(), 0)

        self.assertEqual(
            CompanyRegistrationDraft.objects.count(), 1
        )

        self.assertEqual(
            CompanyRegistrationHistory.objects.count(), 1
        )

    def test_employee_edits_own_draft(self):

        draft = self.create()

        response = self.client.patch(
            f"{self.base}{draft['id']}/",
            {
                "payload": {"city": "Mysuru"},
                "expected_revision": draft["revision"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["revision"], 2)

    def test_stale_revision_rejected(self):

        draft = self.create()

        response = self.client.patch(
            f"{self.base}{draft['id']}/",
            {
                "payload": {"city": "Mysuru"},
                "expected_revision": 99,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)

    def test_other_employee_cannot_view_draft(self):

        draft = self.create()

        self.client.force_login(self.other)

        response = self.client.get(
            f"{self.base}{draft['id']}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_view_other_history(self):

        draft = self.create()

        self.client.force_login(self.other)

        response = self.client.get(
            f"{self.base}{draft['id']}/history/"
        )

        self.assertEqual(response.status_code, 404)

    def test_incomplete_draft_cannot_submit(self):

        draft = self.create({
            "name": "Incomplete Company"
        })

        self.assertEqual(
            self.action(draft, "SUBMITTED").status_code,
            400,
        )

    def test_employee_cannot_approve(self):

        draft = self.submit()

        self.assertEqual(
            self.action(draft, "APPROVED").status_code,
            403,
        )

        self.assertEqual(Company.objects.count(), 0)

    def test_submitted_draft_cannot_be_edited(self):

        draft = self.submit()

        response = self.client.patch(
            f"{self.base}{draft['id']}/",
            {
                "payload": {"city": "Mysuru"},
                "expected_revision": draft["revision"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)

    def test_manager_approves_and_creates_company(self):

        draft = self.submit()

        self.client.force_login(self.manager)

        response = self.action(draft, "APPROVED")

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(
            response.data["status"], "APPROVED"
        )

        company = Company.objects.get()

        self.assertEqual(company.company_code, "DRAFT001")
        self.assertEqual(company.created_by, self.manager)

        self.assertEqual(
            CompanyRegistrationHistory.objects.count(), 3
        )

    def test_duplicate_approval_denied(self):

        draft = self.submit()

        self.client.force_login(self.manager)

        response = self.action(draft, "APPROVED")

        self.assertEqual(response.status_code, 200)

        response = self.action(
            response.data, "APPROVED"
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Company.objects.count(), 1)

    def test_manager_returns_for_correction(self):

        draft = self.submit()

        self.client.force_login(self.manager)

        response = self.action(
            draft, "RETURNED", "Correct the address."
        )

        self.assertEqual(response.status_code, 200)

        returned = response.data

        self.client.force_login(self.employee)

        response = self.client.patch(
            f"{self.base}{draft['id']}/",
            {
                "payload": {"address": "Corrected Office"},
                "expected_revision": returned["revision"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        response = self.action(
            response.data, "SUBMITTED"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["status"], "SUBMITTED"
        )

    def test_manager_rejects_registration(self):

        draft = self.submit()

        self.client.force_login(self.manager)

        response = self.action(draft, "REJECTED")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Company.objects.count(), 0)

    def test_status_tampering_denied(self):

        response = self.client.post(
            self.base,
            {
                "payload": {
                    **self.payload,
                    "status": "ACTIVE",
                }
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_manager_can_view_employee_submissions(self):

        self.submit()

        self.client.force_login(self.manager)

        response = self.client.get(
            self.base, {"status": "SUBMITTED"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
