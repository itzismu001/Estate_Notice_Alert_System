"""Isolated noncommercial collection of the four tested Bengaluru editions."""
import os
import re
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import connection


@dataclass(frozen=True)
class Edition:
    url: str
    date_id: str
    edition_id: str
    edition_value: str
    filename_prefix: str


EDITIONS = {
    "Times of India Bengaluru - TEST ONLY": Edition(
        "https://www.indupaper.com/times-of-india.html",
        "TOIDate", "TOICity", "bangalore", "toi-bangalore",
    ),
    "Kannada Prabha Bengaluru - TEST ONLY": Edition(
        "https://www.indupaper.com/kannada-prabha.html",
        "kannadaPrabhaDate", "kannadaPrabhaEdition", "KANPRABHA_BG", "kannada-prabha",
    ),
    "Vijayavani Bengaluru - TEST ONLY": Edition(
        "https://www.indupaper.com/vijayavani-bengaluru.html",
        "vijayavaniDate", "vijayavaniEdition", "bengaluru", "vijayavani-bengaluru",
    ),
    "Vishwavani Bengaluru - TEST ONLY": Edition(
        "https://www.indupaper.com/vishwavani-bengaluru.html",
        "vishwavaniDate", "vishwavaniEdition", "bengaluru", "vishwavani-bengaluru",
    ),
}
MAX_PDF_BYTES = 100 * 1024 * 1024
PROGRESS = re.compile(r"Processing\s+page\s+(\d+)\s*/\s*(\d+)", re.I)


def require_educational_environment():
    """Fail closed, including in workers, unless the isolated setup is explicit."""
    if os.environ.get("ESTATEGUARD_EDUCATIONAL_COLLECTION") != "1":
        raise ValueError("Educational collection is not enabled in this process.")
    if connection.settings_dict.get("NAME") != "estate_notice_phase1_combined":
        raise ValueError("Educational collection requires the isolated combined development database.")
    if (
        getattr(settings, "WHATSAPP_DELIVERY_ENABLED", None) is not False
        or getattr(settings, "WHATSAPP_USE_MOCK_PROVIDER", None) is not True
        or getattr(settings, "EMAIL_BACKEND", None) != "django.core.mail.backends.locmem.EmailBackend"
        or getattr(settings, "EMAIL_DELIVERY_ENABLED", False)
        or getattr(settings, "RESEND_DELIVERY_ENABLED", False)
        or getattr(settings, "CELERY_BEAT_SCHEDULE", None) != {}
    ):
        raise ValueError("Educational collection requires mock-only delivery and disabled automatic scheduling.")


def verify_pdf(path, expected_pages=None):
    import pymupdf

    if not 0 < path.stat().st_size <= MAX_PDF_BYTES:
        raise ValueError("Empty or oversized PDF.")
    with path.open("rb") as file:
        if file.read(5) != b"%PDF-":
            raise ValueError("Download has no PDF signature.")
    with pymupdf.open(str(path)) as document:
        if not document.is_pdf or document.needs_pass or document.is_repaired:
            raise ValueError("PDF is unreadable, locked, or required repair.")
        count = document.page_count
        if not 0 < count <= 200:
            raise ValueError("Unexpected PDF page count.")
        if expected_pages is not None and count != expected_pages:
            raise ValueError("PDF page count differs from reported total.")
        for page in document:
            _ = page.rect
    return count


def fetch_educational_pdf(*, newspaper, edition_date, today):
    """Use the visible download controls, without changing their wait/ad flow."""
    require_educational_environment()
    if newspaper not in EDITIONS:
        raise ValueError("Unknown educational newspaper edition.")
    if type(edition_date) is not date or edition_date != today:
        raise ValueError("Only today's educational edition is supported.")
    from collection.services.indupaper_fetcher import handle_ad, click_pdf_when_ready
    from playwright.sync_api import sync_playwright

    edition = EDITIONS[newspaper]
    requested_date = edition_date.isoformat()
    folder = Path(settings.MEDIA_ROOT) / "newspapers" / "educational_indupaper"
    folder.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    output = folder / f"{token}.pdf"
    partial = folder / f"{token}.pdf.part"
    success = False

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(accept_downloads=True)
                try:
                    page = context.new_page()
                    response = page.goto(edition.url, wait_until="domcontentloaded", timeout=60000)
                    if response is None or response.status != 200 or page.url != edition.url:
                        raise RuntimeError("Unexpected newspaper page.")
                    handle_ad(page, detection_seconds=5)
                    date_input = page.locator(f"#{edition.date_id}")
                    city_input = page.locator(f"#{edition.edition_id}")
                    date_input.wait_for(state="visible", timeout=30000)
                    city_input.wait_for(state="visible", timeout=30000)
                    date_input.fill(requested_date)
                    city_input.select_option(value=edition.edition_value, timeout=30000)
                    if (
                        date_input.input_value() != requested_date
                        or city_input.input_value() != edition.edition_value
                        or not date_input.evaluate("el => el.checkValidity()")
                    ):
                        raise ValueError("Requested edition/date not accepted by the website.")

                    downloads = []

                    def handle_download(download):
                        downloads.append(download)

                    page.on("download", handle_download)
                    button = page.get_by_role("button", name="⬇ PDF", exact=True)
                    if button.count() != 1:
                        raise RuntimeError("Expected exactly one PDF control.")
                    click_pdf_when_ready(page, button)

                    deadline = time.monotonic() + 900
                    expected_pages = None
                    while time.monotonic() < deadline:
                        if page.is_closed():
                            raise RuntimeError("Newspaper tab closed.")
                        handle_ad(page, detection_seconds=1)
                        body = page.locator("body").inner_text(timeout=10000)
                        match = PROGRESS.search(body)
                        if match:
                            current, total = map(int, match.groups())
                            if not 0 < total <= 200 or not 0 <= current <= total:
                                raise RuntimeError("Invalid page progress.")
                            if expected_pages is not None and expected_pages != total:
                                raise RuntimeError("Inconsistent page count.")
                            expected_pages = total
                        if downloads:
                            page.wait_for_timeout(5000)
                            if len(downloads) != 1:
                                raise RuntimeError("Multiple download events.")
                            download = downloads[0]
                            expected_filename = f"{edition.filename_prefix}-{requested_date}.pdf"
                            if download.suggested_filename != expected_filename:
                                raise RuntimeError("Unexpected edition filename.")
                            download.save_as(str(partial))
                            if len(downloads) != 1 or download.failure():
                                raise RuntimeError("Unsuccessful or ambiguous download.")
                            break
                        page.wait_for_timeout(1000)
                    else:
                        raise TimeoutError("No PDF download within the observation period.")
                    verify_pdf(partial, expected_pages)
                    require_educational_environment()
                finally:
                    context.close()
            finally:
                browser.close()
        partial.rename(output)
        success = True
        return output
    finally:
        partial.unlink(missing_ok=True)
        if not success:
            output.unlink(missing_ok=True)
