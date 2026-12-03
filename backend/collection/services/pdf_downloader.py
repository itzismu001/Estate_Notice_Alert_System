import tempfile
from pathlib import Path
from urllib.parse import urlparse

import requests

from django.conf import settings

from collection.services.pdf_registration import (
    MAX_DOWNLOAD_BYTES,
    register_pdf_file,
    validate_registration_input,
)


def download_and_register_pdf(
    *,
    source,
    collection_run,
    pdf_url,
    title,
    publication_date=None,
    timeout=30,
    auto_dispatch=False,
    execution_token=None,
):
    """
    Download a PDF into independent temporary storage
    and register it through the shared service.

    Returns:
        (SourceDocument, duplicate)
    """

    validate_registration_input(source, title)

    parsed_url = urlparse(pdf_url)

    if (
        parsed_url.scheme not in ("http", "https")
        or not parsed_url.netloc
    ):
        raise ValueError(
            "A valid HTTP or HTTPS PDF URL is required."
        )

    staging_directory = (
        Path(settings.MEDIA_ROOT)
        / "newspapers"
        / ".downloads"
    )

    staging_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:
        with requests.get(
            pdf_url,
            stream=True,
            timeout=timeout,
            headers={
                "User-Agent": "EstateNoticeAlertSystem/1.0"
            },
        ) as response:

            response.raise_for_status()

            content_length = response.headers.get(
                "Content-Length"
            )

            if (
                content_length
                and int(content_length) > MAX_DOWNLOAD_BYTES
            ):
                raise ValueError(
                    "PDF exceeds the 100 MB download limit."
                )

            downloaded_size = 0

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=staging_directory,
                prefix=".download-",
                suffix=".part",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                for chunk in response.iter_content(
                    chunk_size=8192
                ):
                    if not chunk:
                        continue

                    downloaded_size += len(chunk)

                    if downloaded_size > MAX_DOWNLOAD_BYTES:
                        raise ValueError(
                            "PDF exceeds the 100 MB download limit."
                        )

                    temporary_file.write(chunk)

        return register_pdf_file(
            source=source,
            collection_run=collection_run,
            input_path=temporary_path,
            title=title,
            publication_date=publication_date,
            source_url=pdf_url,
            auto_dispatch=auto_dispatch,
            execution_token=execution_token,
        )

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
