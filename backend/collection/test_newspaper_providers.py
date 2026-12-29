from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from collection.models import CollectionRun, ScheduledCollectionSource
from collection.services.authorized_pdf_fetcher import fetch_authorized_pdf
from collection.services.collection_requests import create_scheduled_collection_request
from collection.services.newspaper_providers import (
    AUTHORIZED_PDF_PROVIDER, LEGACY_PROVIDER,
    ProviderConfigurationError, resolve_newspaper_provider,
)
from collection.services.collection_payload_loader import CollectionPayloadError
from collection.tasks import execute_scheduled_collection_task
from sources.models import Source


def feed(host):
    return {
        "approved": True,
        "authorization_reference": "synthetic test fixture only",
        "url_template": f"https://{host}/editions/{{date}}.pdf",
    }


ENGLISH = "Synthetic Bengaluru English - TEST ONLY"
KANNADA = "Synthetic Mysuru Kannada - TEST ONLY"
FEEDS = {ENGLISH: feed("english.example.com"), KANNADA: feed("kannada.example.com")}


class ProviderRegistryTests(SimpleTestCase):
    @override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS=FEEDS)
    def test_independent_editions_and_legacy(self):
        first = resolve_newspaper_provider(ENGLISH)
        second = resolve_newspaper_provider(KANNADA)
        self.assertEqual(first.provider, AUTHORIZED_PDF_PROVIDER)
        self.assertEqual(second.provider, AUTHORIZED_PDF_PROVIDER)
        self.assertEqual(first.edition_url(date(2026, 12, 29)),
                         "https://english.example.com/editions/2026-12-29.pdf")
        self.assertEqual(second.edition_url(date(2026, 12, 29)),
                         "https://kannada.example.com/editions/2026-12-29.pdf")
        self.assertEqual(resolve_newspaper_provider("Hindustan Times Delhi").provider,
                         LEGACY_PROVIDER)

    @override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS={})
    def test_unconfigured_source_rejected(self):
        with self.assertRaises(ProviderConfigurationError):
            resolve_newspaper_provider(ENGLISH)

    def test_unapproved_or_invalid_templates_rejected(self):
        invalid = [
            {**feed("english.example.com"), "approved": False},
            {**feed("english.example.com"), "authorization_reference": ""},
        ]
        for url in (
            "http://english.example.com/{date}.pdf",
            "https://127.0.0.1/{date}.pdf",
            "https://localhost/{date}.pdf",
            "https://user:secret@english.example.com/{date}.pdf",
            "https://english.example.com/{date}.pdf?redirect=somewhere",
            "https://english.example.com/undated.pdf",
            "https://english.example.com/{date}/{date}.pdf",
            "https://english.example.com:8443/{date}.pdf",
        ):
            invalid.append({**feed("english.example.com"), "url_template": url})
        for item in invalid:
            with self.subTest(item=item["url_template"]), override_settings(
                AUTHORIZED_NEWSPAPER_PDF_FEEDS={ENGLISH: item}
            ):
                with self.assertRaises(ProviderConfigurationError):
                    resolve_newspaper_provider(ENGLISH)


@override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS=FEEDS)
class AuthorizedDownloadTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        override = override_settings(MEDIA_ROOT=directory.name)
        override.enable()
        self.addCleanup(override.disable)
        patcher = patch("collection.services.authorized_pdf_fetcher.requests.get")
        self.get = patcher.start()
        self.addCleanup(patcher.stop)
        self.response = MagicMock()
        self.response.status_code = 200
        self.response.headers = {}
        self.response.iter_content.return_value = [b"%PDF-1.4\n", b"fixture\n"]
        self.get.return_value.__enter__.return_value = self.response

    def test_stream_download_and_exact_url(self):
        path = fetch_authorized_pdf(newspaper=ENGLISH, edition_date=date(2026, 12, 29))
        self.assertEqual(path.read_bytes(), b"%PDF-1.4\nfixture\n")
        self.assertEqual(self.get.call_args.args[0],
                         "https://english.example.com/editions/2026-12-29.pdf")
        self.assertIs(self.get.call_args.kwargs["allow_redirects"], False)
        path.unlink()

    def test_redirect_is_rejected(self):
        self.response.status_code = 302
        with self.assertRaises(ValueError):
            fetch_authorized_pdf(newspaper=ENGLISH, edition_date=date(2026, 12, 29))
        self.get.assert_called_once()
        self.assertFalse(list(self.directory.rglob("*.pdf")))

    def test_non_pdf_is_removed(self):
        self.response.iter_content.return_value = [b"<html>not a PDF</html>"]
        with self.assertRaises(ValueError):
            fetch_authorized_pdf(newspaper=ENGLISH, edition_date=date(2026, 12, 29))
        self.assertFalse(list(self.directory.rglob("*.pdf")))

    def test_oversized_stream_is_removed(self):
        with patch("collection.services.authorized_pdf_fetcher.MAX_DOWNLOAD_BYTES", 10):
            with self.assertRaises(ValueError):
                fetch_authorized_pdf(newspaper=ENGLISH, edition_date=date(2026, 12, 29))
        self.assertFalse(list(self.directory.rglob("*.pdf")))


@override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS=FEEDS)
class AuthorizedScheduledWorkflowTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.sources = [
            Source.objects.create(name=ENGLISH, source_type="NEWSPAPER",
                                  region="Karnataka", language="English"),
            Source.objects.create(name=KANNADA, source_type="NEWSPAPER",
                                  region="Karnataka", language="Kannada"),
        ]

    def test_two_sources_can_be_scheduled_and_deduplicated(self):
        for source in self.sources:
            schedule = ScheduledCollectionSource(
                source=source, provider=ScheduledCollectionSource.Provider.AUTHORIZED_PDF,
            )
            schedule.full_clean()
            schedule.save()
            first = create_scheduled_collection_request(
                source_id=source.pk, publication_date=self.today, schedule_id=schedule.pk)
            second = create_scheduled_collection_request(
                source_id=source.pk, publication_date=self.today, schedule_id=schedule.pk)
            self.assertEqual(first.pk, second.pk)
            self.assertEqual(first.request_payload["provider"], AUTHORIZED_PDF_PROVIDER)

    def test_unapproved_source_and_wrong_provider_rejected(self):
        source = Source.objects.create(name="Unconfigured - TEST ONLY",
                                       source_type="NEWSPAPER", region="Karnataka")
        with self.assertRaises(ValidationError):
            create_scheduled_collection_request(source_id=source.pk, publication_date=self.today)
        schedule = ScheduledCollectionSource(source=self.sources[0], provider=LEGACY_PROVIDER)
        with self.assertRaises(DjangoValidationError):
            schedule.full_clean()

    def test_authorized_worker_uses_shared_registration(self):
        for source in self.sources:
            run = create_scheduled_collection_request(source_id=source.pk,
                                                      publication_date=self.today)
            with patch("collection.services.authorized_pdf_fetcher.fetch_authorized_pdf") as fetch, \
                 patch("collection.services.local_pdf_registrar.register_local_pdf") as registrar, \
                 patch("collection.services.indupaper_fetcher.run") as legacy, \
                 patch("collection.tasks.timezone.localdate", return_value=self.today):
                path = MagicMock()
                fetch.return_value = path
                document = MagicMock()
                document.id = 100
                registrar.return_value = (document, False)
                result = execute_scheduled_collection_task.run(run.pk)
                self.assertEqual(result["status"], "COMPLETED")
                fetch.assert_called_once_with(newspaper=source.name, edition_date=self.today)
                legacy.assert_not_called()
                kwargs = registrar.call_args.kwargs
                self.assertEqual(kwargs["source"], source)
                self.assertEqual(kwargs["publication_date"], self.today)
                self.assertEqual(kwargs["source_url"],
                                 resolve_newspaper_provider(source.name).edition_url(self.today))
                self.assertTrue(kwargs["auto_dispatch"])
                self.assertTrue(kwargs["execution_token"])
                path.unlink.assert_called_once_with(missing_ok=True)

    def test_revoked_approval_blocks_persisted_request(self):
        run = create_scheduled_collection_request(source_id=self.sources[0].pk,
                                                  publication_date=self.today)
        with override_settings(AUTHORIZED_NEWSPAPER_PDF_FEEDS={}), \
             patch("collection.services.authorized_pdf_fetcher.fetch_authorized_pdf") as fetch:
            with self.assertRaises(CollectionPayloadError):
                execute_scheduled_collection_task.run(run.pk)
        fetch.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, CollectionRun.Status.FAILED)

    def test_tampered_provider_blocks_download(self):
        run = create_scheduled_collection_request(source_id=self.sources[0].pk,
                                                  publication_date=self.today)
        run.request_payload["provider"] = LEGACY_PROVIDER
        run.save(update_fields=["request_payload"])
        with patch("collection.services.authorized_pdf_fetcher.fetch_authorized_pdf") as fetch, \
             patch("collection.services.indupaper_fetcher.run") as legacy:
            with self.assertRaises(CollectionPayloadError):
                execute_scheduled_collection_task.run(run.pk)
        fetch.assert_not_called()
        legacy.assert_not_called()
