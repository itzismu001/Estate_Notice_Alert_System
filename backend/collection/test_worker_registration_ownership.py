from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from collection.models import CollectionRun

from collection.services.collection_lifecycle import (
    claim_collection_run,
)

from collection.services.collection_execution_ownership import (
    CollectionExecutionOwnershipLost,
)

from collection.services.collection_runner import (
    execute_collection_run,
    execute_claimed_collection_run,
)

from collection.services.collection_requests import (
    create_manual_collection_request,
    create_scheduled_collection_request,
)

from collection.tasks import (
    execute_collection_run_task,
    execute_scheduled_collection_task,
)

from sources.models import Source


DOWNLOAD = (
    "collection.services.collection_runner."
    "download_and_register_pdf"
)

FETCH = (
    "collection.services.indupaper_fetcher.run"
)

REGISTER = (
    "collection.services.local_pdf_registrar."
    "register_local_pdf"
)


class WorkerRegistrationOwnershipTests(TestCase):

    def setUp(self):

        self.source = Source.objects.create(
            name="Hindustan Times Delhi",
            source_type=Source.SourceType.NEWSPAPER,
            region="Delhi",
            language="English",
            is_active=True,
        )

        self.payload = [
            {
                "source_id": self.source.id,
                "pdf_url": "https://example.com/first.pdf",
                "title": "First Newspaper",
            },
            {
                "source_id": self.source.id,
                "pdf_url": "https://example.com/second.pdf",
                "title": "Second Newspaper",
            },
        ]

        self.run = create_manual_collection_request(
            self.payload
        )

        self.prepared = [
            {
                "source": self.source,
                "pdf_url": item["pdf_url"],
                "title": item["title"],
            }
            for item in self.payload
        ]

        directory = TemporaryDirectory()

        self.addCleanup(directory.cleanup)

        self.pdf = Path(directory.name) / "sample.pdf"

        self.pdf.write_bytes(b"%PDF-1.4\nTest PDF")

    def revoke(self, run_id):

        CollectionRun.objects.filter(
            pk=run_id
        ).update(
            ownership_revoked_at=timezone.now()
        )

    def scheduled_request(self):

        return create_scheduled_collection_request(
            source_id=self.source.id,
            publication_date=timezone.localdate(),
        )

    def assert_unfinalized(self, run):

        run.refresh_from_db()

        self.assertEqual(
            run.status,
            CollectionRun.Status.RUNNING,
        )

        self.assertIsNone(run.finished_at)

        self.assertEqual(run.total_documents, 0)

        self.assertEqual(run.successful_documents, 0)

        self.assertEqual(run.failed_documents, 0)

    @patch(DOWNLOAD)
    def test_manual_task_forwards_original_token(
        self, download
    ):

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.run.refresh_from_db()

        self.assertEqual(result["status"], "COMPLETED")

        self.assertEqual(download.call_count, 2)

        for call in download.call_args_list:

            self.assertEqual(
                call.kwargs["execution_token"],
                self.run.execution_token,
            )

            self.assertTrue(
                call.kwargs["auto_dispatch"]
            )

    @patch(DOWNLOAD)
    def test_direct_runner_forwards_token(
        self, download
    ):

        result = execute_collection_run(
            self.run,
            self.prepared,
        )

        self.assertEqual(result.status, "COMPLETED")

        for call in download.call_args_list:

            self.assertEqual(
                call.kwargs["execution_token"],
                result.execution_token,
            )

    @patch(DOWNLOAD)
    def test_revoked_runner_cannot_start_download(
        self, download
    ):

        claimed, accepted = claim_collection_run(
            self.run.id
        )

        self.assertTrue(accepted)

        self.revoke(claimed.id)

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_claimed_collection_run(
                claimed,
                self.prepared,
            )

        download.assert_not_called()

        self.assert_unfinalized(self.run)

    @patch(DOWNLOAD)
    def test_ownership_loss_stops_remaining_downloads(
        self, download
    ):

        download.side_effect = (
            CollectionExecutionOwnershipLost(
                "Simulated ownership loss"
            )
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_collection_run_task.run(
                self.run.id
            )

        download.assert_called_once()

        self.assert_unfinalized(self.run)

    @patch(DOWNLOAD)
    def test_revocation_between_downloads(
        self, download
    ):

        def first_download(**kwargs):

            self.revoke(self.run.id)

            return MagicMock(), False

        download.side_effect = first_download

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_collection_run_task.run(
                self.run.id
            )

        download.assert_called_once()

        self.assert_unfinalized(self.run)

    @patch(DOWNLOAD)
    def test_replacement_token_not_adopted(
        self, download
    ):

        replacement_token = uuid4()

        def replace_owner(**kwargs):

            CollectionRun.objects.filter(
                pk=self.run.id
            ).update(
                execution_token=replacement_token
            )

            return MagicMock(), False

        download.side_effect = replace_owner

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_collection_run_task.run(
                self.run.id
            )

        download.assert_called_once()

        self.assert_unfinalized(self.run)

        self.assertEqual(
            self.run.execution_token,
            replacement_token,
        )

    @patch(DOWNLOAD)
    def test_ordinary_failure_still_allows_next_pdf(
        self, download
    ):

        download.side_effect = [
            ValueError("Simulated download failure"),
            (MagicMock(), False),
        ]

        result = execute_collection_run_task.run(
            self.run.id
        )

        self.assertEqual(result["status"], "PARTIAL")

        self.assertEqual(
            result["successful_documents"], 1
        )

        self.assertEqual(
            result["failed_documents"], 1
        )

        self.assertEqual(download.call_count, 2)

    @patch(REGISTER)
    @patch(FETCH)
    def test_scheduled_worker_forwards_token(
        self, fetch, register
    ):

        scheduled = self.scheduled_request()

        fetch.return_value = self.pdf

        document = MagicMock()
        document.id = 123

        register.return_value = document, False

        result = execute_scheduled_collection_task.run(
            scheduled.id
        )

        scheduled.refresh_from_db()

        self.assertEqual(result["status"], "COMPLETED")

        self.assertEqual(
            register.call_args.kwargs["execution_token"],
            scheduled.execution_token,
        )

        self.assertTrue(
            register.call_args.kwargs["auto_dispatch"]
        )

        self.assertFalse(self.pdf.exists())

    @patch(REGISTER)
    @patch(FETCH)
    def test_scheduled_ownership_loss_cleans_staging(
        self, fetch, register
    ):

        scheduled = self.scheduled_request()

        fetch.return_value = self.pdf

        register.side_effect = (
            CollectionExecutionOwnershipLost(
                "Simulated ownership loss"
            )
        )

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_scheduled_collection_task.run(
                scheduled.id
            )

        self.assertFalse(self.pdf.exists())

        self.assert_unfinalized(scheduled)

    @patch(REGISTER)
    @patch(FETCH)
    def test_scheduled_replacement_prevents_finalization(
        self, fetch, register
    ):

        scheduled = self.scheduled_request()

        fetch.return_value = self.pdf

        replacement_token = uuid4()

        def replace_owner(**kwargs):

            CollectionRun.objects.filter(
                pk=scheduled.id
            ).update(
                execution_token=replacement_token
            )

            return MagicMock(), False

        register.side_effect = replace_owner

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_scheduled_collection_task.run(
                scheduled.id
            )

        self.assertFalse(self.pdf.exists())

        self.assert_unfinalized(scheduled)

        self.assertEqual(
            scheduled.execution_token,
            replacement_token,
        )

    @patch(REGISTER)
    @patch(FETCH)
    def test_scheduled_ordinary_failure_finalizes(
        self, fetch, register
    ):

        scheduled = self.scheduled_request()

        fetch.return_value = self.pdf

        register.side_effect = ValueError(
            "Simulated registration failure"
        )

        with self.assertRaises(ValueError):

            execute_scheduled_collection_task.run(
                scheduled.id
            )

        scheduled.refresh_from_db()

        self.assertEqual(scheduled.status, "FAILED")

        self.assertEqual(scheduled.failed_documents, 1)

        self.assertIsNotNone(scheduled.finished_at)

        self.assertFalse(self.pdf.exists())

    @patch(DOWNLOAD)
    def test_revocation_prevents_finalization(
        self, download
    ):

        def revoke_owner(**kwargs):

            self.revoke(self.run.id)

            return MagicMock(), False

        download.side_effect = revoke_owner

        with self.assertRaises(
            CollectionExecutionOwnershipLost
        ):

            execute_collection_run(
                self.run,
                self.prepared[:1],
            )

        self.assert_unfinalized(self.run)
