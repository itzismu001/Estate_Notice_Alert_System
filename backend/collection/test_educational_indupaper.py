"""Offline tests for the educational collector; no network or actual dispatches."""
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from collection.services.educational_indupaper import (
    EDITIONS, fetch_educational_pdf, require_educational_environment, verify_pdf,
)
from collection.services.newspaper_providers import (
    LEGACY_PROVIDER, ProviderConfigurationError, resolve_newspaper_provider,
)


@override_settings(
    WHATSAPP_DELIVERY_ENABLED=False,
    WHATSAPP_USE_MOCK_PROVIDER=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_DELIVERY_ENABLED=False,
    RESEND_DELIVERY_ENABLED=False,
    CELERY_BEAT_SCHEDULE={},
    AUTHORIZED_NEWSPAPER_PDF_FEEDS={},
)
class EducationalIndupaperTests(SimpleTestCase):
    def setUp(self):
        self.database = patch(
            "collection.services.educational_indupaper.connection",
            SimpleNamespace(settings_dict={"NAME": "estate_notice_phase1_combined"}),
        )
        self.database.start()
        self.addCleanup(self.database.stop)
        self.flag = patch.dict("os.environ", {"ESTATEGUARD_EDUCATIONAL_COLLECTION": "1"})
        self.flag.start()
        self.addCleanup(self.flag.stop)

    def test_exact_four_test_sources_only(self):
        self.assertEqual(len(EDITIONS), 4)
        require_educational_environment()
        for name in EDITIONS:
            provider = resolve_newspaper_provider(name)
            self.assertEqual(provider.provider, LEGACY_PROVIDER)
            self.assertTrue(provider.educational)
            with self.assertRaises(ProviderConfigurationError):
                resolve_newspaper_provider(name.removesuffix(" - TEST ONLY"))
        self.assertFalse(resolve_newspaper_provider("Hindustan Times Delhi").educational)

    def test_flag_disabled_blocks_provider_and_download(self):
        with patch.dict("os.environ", {"ESTATEGUARD_EDUCATIONAL_COLLECTION": "0"}):
            with self.assertRaises(ProviderConfigurationError):
                resolve_newspaper_provider(next(iter(EDITIONS)))
            with self.assertRaises(ValueError):
                fetch_educational_pdf(
                    newspaper=next(iter(EDITIONS)), edition_date=date.today(), today=date.today(),
                )

    def test_other_database_blocked(self):
        with patch(
            "collection.services.educational_indupaper.connection",
            SimpleNamespace(settings_dict={"NAME": "production"}),
        ):
            with self.assertRaises(ValueError):
                require_educational_environment()

    @override_settings(WHATSAPP_DELIVERY_ENABLED=True)
    def test_real_whatsapp_blocked(self):
        with self.assertRaises(ValueError):
            require_educational_environment()

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_real_email_blocked(self):
        with self.assertRaises(ValueError):
            require_educational_environment()

    @override_settings(CELERY_BEAT_SCHEDULE={"example": {"task": "example"}})
    def test_automatic_schedule_blocked(self):
        with self.assertRaises(ValueError):
            require_educational_environment()

    def test_pdf_validation(self):
        import pymupdf

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "document.pdf"
            with pymupdf.open() as pdf:
                pdf.new_page()
                pdf.new_page()
                pdf.save(str(path))
            self.assertEqual(verify_pdf(path, 2), 2)
            self.assertEqual(verify_pdf(path), 2)
            with self.assertRaises(ValueError):
                verify_pdf(path, 3)
            path.write_bytes(b"not a pdf")
            with self.assertRaises(ValueError):
                verify_pdf(path)
