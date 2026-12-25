from io import BytesIO, StringIO

from PIL import Image

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient

from companies.models import Company

from properties.models import (
    Property,
    PropertyRegistrationDraft,
)

from property_files.models import (
    PropertyDocument,
    PropertyDraftDocument,
)


class PropertyDraftAPITests(TestCase):

    base = "/api/v1/internal/property-drafts/"

    @classmethod
    def setUpTestData(cls):

        call_command(
            "setup_internal_roles",
            "--apply",
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.employee = User.objects.create_user(
            username="draft_api_employee",
            is_staff=True,
        )

        cls.manager = User.objects.create_user(
            username="draft_api_manager",
            is_staff=True,
        )

        cls.other_employee = User.objects.create_user(
            username="draft_api_other",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="draft_api_customer",
        )

        cls.unassigned = User.objects.create_user(
            username="draft_api_unassigned",
            is_staff=True,
        )

        employees = Group.objects.get(
            name="EstateGuard Employees"
        )

        managers = Group.objects.get(
            name="EstateGuard Managers"
        )

        cls.employee.groups.add(employees)
        cls.other_employee.groups.add(employees)
        cls.manager.groups.add(managers)

        cls.company = Company.objects.create(
            company_code="API-COMP-001",
            name="EstateGuard API Test Company",
            status="ACTIVE",
            created_by=cls.manager,
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(self.employee)

    def payload(self):
        return {
            "company_id": self.company.pk,
            "payload": {
                "property_code": "API-PROP-001",
                "project_name": "API Test Project",
                "property_type": "RESIDENTIAL",
                "state": "Karnataka",
                "district": "Bengaluru Rural",
                "taluk": "Devanahalli",
                "village": "Test Village",
                "current_owner": "Test Company",
                "identifiers": [
                    {
                        "identifier_type": "SURVEY",
                        "value": "124",
                        "hissa_number": "2",
                    }
                ],
            },
        }

    def create_draft(self):
        response = self.client.post(
            self.base,
            self.payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code, 201, response.data
        )

        return response.data

    def url(self, draft, suffix=""):
        return f"{self.base}{draft['id']}/{suffix}"

    def submit(self, draft):
        response = self.client.post(
            self.url(draft, "submit/"),
            {
                "expected_revision": draft["revision"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        return response.data

    def review(self, draft, decision="APPROVED"):
        return self.client.post(
            self.url(draft, "review/"),
            {
                "expected_revision": draft["revision"],
                "decision": decision,
                "reason": "Documents and details reviewed.",
            },
            format="json",
        )

    def image_upload(self):
        buffer = BytesIO()

        Image.new(
            "RGB", (100, 100), "white"
        ).save(buffer, format="PNG")

        return SimpleUploadedFile(
            "test-deed.png",
            buffer.getvalue(),
            content_type="image/png",
        )

    def upload(self, draft):
        return self.client.post(
            self.url(draft, "documents/"),
            {
                "expected_revision": draft["revision"],
                "category": "DEED",
                "upload": self.image_upload(),
            },
            format="multipart",
        )

    def test_anonymous_access_denied(self):
        self.client.logout()

        response = self.client.get(self.base)

        self.assertIn(response.status_code, [401, 403])

    def test_customer_access_denied(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 403)

    def test_unassigned_staff_denied(self):
        self.client.force_login(self.unassigned)

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 403)

    def test_employee_creates_property_draft(self):
        draft = self.create_draft()

        self.assertEqual(draft["status"], "DRAFT")
        self.assertEqual(draft["revision"], 1)
        self.assertEqual(Property.objects.count(), 0)

    def test_employee_lists_own_drafts(self):
        draft = self.create_draft()

        response = self.client.get(self.base)

        self.assertEqual(
            response.status_code, 200, response.data
        )

        ids = [
            item["id"]
            for item in response.data["results"]
        ]

        self.assertIn(draft["id"], ids)

    def test_employee_cannot_view_other_draft(self):
        draft = self.create_draft()

        self.client.force_login(self.other_employee)

        response = self.client.get(self.url(draft))

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_edit_other_draft(self):
        draft = self.create_draft()

        self.client.force_login(self.other_employee)

        response = self.client.patch(
            self.url(draft),
            {
                "expected_revision": draft["revision"],
                "payload": {
                    "project_name": "Unauthorized change",
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_can_view_employee_draft(self):
        draft = self.create_draft()

        self.client.force_login(self.manager)

        response = self.client.get(self.url(draft))

        self.assertEqual(response.status_code, 200)

    def test_employee_can_edit_own_draft(self):
        draft = self.create_draft()

        response = self.client.patch(
            self.url(draft),
            {
                "expected_revision": draft["revision"],
                "payload": {
                    "project_name": "Corrected Project",
                },
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(response.data["revision"], 2)

    def test_stale_revision_returns_conflict(self):
        draft = self.create_draft()

        response = self.client.patch(
            self.url(draft),
            {
                "expected_revision": 999,
                "payload": {
                    "project_name": "Stale update",
                },
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 409, response.data
        )

    def test_unknown_input_field_rejected(self):
        payload = self.payload()
        payload["status"] = "APPROVED"

        response = self.client.post(
            self.base, payload, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            PropertyRegistrationDraft.objects.count(), 0
        )

    def test_employee_cannot_approve(self):
        draft = self.submit(self.create_draft())

        response = self.review(draft)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Property.objects.count(), 0)

    def test_manager_cannot_approve_own_draft(self):
        self.client.force_login(self.manager)

        draft = self.submit(self.create_draft())

        response = self.review(draft)

        self.assertEqual(response.status_code, 403)

    def test_manager_approval_creates_property(self):
        draft = self.submit(self.create_draft())

        self.client.force_login(self.manager)

        response = self.review(draft)

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(response.data["status"], "APPROVED")

        record = Property.objects.get(
            pk=response.data["approved_property"]
        )

        self.assertEqual(record.company_id, self.company.pk)
        self.assertEqual(record.monitoring_status, "DRAFT")
        self.assertEqual(record.identifiers.count(), 1)

    def test_manager_returns_for_correction(self):
        draft = self.submit(self.create_draft())

        self.client.force_login(self.manager)

        response = self.review(draft, "RETURNED")

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(response.data["status"], "RETURNED")
        self.assertEqual(Property.objects.count(), 0)

    def test_document_upload_and_secure_download(self):
        draft = self.create_draft()

        response = self.upload(draft)

        self.assertEqual(
            response.status_code, 201, response.data
        )

        document = response.data["document"]

        self.assertNotIn("content", document)

        self.client.force_login(self.manager)

        response = self.client.get(
            self.url(
                draft,
                f"documents/{document['id']}/download/",
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response["Content-Type"],
            "application/octet-stream",
        )

        self.assertIn(
            "attachment",
            response["Content-Disposition"],
        )

        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

        self.assertEqual(
            response["X-Content-Type-Options"],
            "nosniff",
        )

    def test_other_employee_cannot_download_document(self):
        draft = self.create_draft()

        response = self.upload(draft)

        self.assertEqual(
            response.status_code, 201, response.data
        )

        document = response.data["document"]

        self.client.force_login(self.other_employee)

        response = self.client.get(
            self.url(
                draft,
                f"documents/{document['id']}/download/",
            )
        )

        self.assertIn(response.status_code, [403, 404])

    def test_document_removal(self):
        draft = self.create_draft()

        response = self.upload(draft)

        self.assertEqual(
            response.status_code, 201, response.data
        )

        document = response.data["document"]
        draft = response.data["draft"]

        response = self.client.post(
            self.url(
                draft,
                f"documents/{document['id']}/remove/",
            ),
            {
                "expected_revision": draft["revision"],
                "reason": "Wrong document uploaded.",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        record = PropertyDraftDocument.objects.get(
            pk=document["id"]
        )

        self.assertIsNotNone(record.removed_at)

        self.client.force_login(self.manager)

        response = self.client.get(
            self.url(
                draft,
                f"documents/{document['id']}/download/",
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_tampered_document_download_denied(self):
        draft = self.create_draft()

        response = self.upload(draft)

        self.assertEqual(
            response.status_code, 201, response.data
        )

        document = response.data["document"]

        PropertyDraftDocument.objects.filter(
            pk=document["id"]
        ).update(content=b"tampered content")

        self.client.force_login(self.manager)

        response = self.client.get(
            self.url(
                draft,
                f"documents/{document['id']}/download/",
            )
        )

        self.assertEqual(response.status_code, 400)

    def test_approval_transfers_uploaded_document(self):
        draft = self.create_draft()

        response = self.upload(draft)

        self.assertEqual(
            response.status_code, 201, response.data
        )

        document = response.data["document"]

        draft = self.submit(response.data["draft"])

        self.client.force_login(self.manager)

        response = self.review(draft)

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertTrue(
            PropertyDocument.objects.filter(
                property_id=response.data["approved_property"],
                sha256=document["sha256"],
            ).exists()
        )

    def test_history_access(self):
        draft = self.create_draft()

        response = self.client.get(
            self.url(draft, "history/")
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.assertEqual(
            response.data["results"][0]["action"],
            "CREATED",
        )

        self.client.force_login(self.other_employee)

        response = self.client.get(
            self.url(draft, "history/")
        )

        self.assertEqual(response.status_code, 404)

    def test_delete_method_not_allowed(self):
        draft = self.create_draft()

        response = self.client.delete(self.url(draft))

        self.assertEqual(response.status_code, 405)

        self.assertTrue(
            PropertyRegistrationDraft.objects.filter(
                pk=draft["id"]
            ).exists()
        )

    def test_csrf_required_for_registration(self):
        client = APIClient(enforce_csrf_checks=True)

        client.force_login(self.employee)

        response = client.post(
            self.base,
            self.payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            PropertyRegistrationDraft.objects.count(), 0
        )
