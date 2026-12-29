from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError
from django.utils import timezone

from collection.models import ScheduledCollectionSource, CollectionRun
from collection.services.collection_requests import create_scheduled_collection_request
from sources.karnataka_catalogue import KARNATAKA_EDITIONS
from sources.models import Source


@override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS={})
class KarnatakaCatalogueTests(TestCase):
    def call_seed(self, *args):
        output = StringIO()
        call_command("seed_karnataka_newspapers", *args, stdout=output)
        return output.getvalue()

    def test_preview_never_writes(self):
        self.assertIn("WOULD ADD INACTIVE", self.call_seed())
        self.assertEqual(Source.objects.count(), 0)

    def test_apply_is_inactive_and_idempotent(self):
        self.call_seed("--apply")
        self.assertEqual(Source.objects.count(), len(KARNATAKA_EDITIONS))
        self.assertEqual(Source.objects.filter(is_active=True).count(), 0)
        self.assertEqual(Source.objects.filter(region="Karnataka").count(), len(KARNATAKA_EDITIONS))
        self.call_seed("--apply")
        self.assertEqual(Source.objects.count(), len(KARNATAKA_EDITIONS))
        self.assertEqual(ScheduledCollectionSource.objects.count(), 0)
        self.assertEqual(CollectionRun.objects.count(), 0)

    def test_existing_source_never_overwritten(self):
        entry = KARNATAKA_EDITIONS[0]
        source = Source.objects.create(
            name=entry.name.upper(), source_type=Source.SourceType.NEWSPAPER,
            is_active=True, access_notes="Existing authorized workflow",
            language="English", region="Existing region",
        )
        self.call_seed("--apply")
        source.refresh_from_db()
        self.assertTrue(source.is_active)
        self.assertEqual(source.access_notes, "Existing authorized workflow")
        self.assertEqual(source.region, "Existing region")
        self.assertEqual(Source.objects.filter(name__iexact=entry.name).count(), 1)

    def test_conflict_rolls_back_apply(self):
        entry = KARNATAKA_EDITIONS[-1]
        Source.objects.create(name=entry.name, source_type=Source.SourceType.COURT)
        with self.assertRaises(CommandError):
            self.call_seed("--apply")
        self.assertEqual(Source.objects.count(), 1)

    def test_seeded_source_cannot_be_scheduled(self):
        self.call_seed("--apply")
        source = Source.objects.get(name=KARNATAKA_EDITIONS[0].name)
        with self.assertRaises(ValidationError):
            create_scheduled_collection_request(source_id=source.pk, publication_date=timezone.localdate())
        self.assertFalse(CollectionRun.objects.exists())
