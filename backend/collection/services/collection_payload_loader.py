from collection.models import CollectionRun
from collection.services.newspaper_providers import SUPPORTED_PROVIDERS

from collection.services.collection_requests import (
    REQUEST_SCHEMA_VERSION,
    build_manual_request,
)


class CollectionPayloadError(Exception):
    """Invalid or unavailable collection request."""


def load_manual_collection_payload(collection_run):
    """
    Load and validate a persisted manual collection
    request.

    Historical requests without stored payloads
    cannot be reconstructed.
    """

    if (
        collection_run.request_type
        != CollectionRun.RequestType.MANUAL
    ):
        raise CollectionPayloadError(
            "Collection run is not a manual request."
        )

    if (
        collection_run.request_schema_version
        != REQUEST_SCHEMA_VERSION
    ):
        raise CollectionPayloadError(
            "Unsupported collection request schema."
        )

    payload = collection_run.request_payload

    if not isinstance(payload, dict):
        raise CollectionPayloadError(
            "Persistent collection payload is missing "
            "or invalid."
        )

    if (
        payload.get("schema_version")
        != REQUEST_SCHEMA_VERSION
    ):
        raise CollectionPayloadError(
            "Payload schema version mismatch."
        )

    if payload.get("request_type") != "MANUAL":
        raise CollectionPayloadError(
            "Payload request type mismatch."
        )

    pdf_list = payload.get("pdf_list")

    if not isinstance(pdf_list, list) or not pdf_list:
        raise CollectionPayloadError(
            "Persistent PDF list is missing or empty."
        )

    try:

        normalized = build_manual_request(
            pdf_list
        )

    except Exception as error:

        raise CollectionPayloadError(
            f"Invalid persistent collection payload: {error}"
        ) from error

    return normalized["pdf_list"]


def load_scheduled_collection_payload(collection_run):
    """
    Load and validate a persistent scheduled request.

    Preserve the original publication date and
    revalidate the source before execution.
    """

    from datetime import date

    from rest_framework.exceptions import ValidationError

    from collection.services.collection_requests import (
        build_scheduled_request,
    )

    if (
        collection_run.request_type
        != CollectionRun.RequestType.SCHEDULED
    ):
        raise CollectionPayloadError(
            "Collection run is not a scheduled request."
        )

    if (
        collection_run.request_schema_version
        != REQUEST_SCHEMA_VERSION
    ):
        raise CollectionPayloadError(
            "Unsupported scheduled request schema."
        )

    payload = collection_run.request_payload

    if not isinstance(payload, dict):
        raise CollectionPayloadError(
            "Persistent scheduled payload is missing or invalid."
        )

    if (
        type(payload.get("schema_version")) is not int
        or payload["schema_version"] != REQUEST_SCHEMA_VERSION
    ):
        raise CollectionPayloadError(
            "Scheduled payload schema version mismatch."
        )

    if payload.get("request_type") != "SCHEDULED":
        raise CollectionPayloadError(
            "Scheduled payload request type mismatch."
        )

    provider = payload.get("provider")
    if not isinstance(provider, str) or provider not in SUPPORTED_PROVIDERS:
        raise CollectionPayloadError(
            "Unsupported scheduled collection provider."
        )

    source_id = payload.get("source_id")

    if type(source_id) is not int or source_id < 1:
        raise CollectionPayloadError(
            "Invalid scheduled source ID."
        )

    raw_date = payload.get("publication_date")

    if not isinstance(raw_date, str):
        raise CollectionPayloadError(
            "Scheduled publication date is missing or invalid."
        )

    try:
        publication_date = date.fromisoformat(raw_date)

    except ValueError as error:
        raise CollectionPayloadError(
            "Invalid scheduled publication date."
        ) from error

    if publication_date.isoformat() != raw_date:
        raise CollectionPayloadError(
            "Scheduled publication date must use YYYY-MM-DD."
        )

    try:
        normalized = build_scheduled_request(
            source_id=source_id,
            publication_date=publication_date,
        )

    except ValidationError as error:
        raise CollectionPayloadError(
            f"Invalid scheduled collection request: {error}"
        ) from error

    if normalized["provider"] != provider:
        raise CollectionPayloadError(
            "Persisted provider does not match the configured newspaper edition."
        )

    return normalized
