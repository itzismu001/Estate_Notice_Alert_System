from django.contrib import admin
from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from sources.models import Source


class CollectionAdminProtectionTests(TestCase):

    def setUp(self):

        self.factory = RequestFactory()

        self.user = User.objects.create_superuser(
            username="collection_protection_admin",
            password="testpassword123",
        )

        self.request = self.factory.get("/admin/")
        self.request.user = self.user

        self.source = Source.objects.create(
            name="Admin Protection Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = create_manual_collection_request([
            {
                "source_id": self.source.id,
                "pdf_url": "https://example.com/sample.pdf",
                "title": "Admin Protection Newspaper",
            }
        ])

        self.run_admin = admin.site._registry[
            CollectionRun
        ]

        self.link_admin = admin.site._registry[
            CollectionRunDocument
        ]

    def test_collection_history_is_viewable(self):

        self.assertTrue(
            self.run_admin.has_view_permission(
                self.request,
                self.run,
            )
        )

    def test_collection_creation_is_disabled(self):

        self.assertFalse(
            self.run_admin.has_add_permission(
                self.request
            )
        )

    def test_collection_modification_is_disabled(self):

        self.assertFalse(
            self.run_admin.has_change_permission(
                self.request,
                self.run,
            )
        )

    def test_collection_deletion_is_disabled(self):

        self.assertFalse(
            self.run_admin.has_delete_permission(
                self.request,
                self.run,
            )
        )

    def test_request_payload_is_excluded(self):

        self.assertIn(
            "request_payload",
            self.run_admin.get_exclude(
                self.request,
                self.run,
            ),
        )

    def test_collection_bulk_actions_are_disabled(self):

        self.assertEqual(
            self.run_admin.get_actions(self.request),
            {},
        )

    def test_document_association_creation_disabled(self):

        self.assertFalse(
            self.link_admin.has_add_permission(
                self.request
            )
        )

    def test_document_association_modification_disabled(self):

        self.assertFalse(
            self.link_admin.has_change_permission(
                self.request
            )
        )

    def test_document_association_deletion_disabled(self):

        self.assertFalse(
            self.link_admin.has_delete_permission(
                self.request
            )
        )

    def test_document_association_view_allowed(self):

        self.assertTrue(
            self.link_admin.has_view_permission(
                self.request
            )
        )
