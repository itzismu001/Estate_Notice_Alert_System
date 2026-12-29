"""On-demand collection request tests. No real provider calls or Celery sends."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TransactionTestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIRequestFactory, force_authenticate

from collection.models import CollectionRun, CollectionRunDocument, ScheduledCollectionSource
from companies.newspaper_collection_api import (
    InternalCollectExtractView, PERMISSIONS, current_date,
)
from documents.models import SourceDocument
from sources.models import Source


@override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS={
    "Times of India Bengaluru": {
        "approved": True,
        "authorization_reference": "Synthetic test only",
        "url_template": "https://publisher.example/editions/{date}.pdf",
    },
})
class CollectExtractTests(TransactionTestCase):
    def setUp(self):
        self.source = Source.objects.create(
            name="Times of India Bengaluru", source_type="NEWSPAPER",
            is_active=True,
        )
        self.schedule = ScheduledCollectionSource.objects.create(
            source=self.source, provider="AUTHORIZED_PDF", is_enabled=True,
        )
        self.manager = get_user_model().objects.create_user(
            username="collection-manager", is_staff=True,
        )
        group, _ = Group.objects.get_or_create(name="EstateGuard Managers")
        for label in PERMISSIONS:
            app, codename = label.split(".")
            group.permissions.add(Permission.objects.get(
                content_type__app_label=app, codename=codename,
            ))
        self.manager.groups.add(group)

        self.employee = get_user_model().objects.create_user(
            username="collection-employee", is_staff=True,
        )
        employee_group, _ = Group.objects.get_or_create(name="EstateGuard Employees")
        employee_group.permissions.add(*group.permissions.all())
        self.employee.groups.add(employee_group)

        self.factory = APIRequestFactory()
        self.view = InternalCollectExtractView.as_view()

    def get(self, user=None):
        request = self.factory.get("/")
        force_authenticate(request, user=user or self.manager)
        return self.view(request)

    def post(self, selections=None, confirm=True, user=None):
        request = self.factory.post("/", {
            "selections": selections if selections is not None else [self.selection()],
            "confirm": confirm,
        }, format="json")
        force_authenticate(request, user=user or self.manager)
        return self.view(request)

    def selection(self, **kwargs):
        return {
            "schedule_id": self.schedule.pk,
            "publication_date": current_date(self.schedule).isoformat(),
            **kwargs,
        }

    def mock_publish(self, dispatch_id, task):
        from collection.models import CollectionDispatch

        dispatch = CollectionDispatch.objects.get(pk=dispatch_id)
        return dispatch, True

    def test_route_and_readiness(self):
        self.assertIs(
            resolve("/api/v1/internal/collect-extract/").func.cls,
            InternalCollectExtractView,
        )
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        by_name = {row["name"]: row for row in response.data["editions"]}
        self.assertTrue(by_name[self.source.name]["can_collect"])
        self.assertFalse(by_name["Vishwavani Bengaluru"]["can_collect"])

    def test_manager_only_even_with_employee_permissions(self):
        self.assertEqual(self.get(self.employee).status_code, 403)
        self.assertEqual(self.post(user=self.employee).status_code, 403)
        self.assertFalse(CollectionRun.objects.exists())

    @patch("companies.newspaper_collection_api.publish_collection_dispatch")
    def test_start_and_duplicate_are_persistent(self, publish):
        publish.side_effect = self.mock_publish
        result = self.post()
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.data["results"][0]["outcome"], "SUBMITTED")
        run = CollectionRun.objects.get(scheduled_source=self.schedule)
        self.assertEqual(run.scheduled_local_date, current_date(self.schedule))
        self.assertEqual(run.request_payload["provider"], "AUTHORIZED_PDF")
        self.assertEqual(self.post().data["results"][0]["outcome"], "EXISTING_RUN")
        self.assertEqual(CollectionRun.objects.count(), 1)
        self.assertEqual(publish.call_count, 1)

    @patch("companies.newspaper_collection_api.publish_collection_dispatch")
    def test_reject_disabled_source_and_stale_date(self, publish):
        yesterday = current_date(self.schedule) - timedelta(days=1)
        self.assertEqual(self.post([self.selection(publication_date=yesterday.isoformat())]).status_code, 400)
        self.schedule.is_enabled = False
        self.schedule.save(update_fields=["is_enabled"])
        self.assertEqual(self.post().status_code, 400)
        self.assertFalse(CollectionRun.objects.exists())
        publish.assert_not_called()

    @patch("companies.newspaper_collection_api.publish_collection_dispatch")
    def test_invalid_selection_blocks_entire_request(self, publish):
        self.assertEqual(self.post(confirm=False).status_code, 400)
        self.assertEqual(self.post([self.selection(), self.selection()]).status_code, 400)
        self.assertEqual(self.post([self.selection(), self.selection(schedule_id=999999)]).status_code, 400)
        self.assertFalse(CollectionRun.objects.exists())
        publish.assert_not_called()

    @override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS={})
    @patch("companies.newspaper_collection_api.publish_collection_dispatch")
    def test_unapproved_feed_is_unavailable(self, publish):
        row = next(row for row in self.get().data["editions"] if row["name"] == self.source.name)
        self.assertFalse(row["can_collect"])
        self.assertEqual(self.post().status_code, 400)
        publish.assert_not_called()

    @patch("companies.newspaper_collection_api.publish_collection_dispatch")
    def test_progress_reports_separate_extraction_state(self, publish):
        publish.side_effect = self.mock_publish
        self.assertEqual(self.post().status_code, 202)
        run = CollectionRun.objects.get(scheduled_source=self.schedule)
        document = SourceDocument.objects.create(
            source=self.source, title="Synthetic edition", status="PROCESSING",
            publication_date=current_date(self.schedule),
        )
        CollectionRunDocument.objects.create(collection_run=run, document=document)
        CollectionRun.objects.filter(pk=run.pk).update(status="COMPLETED")
        row = next(row for row in self.get().data["editions"] if row["name"] == self.source.name)
        self.assertEqual(row["run"]["status"], "COMPLETED")
        self.assertEqual(row["run"]["documents"][0]["status"], "PROCESSING")
        self.assertFalse(row["can_collect"])
