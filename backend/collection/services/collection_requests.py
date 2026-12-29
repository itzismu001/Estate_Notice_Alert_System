from datetime import date

from django.db import transaction

from rest_framework.exceptions import ValidationError

from collection.models import CollectionRun, ScheduledCollectionSource

from collection.serializers import (
    CollectionRunCreateSerializer,
)

from sources.models import Source

from collection.services.newspaper_providers import (
    ProviderConfigurationError,
    resolve_newspaper_provider,
)


REQUEST_SCHEMA_VERSION = 1


def build_manual_request(pdf_list):
    """
    Validate and normalize a manual collection request
    into a JSON-compatible payload.
    """

    serializer = CollectionRunCreateSerializer(
        data={
            "pdf_list": pdf_list,
        }
    )

    serializer.is_valid(
        raise_exception=True,
    )

    normalized = []

    for pdf in serializer.validated_data["pdf_list"]:

        publication_date = pdf.get(
            "publication_date"
        )

        normalized.append({
            "source_id": pdf["source_id"],
            "pdf_url": pdf["pdf_url"],
            "title": pdf["title"],
            "publication_date": (
                publication_date.isoformat()
                if publication_date
                else None
            ),
        })

    return {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_type": "MANUAL",
        "pdf_list": normalized,
    }


def build_scheduled_request(
    *,
    source_id,
    publication_date,
):
    """
    Validate and normalize a scheduled newspaper
    collection request.
    """

    if type(source_id) is not int or source_id < 1:

        raise ValidationError(
            "Invalid source ID."
        )

    if type(publication_date) is not date:

        raise ValidationError(
            "Publication date must be a date."
        )

    source = Source.objects.filter(
        pk=source_id,
        is_active=True,
        source_type=Source.SourceType.NEWSPAPER,
    ).first()

    if source is None:

        raise ValidationError(
            "Newspaper source does not exist "
            "or is inactive."
        )

    try:
        definition = resolve_newspaper_provider(source.name)
    except ProviderConfigurationError as error:
        raise ValidationError(
            "Source is not supported by the current Indupaper collector. "
            "No valid approved publisher feed is configured."
        ) from error

    return {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_type": "SCHEDULED",
        "provider": definition.provider,
        "source_id": source.id,
        "publication_date": (
            publication_date.isoformat()
        ),
    }


@transaction.atomic
def create_manual_collection_request(pdf_list):
    """
    Persist a validated manual collection request.

    No Celery task is submitted by this function.
    """

    payload = build_manual_request(
        pdf_list
    )

    collection_run = CollectionRun.objects.create(
        request_type=(
            CollectionRun.RequestType.MANUAL
        ),
        request_payload=payload,
        request_schema_version=(
            REQUEST_SCHEMA_VERSION
        ),
        status=CollectionRun.Status.PENDING,
    )

    return collection_run


@transaction.atomic
def create_scheduled_collection_request(
    *,
    source_id,
    publication_date,
    schedule_id=None,
):
    """
    Persist a validated scheduled collection request.

    No download or Celery publication is performed.
    """

    payload = build_scheduled_request(
        source_id=source_id,
        publication_date=publication_date,
    )

    schedule = None
    if schedule_id is not None:
        schedule = ScheduledCollectionSource.objects.select_for_update().filter(
            pk=schedule_id, source_id=source_id, is_enabled=True,
        ).first()
        if schedule is None:
            raise ValidationError("Scheduled source is unavailable.")
        schedule.full_clean()

        existing = CollectionRun.objects.filter(
            scheduled_source=schedule,
            scheduled_local_date=publication_date,
        ).first()
        if existing is not None:
            return existing

    collection_run = CollectionRun.objects.create(
        request_type=(
            CollectionRun.RequestType.SCHEDULED
        ),
        request_payload=payload,
        request_schema_version=(
            REQUEST_SCHEMA_VERSION
        ),
        scheduled_source=schedule,
        scheduled_local_date=publication_date if schedule else None,
        status=CollectionRun.Status.PENDING,
    )

    return collection_run
