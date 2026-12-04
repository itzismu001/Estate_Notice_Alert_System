from collection.test_execution_attempt_helpers import simulate_replacement_attempt

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.test import TestCase, TransactionTestCase
from django.db import transaction
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from collection.services.registration_ownership import (
    lock_registration_owner,
)

from collection.services.pdf_registration import (
    register_pdf_file,
)

from documents.models import (
    SourceDocument,
    ProcessingDispatch,
)

from sources.models import Source


class RegistrationOwnershipTests(TestCase):

    def setUp(self):

        directory = TemporaryDirectory()

        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)

        self.media = self.root / "media"

        self.settings_override = self.settings(
            MEDIA_ROOT=self.media
        )

        self.settings_override.enable()

        self.addCleanup(
            self.settings_override.disable
        )

        self.pdf = self.root / "sample.pdf"

        self.pdf.write_bytes(
            b"%PDF-1.4\nRegistration ownership test\n"
        )

        self.source = Source.objects.create(
            name="Registration Ownership Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

    def register(self, **overrides):

        arguments = {
            "source": self.source,
            "collection_run": self.run,
            "input_path": self.pdf,
            "title": "Ownership Test PDF",
            "execution_token": self.token,
        }

        arguments.update(overrides)

        return register_pdf_file(**arguments)

    def assert_rejected(self, **overrides):

        before = (
            SourceDocument.objects.count(),
            CollectionRunDocument.objects.count(),
            ProcessingDispatch.objects.count(),
        )

        permanent_before = set(
            self.media.rglob("*.pdf")
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register(**overrides)

        after = (
            SourceDocument.objects.count(),
            CollectionRunDocument.objects.count(),
            ProcessingDispatch.objects.count(),
        )

        self.assertEqual(before, after)

        self.assertEqual(
            permanent_before,
            set(self.media.rglob("*.pdf")),
        )

        self.assertFalse(
            list(self.media.rglob("*.part"))
        )

        self.assertTrue(self.pdf.exists())

    def test_valid_owner_can_register(self):

        document, duplicate = self.register()

        self.assertFalse(duplicate)

        self.assertTrue(
            CollectionRunDocument.objects.filter(
                collection_run=self.run,
                document=document,
            ).exists()
        )

        self.assertTrue(
            (self.media / document.file_path).is_file()
        )

    def test_missing_token_rejected(self):

        self.assert_rejected(
            execution_token=None
        )

    def test_incorrect_token_rejected(self):

        self.assert_rejected(
            execution_token=uuid4()
        )

    def test_string_token_rejected(self):

        self.assert_rejected(
            execution_token=str(self.token)
        )

    def test_revoked_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            ownership_revoked_at=timezone.now()
        )

        self.assert_rejected()

    def test_replaced_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            execution_token=uuid4()
        )

        self.assert_rejected()

    def test_replacement_owner_can_register(self):

        replacement_token = uuid4()

        simulate_replacement_attempt(
            self.run.id,
            replacement_token,
        )

        self.assert_rejected()

        document, duplicate = self.register(
            execution_token=replacement_token
        )

        self.assertFalse(duplicate)

        self.assertIsNotNone(document.pk)

    def test_terminal_collection_rejected(self):

        for status in [
            "COMPLETED",
            "FAILED",
            "PARTIAL",
        ]:

            with self.subTest(status=status):

                CollectionRun.objects.filter(
                    pk=self.run.id
                ).update(status=status)

                self.assert_rejected()

                self.assert_rejected(
                    execution_token=None
                )

    def test_previously_claimed_pending_run_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            status=CollectionRun.Status.PENDING,
            execution_token=None,
        )

        self.assert_rejected(
            execution_token=None
        )

    def test_untracked_running_run_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.id
        ).update(
            execution_token=None
        )

        self.assert_rejected(
            execution_token=None
        )

    def test_unclaimed_legacy_registration_allowed(self):

        legacy_run = CollectionRun.objects.create()

        document, duplicate = self.register(
            collection_run=legacy_run,
            execution_token=None,
        )

        self.assertFalse(duplicate)

        self.assertTrue(
            CollectionRunDocument.objects.filter(
                collection_run=legacy_run,
                document=document,
            ).exists()
        )

    def test_persistent_pending_request_rejected(self):

        pending_run = create_manual_collection_request(
            [
                {
                    "source_id": self.source.id,
                    "pdf_url": (
                        "https://example.com/newspaper.pdf"
                    ),
                    "title": "Pending request",
                }
            ]
        )

        self.assert_rejected(
            collection_run=pending_run,
            execution_token=None,
        )

    def test_valid_duplicate_registration(self):

        first, duplicate = self.register()

        self.assertFalse(duplicate)

        second, duplicate = self.register()

        self.assertTrue(duplicate)

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            SourceDocument.objects.count(),
            1,
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(),
            1,
        )

    def test_invalid_owner_cannot_link_duplicate(self):

        standalone = CollectionRun.objects.create()

        self.register(
            collection_run=standalone,
            execution_token=None,
        )

        self.assert_rejected(
            execution_token=uuid4()
        )

        self.assertFalse(
            CollectionRunDocument.objects.filter(
                collection_run=self.run
            ).exists()
        )

    def test_invalid_owner_cannot_create_dispatch(self):

        self.assert_rejected(
            execution_token=uuid4(),
            auto_dispatch=True,
        )

    def test_valid_owner_creates_persistent_dispatch(self):

        with self.captureOnCommitCallbacks(
            execute=False
        ):

            document, duplicate = self.register(
                auto_dispatch=True
            )

        self.assertFalse(duplicate)

        self.assertTrue(
            ProcessingDispatch.objects.filter(
                document=document,
                status=ProcessingDispatch.Status.PENDING,
            ).exists()
        )

    def test_stale_in_memory_run_cannot_bypass_check(self):

        pending_run = CollectionRun.objects.create()

        claimed_run, claimed = claim_collection_run(
            pending_run.pk
        )

        self.assertTrue(claimed)

        self.assertEqual(
            pending_run.status,
            CollectionRun.Status.PENDING,
        )

        self.assert_rejected(
            collection_run=pending_run,
            execution_token=None,
        )

    def test_deleted_collection_rejected(self):

        run_id = self.run.pk

        CollectionRun.objects.filter(
            pk=run_id
        ).delete()

        self.assert_rejected()

    def test_validation_does_not_change_metadata(self):

        before = CollectionRun.objects.filter(
            pk=self.run.id
        ).values().get()

        with transaction.atomic():

            lock_registration_owner(
                self.run.id,
                self.token,
            )

        after = CollectionRun.objects.filter(
            pk=self.run.id
        ).values().get()

        self.assertEqual(before, after)


class RegistrationTransactionTests(TransactionTestCase):

    def test_validation_requires_transaction(self):

        run = CollectionRun.objects.create()

        with self.assertRaises(RuntimeError):

            lock_registration_owner(run.id)
