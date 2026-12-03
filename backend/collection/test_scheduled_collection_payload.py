from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_requests import (
    create_scheduled_collection_request,
)

from collection.services.collection_payload_loader import (
    CollectionPayloadError,
    load_scheduled_collection_payload,
)

from sources.models import Source


class ScheduledCollectionPayloadTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            region="Delhi",
            language="English",
            is_active=True,
        )

        self.publication_date = timezone.localdate()

        self.run = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=self.publication_date,
        )

    def update_payload(self, **changes):

        payload = dict(self.run.request_payload)

        payload.update(changes)

        self.run.request_payload = payload

        self.run.save(
            update_fields=["request_payload"]
        )

    def test_valid_scheduled_payload(self):

        payload = load_scheduled_collection_payload(
            self.run
        )

        self.assertEqual(
            payload,
            {
                "schema_version": 1,
                "request_type": "SCHEDULED",
                "provider": "INDUPAPER",
                "source_id": self.source.id,
                "publication_date": (
                    self.publication_date.isoformat()
                ),
            },
        )

    def test_legacy_request_rejected(self):

        legacy = CollectionRun.objects.create()

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(legacy)

    def test_unsupported_model_schema_rejected(self):

        self.run.request_schema_version = 2

        self.run.save(
            update_fields=["request_schema_version"]
        )

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_invalid_payload_structure_rejected(self):

        self.run.request_payload = []

        self.run.save(
            update_fields=["request_payload"]
        )

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_payload_schema_mismatch_rejected(self):

        self.update_payload(schema_version=2)

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_boolean_schema_version_rejected(self):

        self.update_payload(schema_version=True)

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_payload_request_type_mismatch_rejected(self):

        self.update_payload(request_type="MANUAL")

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_unknown_provider_rejected(self):

        self.update_payload(provider="UNKNOWN")

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_invalid_source_id_rejected(self):

        for source_id in [0, -1, True, "1", None]:

            with self.subTest(source_id=source_id):

                self.update_payload(source_id=source_id)

                with self.assertRaises(CollectionPayloadError):
                    load_scheduled_collection_payload(self.run)

    def test_missing_source_rejected(self):

        self.update_payload(
            source_id=self.source.id + 999999
        )

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_inactive_source_rejected(self):

        self.source.is_active = False

        self.source.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_unsupported_newspaper_rejected(self):

        self.source.name = "Unsupported Newspaper"

        self.source.save(
            update_fields=["name"]
        )

        with self.assertRaises(CollectionPayloadError):
            load_scheduled_collection_payload(self.run)

    def test_invalid_publication_date_rejected(self):

        for value in [
            None,
            123,
            "",
            "2026-02-30",
            "20261201",
            "01-12-2026",
        ]:

            with self.subTest(value=value):

                self.update_payload(
                    publication_date=value
                )

                with self.assertRaises(CollectionPayloadError):
                    load_scheduled_collection_payload(self.run)

    def test_original_historical_date_preserved(self):

        original_date = (
            self.publication_date - timedelta(days=1)
        )

        self.update_payload(
            publication_date=original_date.isoformat()
        )

        payload = load_scheduled_collection_payload(
            self.run
        )

        self.assertEqual(
            payload["publication_date"],
            original_date.isoformat(),
        )

    def test_loader_does_not_modify_database(self):

        original_payload = dict(
            self.run.request_payload
        )

        load_scheduled_collection_payload(self.run)

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.request_payload,
            original_payload,
        )

        self.assertEqual(
            self.run.status,
            CollectionRun.Status.PENDING,
        )

        self.assertIsNone(
            self.run.execution_started_at
        )
