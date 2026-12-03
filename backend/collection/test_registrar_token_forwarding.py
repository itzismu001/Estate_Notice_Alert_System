from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from collection.services.local_pdf_registrar import (
    register_local_pdf,
)

from collection.services.pdf_downloader import (
    download_and_register_pdf,
)

from documents.models import (
    SourceDocument,
    ProcessingDispatch,
)

from sources.models import Source


class RegistrarTokenForwardingTests(TestCase):

    def setUp(self):

        directory = TemporaryDirectory()

        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)

        self.media = self.root / "media"

        self.enterContext(
            self.settings(MEDIA_ROOT=self.media)
        )

        self.content = (
            b"%PDF-1.4\n"
            b"Registrar token forwarding test\n"
        )

        self.pdf = self.root / "sample.pdf"

        self.pdf.write_bytes(self.content)

        self.source = Source.objects.create(
            name="Token Forwarding Newspaper",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.run = CollectionRun.objects.create()

        self.run, claimed = claim_collection_run(
            self.run.id
        )

        self.assertTrue(claimed)

        self.token = self.run.execution_token

        self.response = MagicMock()

        self.response.__enter__.return_value = (
            self.response
        )

        self.response.headers = {}

        self.response.iter_content.return_value = [
            self.content
        ]

        self.http = self.enterContext(
            patch(
                "collection.services.pdf_downloader."
                "requests.get",
                return_value=self.response,
            )
        )

    def register_local(self, **overrides):

        arguments = {
            "source": self.source,
            "collection_run": self.run,
            "local_pdf_path": self.pdf,
            "title": "Local Ownership Test",
            "execution_token": self.token,
        }

        arguments.update(overrides)

        return register_local_pdf(**arguments)

    def register_remote(self, **overrides):

        arguments = {
            "source": self.source,
            "collection_run": self.run,
            "pdf_url": (
                "https://example.com/newspaper.pdf"
            ),
            "title": "Remote Ownership Test",
            "execution_token": self.token,
        }

        arguments.update(overrides)

        return download_and_register_pdf(
            **arguments
        )

    def assert_no_registration(self):

        self.assertEqual(
            SourceDocument.objects.count(),
            0,
        )

        self.assertEqual(
            CollectionRunDocument.objects.count(),
            0,
        )

        self.assertEqual(
            ProcessingDispatch.objects.count(),
            0,
        )

        self.assertFalse(
            list(self.media.rglob("*.pdf"))
        )

        self.assertFalse(
            list(self.media.rglob("*.part"))
        )

        self.assertTrue(self.pdf.exists())

    def test_local_valid_token(self):

        document, duplicate = self.register_local()

        self.assertFalse(duplicate)

        self.assertTrue(
            CollectionRunDocument.objects.filter(
                collection_run=self.run,
                document=document,
            ).exists()
        )

    def test_remote_valid_token(self):

        document, duplicate = self.register_remote()

        self.assertFalse(duplicate)

        self.http.assert_called_once()

        self.assertTrue(
            CollectionRunDocument.objects.filter(
                collection_run=self.run,
                document=document,
            ).exists()
        )

        self.assertFalse(
            list(self.media.rglob("*.part"))
        )

    def test_local_missing_token_rejected(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_local(
                execution_token=None
            )

        self.assert_no_registration()

    def test_remote_missing_token_rejected(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_remote(
                execution_token=None
            )

        self.assert_no_registration()

    def test_local_incorrect_token_rejected(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_local(
                execution_token=uuid4()
            )

        self.assert_no_registration()

    def test_remote_incorrect_token_rejected(self):

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_remote(
                execution_token=uuid4()
            )

        self.assert_no_registration()

    def test_local_revoked_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(
            ownership_revoked_at=timezone.now()
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_local()

        self.assert_no_registration()

    def test_remote_revoked_owner_rejected(self):

        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(
            ownership_revoked_at=timezone.now()
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_remote()

        self.assert_no_registration()

    def test_ownership_lost_during_remote_download(self):

        def download_chunks(**kwargs):

            yield self.content[:5]

            CollectionRun.objects.filter(
                pk=self.run.pk
            ).update(
                ownership_revoked_at=timezone.now()
            )

            yield self.content[5:]

        self.response.iter_content.side_effect = (
            download_chunks
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_remote(
                auto_dispatch=True
            )

        self.assert_no_registration()

    def test_replaced_token_is_not_automatically_loaded(self):

        replacement_token = uuid4()

        CollectionRun.objects.filter(
            pk=self.run.pk
        ).update(
            execution_token=replacement_token
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_local()

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            self.register_remote()

        self.assert_no_registration()

    def test_local_and_remote_duplicate_registration(self):

        first, duplicate = self.register_local()

        self.assertFalse(duplicate)

        second, duplicate = self.register_remote()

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

    def test_local_auto_dispatch_with_valid_token(self):

        with self.captureOnCommitCallbacks(
            execute=False
        ):

            document, duplicate = self.register_local(
                auto_dispatch=True
            )

        self.assertFalse(duplicate)

        self.assertTrue(
            ProcessingDispatch.objects.filter(
                document=document,
                status=ProcessingDispatch.Status.PENDING,
            ).exists()
        )

    def test_remote_auto_dispatch_with_valid_token(self):

        with self.captureOnCommitCallbacks(
            execute=False
        ):

            document, duplicate = self.register_remote(
                auto_dispatch=True
            )

        self.assertFalse(duplicate)

        self.assertTrue(
            ProcessingDispatch.objects.filter(
                document=document,
                status=ProcessingDispatch.Status.PENDING,
            ).exists()
        )

    def test_standalone_local_registration_preserved(self):

        standalone = CollectionRun.objects.create()

        document, duplicate = register_local_pdf(
            source=self.source,
            collection_run=standalone,
            local_pdf_path=self.pdf,
            title="Standalone Local PDF",
        )

        self.assertFalse(duplicate)

        self.assertIsNotNone(document.pk)

    def test_standalone_remote_registration_preserved(self):

        standalone = CollectionRun.objects.create()

        document, duplicate = download_and_register_pdf(
            source=self.source,
            collection_run=standalone,
            pdf_url="https://example.com/newspaper.pdf",
            title="Standalone Remote PDF",
        )

        self.assertFalse(duplicate)

        self.assertIsNotNone(document.pk)
