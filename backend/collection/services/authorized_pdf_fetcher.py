"""Download one dated PDF from an approved publisher feed.

No registration or dispatch occurs here. The existing scheduled worker owns
that operation and removes a successful staging file in its finally block.
"""
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from django.conf import settings

from collection.services.newspaper_providers import (
    AUTHORIZED_PDF_PROVIDER,
    ProviderConfigurationError,
    resolve_newspaper_provider,
)
from collection.services.pdf_registration import MAX_DOWNLOAD_BYTES


def fetch_authorized_pdf(*, newspaper, edition_date):
    definition = resolve_newspaper_provider(newspaper)
    if definition.provider != AUTHORIZED_PDF_PROVIDER:
        raise ProviderConfigurationError("Expected an authorized PDF provider.")
    url = definition.edition_url(edition_date)
    staging = Path(settings.MEDIA_ROOT) / "newspapers" / ".downloads"
    staging.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with requests.get(
            url,
            stream=True,
            timeout=(10, 30),
            allow_redirects=False,
            headers={"User-Agent": "EstateGuard/1.0", "Accept": "application/pdf"},
        ) as response:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Authorized PDF feed did not return HTTP 200.")
            length = response.headers.get("Content-Length")
            if length is not None:
                if not length.isdecimal() or int(length) > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Invalid or oversized PDF response.")
            count = 0
            with NamedTemporaryFile(
                mode="wb", dir=staging, prefix=".authorized-", suffix=".pdf",
                delete=False,
            ) as file:
                path = Path(file.name)
                for chunk in response.iter_content(chunk_size=8192):
                    if not chunk:
                        continue
                    count += len(chunk)
                    if count > MAX_DOWNLOAD_BYTES:
                        raise ValueError("PDF exceeds the download size limit.")
                    file.write(chunk)
            with path.open("rb") as file:
                if file.read(5) != b"%PDF-":
                    raise ValueError("Publisher response is not a PDF.")
        return path
    except BaseException:
        if path is not None:
            path.unlink(missing_ok=True)
        raise
