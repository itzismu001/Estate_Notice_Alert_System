from django.core.management import call_command
from io import BytesIO, StringIO

from PIL import Image

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from rest_framework.exceptions import ValidationError

from companies.models import Company

from properties.models import (
    Property,
    PropertyRegistrationHistory,
)

from property_files.models import PropertyDocument

from properties.services.property_drafts import (
    PropertyDraftConflict,
    create_property_draft,
    edit_property_draft,
    submit_property_draft,
    review_property_draft,
    upload_property_draft_document,
    remove_property_draft_document,
    visible_property_drafts,
)


class PropertyDraftWorkflowTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.employee = User.objects.create_user(
            username="property_employee",
            is_staff=True,
        )

        cls.manager = User.objects.create_user(
            username="property_manager",
            is_staff=True,
        )

        cls.other_employee = User.objects.create_user(
            username="other_property_employee",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="property_customer",
        )

        employees, _ = Group.objects.get_or_create(
            name="EstateGuard Employees",
        )

        managers, _ = Group.objects.get_or_create(
            name="EstateGuard Managers",
        )

        cls.employee.groups.add(employees)
        cls.other_employee.groups.add(employees)
        cls.manager.groups.add(managers)

        cls.company = Company.objects.create(
            company_code="PROP-COMP-001",
            name="Property Test Company",
            status="ACTIVE",
            created_by=cls.manager,
        )

    def payload(self):
        return {
            "property_code": "PROPERTY-001",
            "project_name": "Green Valley Project",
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
        }

    def create_draft(self, actor=None):
        return create_property_draft(
            actor=actor or self.employee,
            company_id=self.company.pk,
            payload=self.payload(),
        )

    def submit(self, draft, actor=None):
        return submit_property_draft(
            actor=actor or self.employee,
            draft_id=draft.pk,
            expected_revision=draft.revision,
        )

    def review(self, draft, decision="APPROVED", actor=None):
        return review_property_draft(
            actor=actor or self.manager,
            draft_id=draft.pk,
            expected_revision=draft.revision,
            decision=decision,
            reason="Supporting details reviewed.",
        )

    def image_upload(self):
        buffer = BytesIO()

        Image.new(
            "RGB",
            (100, 100),
            "white",
        ).save(buffer, format="PNG")

        return SimpleUploadedFile(
            "test-document.png",
            buffer.getvalue(),
            content_type="image/png",
        )

    def upload(self, draft):
        document = upload_property_draft_document(
            actor=self.employee,
            draft_id=draft.pk,
            expected_revision=draft.revision,
            upload=self.image_upload(),
            category="DEED",
        )

        draft.refresh_from_db()

        return document

    def test_employee_creates_draft(self):
        draft = self.create_draft()

        self.assertEqual(draft.status, "DRAFT")
        self.assertEqual(draft.revision, 1)
        self.assertEqual(Property.objects.count(), 0)
        self.assertEqual(draft.history.count(), 1)

    def test_customer_cannot_create_draft(self):
        with self.assertRaises(PermissionDenied):
            self.create_draft(self.customer)

    def test_employee_visibility_is_restricted(self):
        draft = self.create_draft()

        self.assertTrue(
            visible_property_drafts(self.employee)
            .filter(pk=draft.pk).exists()
        )

        self.assertFalse(
            visible_property_drafts(self.other_employee)
            .filter(pk=draft.pk).exists()
        )

        self.assertTrue(
            visible_property_drafts(self.manager)
            .filter(pk=draft.pk).exists()
        )

    def test_employee_edits_own_draft(self):
        draft = self.create_draft()

        updated = edit_property_draft(
            actor=self.employee,
            draft_id=draft.pk,
            expected_revision=draft.revision,
            payload={"project_name": "Updated Project"},
        )

        self.assertEqual(updated.revision, 2)
        self.assertEqual(
            updated.payload["project_name"],
            "Updated Project",
        )

    def test_stale_revision_rejected(self):
        draft = self.create_draft()

        with self.assertRaises(PropertyDraftConflict):
            edit_property_draft(
                actor=self.employee,
                draft_id=draft.pk,
                expected_revision=999,
                payload={"project_name": "Invalid Update"},
            )

    def test_employee_cannot_approve(self):
        draft = self.submit(self.create_draft())

        with self.assertRaises(PermissionDenied):
            self.review(draft, actor=self.employee)

    def test_manager_cannot_approve_own_draft(self):
        draft = self.create_draft(self.manager)
        draft = self.submit(draft, self.manager)

        with self.assertRaises(PermissionDenied):
            self.review(draft)

    def test_manager_approval_creates_property(self):
        draft = self.submit(self.create_draft())
        draft = self.review(draft)

        self.assertEqual(draft.status, "APPROVED")
        self.assertIsNotNone(draft.approved_property)

        record = draft.approved_property

        self.assertEqual(record.monitoring_status, "DRAFT")
        self.assertEqual(record.company_id, self.company.pk)
        self.assertEqual(record.identifiers.count(), 1)

    def test_manager_returns_draft(self):
        draft = self.submit(self.create_draft())
        draft = self.review(draft, "RETURNED")

        self.assertEqual(draft.status, "RETURNED")
        self.assertEqual(Property.objects.count(), 0)

        draft = edit_property_draft(
            actor=self.employee,
            draft_id=draft.pk,
            expected_revision=draft.revision,
            payload={"project_name": "Corrected Project"},
        )

        draft = self.submit(draft)

        self.assertEqual(draft.status, "SUBMITTED")

    def test_manager_rejects_draft(self):
        draft = self.submit(self.create_draft())
        draft = self.review(draft, "REJECTED")

        self.assertEqual(draft.status, "REJECTED")
        self.assertEqual(Property.objects.count(), 0)

    def test_submitted_draft_cannot_be_edited(self):
        draft = self.submit(self.create_draft())

        with self.assertRaises(PropertyDraftConflict):
            edit_property_draft(
                actor=self.employee,
                draft_id=draft.pk,
                expected_revision=draft.revision,
                payload={"project_name": "Unauthorized Change"},
            )

    def test_document_upload(self):
        draft = self.create_draft()
        document = self.upload(draft)

        self.assertEqual(document.category, "DEED")
        self.assertEqual(len(document.sha256), 64)
        self.assertEqual(draft.revision, 2)

    def test_duplicate_document_rejected(self):
        draft = self.create_draft()
        self.upload(draft)

        with self.assertRaises(ValidationError):
            self.upload(draft)

    def test_invalid_document_rejected(self):
        draft = self.create_draft()

        with self.assertRaises(ValidationError):
            upload_property_draft_document(
                actor=self.employee,
                draft_id=draft.pk,
                expected_revision=draft.revision,
                upload=SimpleUploadedFile(
                    "invalid.png",
                    b"not an image",
                ),
                category="DEED",
            )

    def test_document_soft_removal(self):
        draft = self.create_draft()
        document = self.upload(draft)

        remove_property_draft_document(
            actor=self.employee,
            draft_id=draft.pk,
            document_id=document.pk,
            expected_revision=draft.revision,
            reason="Incorrect document uploaded.",
        )

        document.refresh_from_db()

        self.assertIsNotNone(document.removed_at)
        self.assertEqual(document.removed_by, self.employee)

    def test_approval_transfers_document(self):
        draft = self.create_draft()
        document = self.upload(draft)

        draft = self.submit(draft)
        draft = self.review(draft)

        transferred = PropertyDocument.objects.get(
            property=draft.approved_property,
        )

        self.assertEqual(transferred.sha256, document.sha256)

        self.assertEqual(
            bytes(transferred.content),
            bytes(document.content),
        )

    def test_tampered_document_blocks_approval(self):
        draft = self.create_draft()
        document = self.upload(draft)

        draft = self.submit(draft)

        document.content = b"tampered content"
        document.save(update_fields=["content"])

        with self.assertRaises(ValidationError):
            self.review(draft)

        draft.refresh_from_db()

        self.assertEqual(draft.status, "SUBMITTED")
        self.assertEqual(Property.objects.count(), 0)

    def test_repeated_approval_blocked(self):
        draft = self.submit(self.create_draft())
        draft = self.review(draft)

        with self.assertRaises(PropertyDraftConflict):
            self.review(draft)

        self.assertEqual(Property.objects.count(), 1)

    def test_complete_audit_history(self):
        draft = self.create_draft()
        self.upload(draft)
        draft = self.submit(draft)
        draft = self.review(draft)

        actions = list(
            PropertyRegistrationHistory.objects
            .filter(draft=draft)
            .order_by("revision")
            .values_list("action", flat=True)
        )

        self.assertEqual(
            actions,
            [
                "CREATED",
                "DOCUMENT_UPLOADED",
                "SUBMITTED",
                "APPROVED",
            ],
        )
