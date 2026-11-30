import tempfile

from pathlib import Path
from unittest.mock import patch

from django.db import transaction
from django.test import TestCase, override_settings

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.local_pdf_registrar import (
    register_local_pdf,
)

from documents.models import (
    SourceDocument,
    ProcessingDispatch,
)

from sources.models import Source


DISPATCHER = (
    "documents.services.processing_dispatcher"
)

SUBMISSION = (
    DISPATCHER
    + ".submit_processing_dispatch_detailed"
)


class AtomicRegistrationDispatchTests(TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)
        self.media = self.root / "media"

        settings_override = override_settings(
            MEDIA_ROOT=self.media
        )

        settings_override.enable()

        self.addCleanup(
            settings_override.disable
        )

        self.source = Source.objects.create(
            name="Atomic Handover Source",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = CollectionRun.objects.create()

        self.pdf = self.root / "sample.pdf"

        fixture = Path(
            "test_files/sample_multiple_notices.pdf"
        )

        self.pdf.write_bytes(fixture.read_bytes())

    def register(self, **kwargs):

        arguments = {
            "source": self.source,
            "collection_run": self.run,
            "local_pdf_path": self.pdf,
            "title": "Atomic Registration Test",
        }

        arguments.update(kwargs)

        return register_local_pdf(**arguments)

    def test_default_registration_does_not_dispatch(self):

        document, duplicate = self.register()

        self.assertFalse(duplicate)

        self.assertFalse(
            document.processing_dispatches.exists()
        )

    def test_auto_dispatch_creates_pending_request(self):

        with patch(SUBMISSION) as submit:

            document, duplicate = self.register(
                auto_dispatch=True
            )

            self.assertFalse(duplicate)

            dispatch = (
                document.processing_dispatches.get()
            )

            self.assertEqual(
                dispatch.status,
                ProcessingDispatch.Status.PENDING,
            )

            self.assertEqual(
                dispatch.attempt_count, 0
            )

            submit.assert_not_called()

    def test_submission_is_scheduled_after_commit(self):

        with patch(SUBMISSION) as submit:

            submit.return_value = {
                "publication_succeeded": True,
                "current_status": "SUBMITTED",
            }

            with self.captureOnCommitCallbacks(
                execute=False
            ) as callbacks:

                document, _ = self.register(
                    auto_dispatch=True
                )

                submit.assert_not_called()

            self.assertEqual(len(callbacks), 1)

            dispatch = (
                document.processing_dispatches.get()
            )

            callbacks[0]()

            submit.assert_called_once_with(
                dispatch.id
            )

    def test_dispatch_failure_rolls_back_registration(self):

        with patch(
            DISPATCHER + ".create_processing_dispatch",
            side_effect=RuntimeError(
                "Simulated dispatch creation failure"
            ),
        ):

            with self.assertRaises(RuntimeError):

                self.register(auto_dispatch=True)

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(), 0
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(), 0
        )

    def test_blocked_new_dispatch_rolls_back(self):

        with patch(
            DISPATCHER + ".create_processing_dispatch",
            return_value=(None, False),
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "persistent processing dispatch",
            ):

                self.register(auto_dispatch=True)

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(), 0
        )

    def test_outer_transaction_rollback_removes_dispatch(self):

        with patch(SUBMISSION) as submit:

            with self.captureOnCommitCallbacks(
                execute=False
            ) as callbacks:

                with self.assertRaises(RuntimeError):

                    with transaction.atomic():

                        self.register(
                            auto_dispatch=True
                        )

                        raise RuntimeError(
                            "Simulated transaction failure"
                        )

            self.assertEqual(len(callbacks), 0)

            submit.assert_not_called()

        self.assertEqual(
            SourceDocument.objects.count(), 0
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(), 0
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(), 0
        )

    def test_duplicate_reuses_existing_dispatch(self):

        with patch(SUBMISSION):

            first, _ = self.register(
                auto_dispatch=True
            )

            second, duplicate = self.register(
                auto_dispatch=True
            )

        self.assertTrue(duplicate)
        self.assertEqual(first.id, second.id)

        self.assertEqual(
            ProcessingDispatch.objects.count(), 1
        )

    def test_completed_duplicate_is_not_dispatched(self):

        document, _ = self.register()

        document.status = (
            SourceDocument.Status.COMPLETED
        )

        document.save(update_fields=["status"])

        duplicate_document, duplicate = self.register(
            auto_dispatch=True
        )

        self.assertTrue(duplicate)

        self.assertEqual(
            duplicate_document.id,
            document.id,
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(), 0
        )

    def test_downloaded_duplicate_without_dispatch(self):

        first, _ = self.register()

        with patch(SUBMISSION):

            second, duplicate = self.register(
                auto_dispatch=True
            )

        self.assertTrue(duplicate)
        self.assertEqual(first.id, second.id)

        self.assertEqual(
            ProcessingDispatch.objects.count(), 1
        )

    def test_rollback_preserves_pdf_for_safe_reuse(self):

        with patch(
            DISPATCHER + ".create_processing_dispatch",
            side_effect=RuntimeError(
                "Simulated dispatch failure"
            ),
        ):

            with self.assertRaises(RuntimeError):

                self.register(auto_dispatch=True)

        files = list(self.media.rglob("*.pdf"))

        self.assertEqual(len(files), 1)

        self.assertEqual(
            files[0].read_bytes(),
            self.pdf.read_bytes(),
        )

        with patch(SUBMISSION):

            document, duplicate = self.register(
                auto_dispatch=True
            )

        self.assertFalse(duplicate)

        self.assertEqual(
            self.media / document.file_path,
            files[0],
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(), 1
        )
