from datetime import time

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from django.utils import timezone

from collection.models import CollectionRun, ScheduledCollectionSource
from collection.services.collection_requests import create_scheduled_collection_request
from sources.models import Source


class ScheduledCollectionSourceTests(TestCase):
    def setUp(self):
        self.source = Source.objects.create(name="Hindustan Times Delhi", source_type=Source.SourceType.NEWSPAPER, is_active=True)

    def test_database_configuration_defaults_to_supported_indupaper_source(self):
        schedule = ScheduledCollectionSource.objects.create(source=self.source)
        self.assertEqual(schedule.provider, ScheduledCollectionSource.Provider.INDUPAPER)
        self.assertEqual(schedule.timezone, "Asia/Kolkata")
        self.assertEqual(schedule.collection_time.hour, 6)
        self.assertEqual(schedule.collection_time.minute, 0)
        self.assertTrue(schedule.is_enabled)

    def test_scheduler_request_is_deduplicated_by_source_and_local_date(self):
        schedule = ScheduledCollectionSource.objects.create(source=self.source)
        day = timezone.localdate()
        first = create_scheduled_collection_request(source_id=self.source.id, publication_date=day, schedule_id=schedule.id)
        second = create_scheduled_collection_request(source_id=self.source.id, publication_date=day, schedule_id=schedule.id)
        self.assertEqual(first.id, second.id)
        self.assertEqual(CollectionRun.objects.filter(scheduled_source=schedule, scheduled_local_date=day).count(), 1)

    def test_source_specific_validation_rejects_unimplemented_provider(self):
        schedule = ScheduledCollectionSource(source=self.source, provider="OTHER")
        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_invalid_timezone_is_rejected(self):
        schedule = ScheduledCollectionSource(source=self.source, timezone="Not/A_Zone")
        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_disabled_schedule_cannot_create_requests(self):
        schedule = ScheduledCollectionSource.objects.create(source=self.source, is_enabled=False)
        with self.assertRaises(Exception):
            create_scheduled_collection_request(source_id=self.source.id, publication_date=timezone.localdate(), schedule_id=schedule.id)

    def test_scheduling_api_is_administrator_only(self):
        admin = User.objects.create_user(username="schedule-admin", password="secret", is_staff=True, is_superuser=True)
        customer = User.objects.create_user(username="schedule-customer", password="secret")
        payload = {"source": self.source.id, "provider": "INDUPAPER", "collection_time": "06:00:00", "timezone": "Asia/Kolkata", "is_enabled": True}
        client = APIClient()
        client.force_authenticate(customer)
        self.assertEqual(client.post("/api/v1/scheduled-collection-sources/", payload, format="json").status_code, 403)
        client.force_authenticate(admin)
        self.assertEqual(client.post("/api/v1/scheduled-collection-sources/", payload, format="json").status_code, 201)
