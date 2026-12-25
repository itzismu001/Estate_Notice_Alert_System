from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from io import BytesIO, StringIO
from unittest.mock import patch

from PIL import Image

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connections, close_old_connections
from django.test import TransactionTestCase

from rest_framework.exceptions import ValidationError

from companies.models import Company

from properties.models import (
    Property,
    PropertyRegistrationDraft,
)

from properties.services.property_drafts import (
    PropertyDraftConflict,
    create_property_draft,
    submit_property_draft,
    review_property_draft,
    upload_property_draft_document,
)


class PropertyDraftSafetyTests(TransactionTestCase):

    def setUp(self):

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        employee_group = Group.objects.get(
            name="EstateGuard Employees"
        )

        manager_group = Group.objects.get(
            name="EstateGuard Managers"
        )

        self.employee = User.objects.create_user(
            username="safety_employee",
            is_staff=True,
        )

        self.employee.groups.add(employee_group)

        self.manager = User.objects.create_user(
            username="safety_manager",
            is_staff=True,
        )

        self.manager.groups.add(manager_group)

        self.second_manager = User.objects.create_user(
            username="safety_second_manager",
            is_staff=True,
        )

        self.second_manager.groups.add(manager_group)

        self.company = Company.objects.create(
            company_code="SAFETY-COMP-001",
            name="Safety Test Company",
            status="ACTIVE",
            created_by=self.manager,
        )

        self.draft = create_property_draft(
            actor=self.employee,
            company_id=self.company.pk,
            payload={
                "property_code": "SAFETY-PROP-001",
                "project_name": "Safety Test Project",
                "property_type": "RESIDENTIAL",
                "state": "Karnataka",
                "district": "Bengaluru Rural",
                "taluk": "Devanahalli",
                "village": "Test Village",
                "current_owner": "Safety Test Company",
                "identifiers": [
                    {
                        "identifier_type": "SURVEY",
                        "value": "124",
                    }
                ],
            },
        )

    def submit(self):

        self.draft = submit_property_draft(
            actor=self.employee,
            draft_id=self.draft.pk,
            expected_revision=self.draft.revision,
        )

    def upload(self, index):

        buffer = BytesIO()

        Image.new(
            "RGB",
            (100, 100),
            (index % 256, 100, 200),
        ).save(buffer, format="PNG")

        document = upload_property_draft_document(
            actor=self.employee,
            draft_id=self.draft.pk,
            expected_revision=self.draft.revision,
            upload=SimpleUploadedFile(
                f"document-{index}.png",
                buffer.getvalue(),
                content_type="image/png",
            ),
            category="DEED",
        )

        self.draft.refresh_from_db()

        return document

    def test_simultaneous_manager_approval(self):

        self.submit()

        draft_id = self.draft.pk
        revision = self.draft.revision
        barrier = Barrier(2)

        def approve(user_id):

            close_old_connections()

            try:
                actor = get_user_model().objects.get(
                    pk=user_id
                )

                barrier.wait(timeout=10)

                try:
                    review_property_draft(
                        actor=actor,
                        draft_id=draft_id,
                        expected_revision=revision,
                        decision="APPROVED",
                        reason="Concurrent approval validation.",
                    )

                    return "APPROVED"

                except PropertyDraftConflict:
                    return "CONFLICT"

            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:

            first = executor.submit(
                approve, self.manager.pk
            )

            second = executor.submit(
                approve, self.second_manager.pk
            )

            results = [
                first.result(timeout=30),
                second.result(timeout=30),
            ]

        self.assertCountEqual(
            results,
            ["APPROVED", "CONFLICT"],
        )

        self.assertEqual(Property.objects.count(), 1)

        draft = PropertyRegistrationDraft.objects.get(
            pk=draft_id
        )

        self.assertEqual(draft.status, "APPROVED")

        self.assertEqual(
            draft.history.filter(action="APPROVED").count(),
            1,
        )

    def test_manager_without_permissions_cannot_approve(self):

        self.submit()

        self.manager.groups.get(
            name="EstateGuard Managers"
        ).permissions.clear()

        with self.assertRaises(PermissionDenied):

            review_property_draft(
                actor=self.manager,
                draft_id=self.draft.pk,
                expected_revision=self.draft.revision,
                decision="APPROVED",
                reason="Permission validation.",
            )

        self.assertEqual(Property.objects.count(), 0)

        self.draft.refresh_from_db()

        self.assertEqual(self.draft.status, "SUBMITTED")

    def test_document_count_limit(self):

        with patch(
            "properties.services.property_drafts."
            "MAX_DRAFT_DOCUMENTS",
            2,
        ):

            self.upload(1)
            self.upload(2)

            with self.assertRaises(ValidationError):
                self.upload(3)

        self.assertEqual(
            self.draft.supporting_documents.filter(
                removed_at__isnull=True
            ).count(),
            2,
        )

    def test_aggregate_document_size_limit(self):

        document = self.upload(1)

        with patch(
            "properties.services.property_drafts."
            "MAX_DRAFT_DOCUMENT_BYTES",
            document.size_bytes,
        ):

            with self.assertRaises(ValidationError):
                self.upload(2)

        self.assertEqual(
            self.draft.supporting_documents.filter(
                removed_at__isnull=True
            ).count(),
            1,
        )
