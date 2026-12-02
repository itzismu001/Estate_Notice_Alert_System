from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase

from rest_framework.exceptions import ValidationError

from collection.models import CollectionRun

from collection.services.collection_requests import (
    create_manual_collection_request,
    create_scheduled_collection_request,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from sources.models import Source


class CollectionRequestTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.pdf_list = [
            {
                "source_id": self.source.id,
                "pdf_url": (
                    "https://example.com/sample.pdf"
                ),
                "title": "Sample Newspaper",
                "publication_date": "2026-12-01",
            }
        ]

    def test_legacy_defaults(self):

        run = CollectionRun.objects.create()

        self.assertEqual(
            run.request_type,
            "LEGACY",
        )

        self.assertIsNone(
            run.request_payload,
        )

        self.assertEqual(
            run.request_schema_version,
            0,
        )

        self.assertIsNone(
            run.execution_started_at,
        )

    def test_manual_request_is_persisted(self):

        run = create_manual_collection_request(
            self.pdf_list
        )

        run.refresh_from_db()

        self.assertEqual(
            run.status,
            "PENDING",
        )

        self.assertEqual(
            run.request_type,
            "MANUAL",
        )

        self.assertEqual(
            run.request_schema_version,
            1,
        )

        self.assertEqual(
            run.request_payload["pdf_list"],
            self.pdf_list,
        )

        self.assertEqual(
            run.request_payload["schema_version"],
            1,
        )

    def test_manual_date_is_normalized(self):

        self.pdf_list[0]["publication_date"] = (
            date(2026, 12, 1)
        )

        run = create_manual_collection_request(
            self.pdf_list
        )

        self.assertEqual(
            run.request_payload["pdf_list"][0][
                "publication_date"
            ],
            "2026-12-01",
        )

    def test_optional_publication_date(self):

        del self.pdf_list[0]["publication_date"]

        run = create_manual_collection_request(
            self.pdf_list
        )

        self.assertIsNone(
            run.request_payload["pdf_list"][0][
                "publication_date"
            ]
        )

    def test_empty_manual_request_rejected(self):

        with self.assertRaises(ValidationError):

            create_manual_collection_request([])

        self.assertEqual(
            CollectionRun.objects.count(),
            0,
        )

    def test_invalid_source_rejected(self):

        self.pdf_list[0]["source_id"] = 99999999

        with self.assertRaises(ValidationError):

            create_manual_collection_request(
                self.pdf_list
            )

        self.assertEqual(
            CollectionRun.objects.count(),
            0,
        )

    def test_inactive_source_rejected(self):

        self.source.is_active = False

        self.source.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(ValidationError):

            create_manual_collection_request(
                self.pdf_list
            )

    def test_invalid_date_rejected(self):

        self.pdf_list[0]["publication_date"] = (
            "invalid-date"
        )

        with self.assertRaises(ValidationError):

            create_manual_collection_request(
                self.pdf_list
            )

    def test_scheduled_request_is_persisted(self):

        run = create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=date(2026, 12, 1),
        )

        run.refresh_from_db()

        self.assertEqual(
            run.status,
            "PENDING",
        )

        self.assertEqual(
            run.request_type,
            "SCHEDULED",
        )

        self.assertEqual(
            run.request_payload,
            {
                "schema_version": 1,
                "request_type": "SCHEDULED",
                "provider": "INDUPAPER",
                "source_id": self.source.id,
                "publication_date": "2026-12-01",
            },
        )

    def test_scheduled_invalid_source_rejected(self):

        with self.assertRaises(ValidationError):

            create_scheduled_collection_request(
                source_id=99999999,
                publication_date=date(2026, 12, 1),
            )

    def test_scheduled_invalid_date_rejected(self):

        with self.assertRaises(ValidationError):

            create_scheduled_collection_request(
                source_id=self.source.id,
                publication_date="2026-12-01",
            )

    def test_manual_request_requires_payload(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                CollectionRun.objects.create(
                    request_type="MANUAL",
                    request_schema_version=1,
                    request_payload=None,
                )

    def test_legacy_request_cannot_have_payload(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                CollectionRun.objects.create(
                    request_type="LEGACY",
                    request_payload={
                        "test": True,
                    },
                )

    def test_version_zero_rejected_for_manual(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                CollectionRun.objects.create(
                    request_type="MANUAL",
                    request_schema_version=0,
                    request_payload={
                        "test": True,
                    },
                )

    def test_claim_records_execution_start(self):

        run = create_manual_collection_request(
            self.pdf_list
        )

        self.assertIsNone(
            run.execution_started_at,
        )

        run, claimed = claim_collection_run(
            run.id
        )

        self.assertTrue(claimed)

        self.assertIsNotNone(
            run.execution_started_at,
        )

    def test_duplicate_claim_preserves_timestamp(self):

        run = create_manual_collection_request(
            self.pdf_list
        )

        first, claimed = claim_collection_run(
            run.id
        )

        self.assertTrue(claimed)

        second, claimed = claim_collection_run(
            run.id
        )

        self.assertFalse(claimed)

        self.assertEqual(
            first.execution_started_at,
            second.execution_started_at,
        )

    def test_claim_preserves_request_payload(self):

        run = create_manual_collection_request(
            self.pdf_list
        )

        original_payload = run.request_payload

        claim_collection_run(run.id)

        run.refresh_from_db()

        self.assertEqual(
            run.request_payload,
            original_payload,
        )
