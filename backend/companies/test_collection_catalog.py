from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from collection.models import ScheduledCollectionSource
from sources.models import Source


@override_settings(CELERY_BEAT_SCHEDULE={})
class CatalogTests(TestCase):
    sources = "/api/v1/internal/newspaper-sources/"
    schedules = "/api/v1/internal/collection-schedules/"

    def setUp(self):
        self.source = Source.objects.create(
            name="Hindustan Times Delhi", source_type="NEWSPAPER",
            access_notes="private", website_url="https://example.invalid",
        )
        Source.objects.create(name="Test court", source_type="COURT")

    def login(self, group=None, owner=False):
        user = get_user_model().objects.create_user(
            username="catalog_test", is_staff=bool(group or owner), is_superuser=owner
        )
        if group:
            user.groups.add(Group.objects.get_or_create(name=group)[0])
            user.user_permissions.add(Permission.objects.get(
                content_type__app_label="sources", codename="view_source"
            ))
        self.client.force_login(user)
        return user

    def test_anonymous_and_customer(self):
        for url in (self.sources, self.schedules):
            self.assertIn(self.client.get(url).status_code, (401, 403))
        self.login()
        for url in (self.sources, self.schedules):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_employee(self):
        self.login("EstateGuard Employees")
        result = self.client.get(self.sources)
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result["Cache-Control"])
        self.assertEqual(result.json()["count"], 1)
        self.assertEqual(set(result.json()["results"][0]),
                         {"id", "name", "region", "language", "is_active"})
        self.assertEqual(self.client.get(self.schedules).status_code, 403)

    def test_manager(self):
        user = self.login("EstateGuard Managers")
        user.user_permissions.add(Permission.objects.get(
            content_type__app_label="collection", codename="view_scheduledcollectionsource"
        ))
        self.assertEqual(self.client.get(self.sources).status_code, 200)
        self.assertEqual(self.client.get(self.schedules).status_code, 403)

    def test_owner_read_only(self):
        self.login(owner=True)
        self.assertEqual(self.client.get(self.schedules).json()["count"], 0)
        ScheduledCollectionSource.objects.create(source=self.source, is_enabled=False)
        response = self.client.get(self.schedules)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(response.json()["beat_configured"])
        self.assertFalse(response.json()["results"][0]["is_enabled"])
        for url in (self.sources, self.schedules):
            for verb in ("post", "patch", "delete"):
                self.assertIn(getattr(self.client, verb)(url).status_code, (403, 405))
        self.assertEqual(ScheduledCollectionSource.objects.count(), 1)
