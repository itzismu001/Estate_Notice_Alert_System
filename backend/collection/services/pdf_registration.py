import hashlib
import os
import tempfile
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from collection.models import CollectionRunDocument

from collection.services.registration_ownership import (
    lock_registration_owner,
)
from documents.models import SourceDocument


MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


def validate_registration_input(source, title):
    if not source.is_active:
        raise ValueError(
            "This newspaper source is inactive."
        )

    if not title:
        raise ValueError(
            "Document title is required."
        )


def calculate_file_hash(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        for chunk in iter(
            lambda: file.read(CHUNK_SIZE),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def resolve_storage_path(relative_path):
    root = Path(settings.MEDIA_ROOT).resolve()

    path = (root / relative_path).resolve()

    if not path.is_relative_to(root):
        raise ValueError(
            "PDF storage path is outside MEDIA_ROOT."
        )

    return path


def create_staged_pdf(input_path, storage_directory):
    input_path = Path(input_path)

    if not input_path.is_file():
        raise FileNotFoundError(
            f"PDF file not found: {input_path}"
        )

    temporary_path = None
    digest = hashlib.sha256()
    total_size = 0

    try:
        with input_path.open("rb") as source_file:

            if source_file.read(5) != b"%PDF-":
                raise ValueError(
                    "File is not a valid PDF."
                )

            source_file.seek(0)

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=storage_directory,
                prefix=".registration-",
                suffix=".part",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                for chunk in iter(
                    lambda: source_file.read(CHUNK_SIZE),
                    b"",
                ):
                    total_size += len(chunk)

                    if total_size > MAX_DOWNLOAD_BYTES:
                        raise ValueError(
                            "PDF exceeds the 100 MB limit."
                        )

                    digest.update(chunk)
                    temporary_file.write(chunk)

                temporary_file.flush()
                os.fsync(temporary_file.fileno())

        if total_size == 0:
            raise ValueError("PDF file is empty.")

        return temporary_path, digest.hexdigest()

    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

        raise


def install_verified_pdf(
    staged_path,
    final_path,
    expected_hash,
):
    final_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    try:
        # Atomic installation without overwriting
        # another worker's permanent PDF.
        os.link(staged_path, final_path)

    except FileExistsError:
        # Another registration may already have
        # installed the same content.
        pass

    if not final_path.is_file():
        raise RuntimeError(
            "Permanent PDF file is missing."
        )

    if calculate_file_hash(final_path) != expected_hash:
        raise RuntimeError(
            "Permanent PDF SHA256 mismatch. "
            "Existing file preserved for investigation."
        )


def register_pdf_file(
    *,
    source,
    collection_run,
    input_path,
    title,
    publication_date=None,
    source_url="",
    auto_dispatch=False,
    execution_token=None,
):
    """
    Register PDF content using database-enforced
    global SHA256 uniqueness.

    Returns:
        (SourceDocument, duplicate)

    Optional dispatch is persisted in the same transaction. Publication occurs only after commit.
    """

    validate_registration_input(source, title)

    storage_date = (
        publication_date or timezone.localdate()
    )

    relative_directory = (
        Path("newspapers")
        / str(storage_date.year)
        / f"{storage_date.month:02d}"
    )

    storage_directory = resolve_storage_path(
        relative_directory
    )

    storage_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    staged_path = None

    try:
        staged_path, file_hash = create_staged_pdf(
            input_path,
            storage_directory,
        )

        relative_path = (
            relative_directory / f"{file_hash}.pdf"
        )

        with transaction.atomic():

            collection_run = lock_registration_owner(
                collection_run_id=collection_run.pk,
                execution_token=execution_token,
            )

            document, created = (
                SourceDocument.objects.get_or_create(
                    file_hash=file_hash,
                    defaults={
                        "source": source,
                        "title": title,
                        "source_url": source_url,
                        "publication_date": publication_date,
                        "file_path": relative_path.as_posix(),
                        "document_type": "PDF",
                        "status": SourceDocument.Status.DOWNLOADED,
                        "downloaded_at": timezone.now(),
                    },
                )
            )

            document = (
                SourceDocument.objects
                .select_for_update()
                .get(pk=document.pk)
            )

            if not document.file_path:
                raise RuntimeError(
                    "Canonical document has no file path."
                )

            final_path = resolve_storage_path(
                document.file_path
            )

            install_verified_pdf(
                staged_path,
                final_path,
                file_hash,
            )

            CollectionRunDocument.objects.get_or_create(
                collection_run=collection_run,
                document=document,
            )

            if auto_dispatch:
                from documents.services.processing_dispatcher import (
                    dispatch_document_processing,
                )

                accepted = dispatch_document_processing(
                    document.id
                )

                if created and not accepted:
                    raise RuntimeError(
                        "New document could not obtain "
                        "a persistent processing dispatch."
                    )

            return document, not created

    finally:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
