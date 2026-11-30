from django.db import IntegrityError, transaction
from django.test import TestCase

from documents.models import SourceDocument
from sources.models import Source


class DocumentHashConstraintTests(TestCase):

    def setUp(self):
        self.source = Source.objects.create(
            name="Hash Constraint Test Source",
            source_type=Source.SourceType.NEWSPAPER,
        )

        self.other_source = Source.objects.create(
            name="Second Hash Constraint Source",
            source_type=Source.SourceType.NEWSPAPER,
        )

    def create_document(self, file_hash="", source=None):
        return SourceDocument.objects.create(
            source=source or self.source,
            title="Hash Constraint Test Document",
            file_hash=file_hash,
        )

    def test_nonempty_hash_is_allowed(self):
        document = self.create_document("a" * 64)

        self.assertEqual(document.file_hash, "a" * 64)

    def test_duplicate_hash_is_rejected(self):
        self.create_document("a" * 64)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_document("a" * 64)

        self.assertEqual(
            SourceDocument.objects.filter(
                file_hash="a" * 64
            ).count(),
            1,
        )

    def test_different_hashes_are_allowed(self):
        self.create_document("a" * 64)
        self.create_document("b" * 64)

        self.assertEqual(
            SourceDocument.objects.count(),
            2,
        )

    def test_multiple_empty_hashes_are_allowed(self):
        self.create_document()
        self.create_document()

        self.assertEqual(
            SourceDocument.objects.filter(
                file_hash=""
            ).count(),
            2,
        )

    def test_duplicate_hash_across_sources_is_rejected(self):
        self.create_document("a" * 64)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_document(
                    "a" * 64,
                    source=self.other_source,
                )

        self.assertEqual(
            SourceDocument.objects.filter(
                file_hash="a" * 64
            ).count(),
            1,
        )

    def test_updating_to_existing_hash_is_rejected(self):
        self.create_document("a" * 64)
        pending = self.create_document()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                pending.file_hash = "a" * 64
                pending.save(
                    update_fields=["file_hash"]
                )

        pending.refresh_from_db()

        self.assertEqual(pending.file_hash, "")
