import hashlib
import tempfile

from datetime import date
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.local_pdf_registrar import (
    register_local_pdf,
)

from documents.models import SourceDocument
from sources.models import Source


class SharedPDFRegistrationTests(TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.root = Path(self.temp_dir.name)
        self.media = self.root / "media"

        self.settings_override = override_settings(
            MEDIA_ROOT=self.media
        )

        self.settings_override.enable()

        self.addCleanup(
            self.settings_override.disable
        )

        self.source = Source.objects.create(
            name="Shared Registration Source",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = CollectionRun.objects.create()

        self.pdf = self.root / "sample.pdf"
        self.content = b"%PDF-1.4\nRegistration test"

        self.pdf.write_bytes(self.content)

    def register(self, run=None, **kwargs):

        arguments = {
            "source": self.source,
            "collection_run": run or self.run,
            "local_pdf_path": self.pdf,
            "title": "Registration Test PDF",
        }

        arguments.update(kwargs)

        return register_local_pdf(**arguments)

    def test_registration_preserves_input_file(self):

        document, duplicate = self.register()

        self.assertFalse(duplicate)
        self.assertTrue(self.pdf.exists())

        self.assertEqual(
            (self.media / document.file_path).read_bytes(),
            self.content,
        )

    def test_registered_hash_matches_content(self):

        document, _ = self.register()

        self.assertEqual(
            document.file_hash,
            hashlib.sha256(self.content).hexdigest(),
        )

    def test_duplicate_across_collection_runs(self):

        first, _ = self.register()

        second_run = CollectionRun.objects.create()

        second, duplicate = self.register(
            run=second_run
        )

        self.assertTrue(duplicate)
        self.assertEqual(first.id, second.id)

        self.assertEqual(
            SourceDocument.objects.count(), 1
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(), 2
        )

    def test_duplicate_same_run_has_one_link(self):

        self.register()
        self.register()

        self.assertEqual(
            CollectionRunDocument.objects.count(), 1
        )

    def test_duplicate_across_storage_months(self):

        first, _ = self.register(
            publication_date=date(2026, 10, 1)
        )

        second, duplicate = self.register(
            publication_date=date(2026, 11, 1)
        )

        self.assertTrue(duplicate)
        self.assertEqual(first.id, second.id)
        self.assertEqual(first.file_path, second.file_path)

        self.assertEqual(
            len(list(self.media.rglob("*.pdf"))),
            1,
        )

    def test_missing_canonical_file_is_restored(self):

        document, _ = self.register()

        final_path = self.media / document.file_path
        final_path.unlink()

        duplicate_document, duplicate = self.register()

        self.assertTrue(duplicate)

        self.assertEqual(
            duplicate_document.id, document.id
        )

        self.assertEqual(
            final_path.read_bytes(),
            self.content,
        )

    def test_corrupted_existing_file_is_not_overwritten(self):

        document, _ = self.register()

        final_path = self.media / document.file_path
        final_path.write_bytes(b"Corrupted content")

        with self.assertRaisesRegex(
            RuntimeError,
            "SHA256 mismatch",
        ):
            self.register()

        self.assertEqual(
            final_path.read_bytes(),
            b"Corrupted content",
        )

        self.assertEqual(
            SourceDocument.objects.count(), 1
        )

    def test_temporary_files_are_removed(self):

        self.register()
        self.register()

        self.assertEqual(
            list(self.media.rglob("*.part")),
            [],
        )

    def test_invalid_pdf_is_rejected(self):

        self.pdf.write_bytes(b"Invalid content")

        with self.assertRaises(ValueError):
            self.register()

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

    def test_link_failure_rolls_back_database(self):

        with patch(
            "collection.services.pdf_registration.os.link",
            side_effect=OSError("Simulated storage failure"),
        ):

            with self.assertRaises(OSError):
                self.register()

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(), 0
        )

        self.assertEqual(
            list(self.media.rglob("*.part")),
            [],
        )

    def test_database_failure_preserves_installed_file(self):

        with patch(
            "collection.services.pdf_registration."
            "CollectionRunDocument.objects.get_or_create",
            side_effect=RuntimeError(
                "Simulated database failure"
            ),
        ):

            with self.assertRaises(RuntimeError):
                self.register()

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

        files = list(self.media.rglob("*.pdf"))

        self.assertEqual(len(files), 1)

        self.assertEqual(
            files[0].read_bytes(),
            self.content,
        )

        document, duplicate = self.register()

        self.assertFalse(duplicate)

        self.assertEqual(
            (self.media / document.file_path).read_bytes(),
            self.content,
        )

        self.assertEqual(
            SourceDocument.objects.count(), 1
        )

    def test_registration_does_not_dispatch_processing(self):

        document, _ = self.register()

        self.assertFalse(
            document.processing_dispatches.exists()
        )

        self.assertFalse(
            document.processing_jobs.exists()
        )
