import hashlib
import tempfile

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Barrier
from unittest.mock import MagicMock, patch

from django.db import connection, connections
from django.test import TransactionTestCase, override_settings

from collection.models import (
    CollectionRun,
    CollectionRunDocument,
)

from collection.services.local_pdf_registrar import (
    register_local_pdf,
)

from collection.services.pdf_downloader import (
    download_and_register_pdf,
)

from documents.models import SourceDocument
from sources.models import Source


class ConcurrentPDFRegistrationTests(TransactionTestCase):

    WORKERS = 4

    def setUp(self):

        self.assertEqual(
            connection.vendor,
            "postgresql",
            "These concurrency tests require PostgreSQL.",
        )

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.root = Path(self.temp_dir.name)
        self.media = self.root / "media"

        settings_override = override_settings(
            MEDIA_ROOT=self.media
        )

        settings_override.enable()
        self.addCleanup(settings_override.disable)

        self.source = Source.objects.create(
            name="Concurrent Registration Source",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.other_source = Source.objects.create(
            name="Second Concurrent Source",
            source_type=Source.SourceType.NEWSPAPER,
            is_active=True,
        )

        self.runs = [
            CollectionRun.objects.create()
            for _ in range(self.WORKERS)
        ]

        fixture = Path(
            "test_files/sample_multiple_notices.pdf"
        ).resolve()

        self.assertTrue(fixture.is_file())

        self.content = fixture.read_bytes()

        self.expected_hash = hashlib.sha256(
            self.content
        ).hexdigest()

        self.pdf_paths = []

        for index in range(self.WORKERS):

            path = self.root / f"worker-{index}.pdf"
            path.write_bytes(self.content)

            self.pdf_paths.append(path)

    def run_concurrently(
        self,
        *,
        same_run=False,
        different_months=False,
        different_sources=False,
        mixed_downloads=False,
    ):

        barrier = Barrier(self.WORKERS)

        def worker(index):

            connections.close_all()

            try:

                source_id = (
                    self.other_source.id
                    if different_sources and index % 2
                    else self.source.id
                )

                source = Source.objects.get(
                    pk=source_id
                )

                run_id = (
                    self.runs[0].id
                    if same_run
                    else self.runs[index].id
                )

                run = CollectionRun.objects.get(
                    pk=run_id
                )

                publication_date = date(
                    2026,
                    10 + index % 2
                    if different_months
                    else 11,
                    1,
                )

                arguments = {
                    "source": source,
                    "collection_run": run,
                    "title": f"Concurrent PDF {index}",
                    "publication_date": publication_date,
                }

                barrier.wait(timeout=15)

                if mixed_downloads and index % 2:

                    document, duplicate = (
                        download_and_register_pdf(
                            pdf_url=(
                                "https://example.com/"
                                "newspaper.pdf"
                            ),
                            **arguments,
                        )
                    )

                else:

                    document, duplicate = (
                        register_local_pdf(
                            local_pdf_path=(
                                self.pdf_paths[index]
                            ),
                            **arguments,
                        )
                    )

                return document.id, duplicate

            finally:
                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=self.WORKERS
        ) as executor:

            futures = [
                executor.submit(worker, index)
                for index in range(self.WORKERS)
            ]

            return [
                future.result(timeout=60)
                for future in futures
            ]

    def assert_registration_result(
        self,
        results,
        expected_links,
    ):

        document_ids = [
            result[0] for result in results
        ]

        duplicates = [
            result[1] for result in results
        ]

        self.assertEqual(
            len(set(document_ids)), 1
        )

        self.assertEqual(
            duplicates.count(False), 1
        )

        self.assertEqual(
            duplicates.count(True),
            self.WORKERS - 1,
        )

        self.assertEqual(
            SourceDocument.objects.count(), 1
        )

        document = SourceDocument.objects.get()

        self.assertEqual(
            document.file_hash,
            self.expected_hash,
        )

        self.assertEqual(
            document.status,
            SourceDocument.Status.DOWNLOADED,
        )

        self.assertEqual(
            CollectionRunDocument.objects.filter(
                document=document
            ).count(),
            expected_links,
        )

        files = list(self.media.rglob("*.pdf"))

        self.assertEqual(len(files), 1)

        self.assertEqual(
            files[0],
            self.media / document.file_path,
        )

        self.assertEqual(
            files[0].read_bytes(),
            self.content,
        )

        self.assertEqual(
            list(self.media.rglob("*.part")),
            [],
        )

        self.assertFalse(
            document.processing_dispatches.exists()
        )

        self.assertFalse(
            document.processing_jobs.exists()
        )

        for path in self.pdf_paths:
            self.assertEqual(
                path.read_bytes(),
                self.content,
            )

    def test_concurrent_same_collection_run(self):

        results = self.run_concurrently(
            same_run=True
        )

        self.assert_registration_result(
            results,
            expected_links=1,
        )

    def test_concurrent_different_collection_runs(self):

        results = self.run_concurrently()

        self.assert_registration_result(
            results,
            expected_links=self.WORKERS,
        )

    def test_concurrent_different_storage_months(self):

        results = self.run_concurrently(
            different_months=True
        )

        self.assert_registration_result(
            results,
            expected_links=self.WORKERS,
        )

    def test_concurrent_different_sources(self):

        results = self.run_concurrently(
            different_sources=True
        )

        self.assert_registration_result(
            results,
            expected_links=self.WORKERS,
        )

    def test_concurrent_local_and_remote_registration(self):

        def mock_response(*args, **kwargs):

            response = MagicMock()

            response.__enter__.return_value = response

            response.headers = {
                "Content-Length": str(
                    len(self.content)
                )
            }

            response.iter_content.return_value = [
                self.content
            ]

            return response

        with patch(
            "collection.services.pdf_downloader.requests.get",
            side_effect=mock_response,
        ) as mock_get:

            results = self.run_concurrently(
                mixed_downloads=True
            )

        self.assertEqual(
            mock_get.call_count, 2
        )

        self.assert_registration_result(
            results,
            expected_links=self.WORKERS,
        )
