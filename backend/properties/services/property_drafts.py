import json
from collections.abc import Mapping

from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from rest_framework.exceptions import APIException, ValidationError

from companies.models import Company
from companies.internal_permissions import has_internal_permission
from companies.services.company_drafts import locked_actor
from companies.services.internal_roles import (
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
    get_internal_role,
)

from properties.models import (
    PropertyRegistrationDraft,
    PropertyRegistrationHistory,
)

from properties.portfolio_serializers import (
    StaffPropertySerializer,
)


class PropertyDraftConflict(APIException):
    status_code = 409
    default_detail = "Property draft revision or status conflict."


EDITABLE_STATUSES = {"DRAFT", "RETURNED"}


def clean_payload(payload):
    if not isinstance(payload, Mapping):
        raise ValidationError("Invalid property details.")

    serializer = StaffPropertySerializer()

    allowed = {
        name
        for name, field in serializer.fields.items()
        if not field.read_only
    } - {"company"}

    unknown = set(payload) - allowed

    if unknown:
        raise ValidationError({
            key: "This field cannot be submitted."
            for key in sorted(unknown)
        })

    try:
        encoded = json.dumps(
            dict(payload),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        raise ValidationError("Invalid property data.")

    if len(encoded.encode("utf-8")) > 100000:
        raise ValidationError("Property details are too large.")

    return json.loads(encoded)


def visible_property_drafts(actor):
    role = get_internal_role(actor)

    queryset = PropertyRegistrationDraft.objects.select_related(
        "company",
        "created_by",
        "reviewed_by",
        "approved_property",
    )

    if role in {ROLE_OWNER, ROLE_MANAGER}:
        return queryset

    if role == ROLE_EMPLOYEE:
        return queryset.filter(created_by=actor)

    return queryset.none()


def lock_draft(actor, role, draft_id):
    queryset = PropertyRegistrationDraft.objects.select_for_update()

    if role == ROLE_EMPLOYEE:
        queryset = queryset.filter(created_by=actor)

    return get_object_or_404(queryset, pk=draft_id)


def verify_revision(draft, expected_revision):
    if type(expected_revision) is not int:
        raise ValidationError("Invalid revision.")

    if draft.revision != expected_revision:
        raise PropertyDraftConflict(
            "Property draft has changed. Refresh and retry."
        )


def verify_editable(draft, actor):
    if draft.created_by_id != actor.pk:
        raise PermissionDenied(
            "Only the draft creator can modify this registration."
        )

    if draft.status not in EDITABLE_STATUSES:
        raise PropertyDraftConflict(
            "Only draft or returned registrations can be modified."
        )


def active_company(company_id):
    company = get_object_or_404(
        Company.objects.select_for_update(),
        pk=company_id,
    )

    if company.status != "ACTIVE":
        raise ValidationError("Company must be active.")

    return company


def document_snapshot(draft):
    return list(
        draft.supporting_documents.filter(
            removed_at__isnull=True,
        ).order_by("pk").values(
            "id",
            "category",
            "reference",
            "original_name",
            "size_bytes",
            "sha256",
        )
    )


def record_history(
    draft,
    actor,
    action,
    previous_status="",
    reason="",
):
    return PropertyRegistrationHistory.objects.create(
        draft=draft,
        actor=actor,
        action=action,
        previous_status=previous_status,
        new_status=draft.status,
        revision=draft.revision,
        payload_snapshot=draft.payload,
        document_snapshot=document_snapshot(draft),
        reason=reason,
    )


def validate_registration(draft):
    payload = clean_payload(draft.payload)

    serializer = StaffPropertySerializer(
        data={
            **payload,
            "company": draft.company_id,
        }
    )

    serializer.is_valid(raise_exception=True)

    if not serializer.validated_data.get("identifiers"):
        raise ValidationError({
            "identifiers": "At least one property identifier is required."
        })

    return serializer


@transaction.atomic
def create_property_draft(*, actor, company_id, payload):
    actor, role = locked_actor(actor)

    company = active_company(company_id)

    draft = PropertyRegistrationDraft.objects.create(
        company=company,
        created_by=actor,
        payload=clean_payload(payload),
    )

    record_history(draft, actor, "CREATED")

    return draft


@transaction.atomic
def edit_property_draft(
    *,
    actor,
    draft_id,
    expected_revision,
    payload,
):
    actor, role = locked_actor(actor)

    draft = lock_draft(actor, role, draft_id)

    verify_revision(draft, expected_revision)
    verify_editable(draft, actor)
    active_company(draft.company_id)

    previous = draft.status

    draft.payload = clean_payload({
        **draft.payload,
        **clean_payload(payload),
    })

    draft.revision += 1
    draft.save()

    record_history(
        draft,
        actor,
        "EDITED",
        previous,
    )

    return draft


@transaction.atomic
def submit_property_draft(
    *,
    actor,
    draft_id,
    expected_revision,
):
    actor, role = locked_actor(actor)

    draft = lock_draft(actor, role, draft_id)

    verify_revision(draft, expected_revision)
    verify_editable(draft, actor)
    active_company(draft.company_id)

    validate_registration(draft)

    previous = draft.status

    draft.status = "SUBMITTED"
    draft.reviewed_by = None
    draft.reviewed_at = None
    draft.review_reason = ""
    draft.revision += 1

    draft.save()

    record_history(
        draft,
        actor,
        "SUBMITTED",
        previous,
    )

    return draft


@transaction.atomic
def review_property_draft(
    *,
    actor,
    draft_id,
    expected_revision,
    decision,
    reason,
):
    from hashlib import sha256

    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.utils import timezone

    from property_files.models import PropertyDocument
    from property_files.forms import inspect_upload

    actor, role = locked_actor(actor)

    if role not in {ROLE_OWNER, ROLE_MANAGER}:
        raise PermissionDenied(
            "Only managers can review property registrations."
        )

    required_permissions = [
        "properties.add_property",
        "properties.add_propertyidentifier",
    ]

    if decision == "APPROVED":
        required_permissions.append(
            "property_files.add_propertydocument"
        )

    if not all(
        has_internal_permission(actor, permission)
        for permission in required_permissions
    ):
        raise PermissionDenied(
            "Property review permission required."
        )

    if decision not in {"APPROVED", "RETURNED", "REJECTED"}:
        raise ValidationError("Invalid review decision.")

    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError("Review reason is required.")

    reason = reason.strip()

    if len(reason) > 5000:
        raise ValidationError("Review reason is too long.")

    draft = lock_draft(actor, role, draft_id)

    verify_revision(draft, expected_revision)

    if draft.created_by_id == actor.pk:
        raise PermissionDenied(
            "You cannot review your own registration."
        )

    if draft.status != "SUBMITTED":
        raise PropertyDraftConflict(
            "Only submitted registrations can be reviewed."
        )

    previous = draft.status

    if decision == "APPROVED":
        active_company(draft.company_id)

        serializer = validate_registration(draft)

        documents = list(
            draft.supporting_documents
            .filter(removed_at__isnull=True)
            .select_for_update()
            .order_by("pk")
        )

        if len(documents) > MAX_DRAFT_DOCUMENTS:
            raise ValidationError(
                "Too many supporting documents."
            )

        if sum(
            document.size_bytes
            for document in documents
        ) > MAX_DRAFT_DOCUMENT_BYTES:
            raise ValidationError(
                "Supporting documents exceed the total size limit."
            )

        verified_documents = []
        hashes = set()

        for document in documents:
            data = bytes(document.content)

            digest = sha256(data).hexdigest()

            if (
                digest != document.sha256
                or len(data) != document.size_bytes
            ):
                raise ValidationError(
                    "Supporting document integrity check failed."
                )

            if digest in hashes:
                raise ValidationError(
                    "Duplicate supporting document detected."
                )

            hashes.add(digest)

            upload = SimpleUploadedFile(
                document.original_name,
                data,
            )

            try:
                checked_data, extension = inspect_upload(upload)
            except DjangoValidationError as exc:
                raise ValidationError(exc.messages) from exc

            if (
                checked_data != data
                or extension != document.extension
            ):
                raise ValidationError(
                    "Document format verification failed."
                )

            verified_documents.append((document, data))

        record = serializer.save(
            created_by=draft.created_by,
            monitoring_status="DRAFT",
        )

        for document, data in verified_documents:
            PropertyDocument.objects.create(
                property=record,
                category=document.category,
                reference=document.reference,
                document_date=document.document_date,
                original_name=document.original_name,
                extension=document.extension,
                size_bytes=document.size_bytes,
                sha256=document.sha256,
                content=data,
                uploaded_by=document.uploaded_by,
            )

        draft.approved_property = record

    draft.status = decision
    draft.reviewed_by = actor
    draft.reviewed_at = timezone.now()
    draft.review_reason = reason
    draft.revision += 1

    draft.save()

    record_history(
        draft,
        actor,
        decision,
        previous,
        reason,
    )

    return draft


MAX_DRAFT_DOCUMENTS = 20
MAX_DRAFT_DOCUMENT_BYTES = 50 * 1024 * 1024
MAX_LIFETIME_DOCUMENTS = 50
MAX_LIFETIME_DOCUMENT_BYTES = 100 * 1024 * 1024



@transaction.atomic
def upload_property_draft_document(
    *,
    actor,
    draft_id,
    expected_revision,
    upload,
    category,
    reference="",
    document_date=None,
):
    from hashlib import sha256
    from pathlib import Path

    from django.core.exceptions import (
        ValidationError as DjangoValidationError,
    )
    from django.db.models import Sum

    from property_files.forms import inspect_upload
    from property_files.models import (
        PropertyDocument,
        PropertyDraftDocument,
    )

    actor, role = locked_actor(actor)

    draft = lock_draft(actor, role, draft_id)

    verify_revision(draft, expected_revision)
    verify_editable(draft, actor)
    active_company(draft.company_id)

    if category not in PropertyDocument.Kind.values:
        raise ValidationError("Invalid document category.")

    if not isinstance(reference, str) or len(reference) > 150:
        raise ValidationError("Invalid document reference.")

    if upload is None:
        raise ValidationError("A document is required.")

    documents = draft.supporting_documents.filter(
        removed_at__isnull=True,
    )

    if documents.count() >= MAX_DRAFT_DOCUMENTS:
        raise ValidationError(
            "Maximum 20 active documents per registration."
        )

    try:
        data, extension = inspect_upload(upload)
    except DjangoValidationError as exc:
        raise ValidationError(exc.messages) from exc

    digest = sha256(data).hexdigest()

    if documents.filter(sha256=digest).exists():
        raise ValidationError(
            "This document has already been uploaded."
        )

    total_bytes = (
        documents.aggregate(total=Sum("size_bytes"))["total"]
        or 0
    )

    if total_bytes + len(data) > MAX_DRAFT_DOCUMENT_BYTES:
        raise ValidationError(
            "Total document size cannot exceed 50 MiB."
        )

    # Reuse previously removed content instead of storing
    # another copy of the same binary document.
    if draft.supporting_documents.filter(
        sha256=digest,
        removed_at__isnull=False,
    ).exists():
        raise ValidationError(
            "This file was previously removed. "
            "A controlled restoration operation is required."
        )

    all_documents = draft.supporting_documents.all()

    lifetime_bytes = (
        all_documents.aggregate(total=Sum("size_bytes"))["total"]
        or 0
    )

    if all_documents.count() >= MAX_LIFETIME_DOCUMENTS:
        raise ValidationError(
            "Registration document history limit reached."
        )

    if lifetime_bytes + len(data) > MAX_LIFETIME_DOCUMENT_BYTES:
        raise ValidationError(
            "Registration lifetime storage limit reached."
        )

    original_name = Path(upload.name).name

    document = PropertyDraftDocument(
        draft=draft,
        category=category,
        reference=reference.strip(),
        document_date=document_date,
        original_name=original_name,
        extension=extension,
        size_bytes=len(data),
        sha256=digest,
        content=data,
        uploaded_by=actor,
    )

    try:
        document.full_clean()
    except DjangoValidationError as exc:
        raise ValidationError(
            exc.message_dict
            if hasattr(exc, "message_dict")
            else exc.messages
        ) from exc

    document.save()

    draft.revision += 1

    draft.save(
        update_fields=["revision", "updated_at"],
    )

    record_history(
        draft,
        actor,
        "DOCUMENT_UPLOADED",
        draft.status,
        f"Document #{document.pk} uploaded.",
    )

    return document


@transaction.atomic
def remove_property_draft_document(
    *,
    actor,
    draft_id,
    document_id,
    expected_revision,
    reason,
):
    from django.utils import timezone

    actor, role = locked_actor(actor)

    draft = lock_draft(actor, role, draft_id)

    verify_revision(draft, expected_revision)
    verify_editable(draft, actor)
    active_company(draft.company_id)

    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError(
            "Document removal reason is required."
        )

    reason = reason.strip()

    if len(reason) > 5000:
        raise ValidationError("Removal reason is too long.")

    document = get_object_or_404(
        draft.supporting_documents.select_for_update(),
        pk=document_id,
        removed_at__isnull=True,
    )

    document.removed_at = timezone.now()
    document.removed_by = actor

    document.save(
        update_fields=[
            "removed_at",
            "removed_by",
        ],
    )

    draft.revision += 1

    draft.save(
        update_fields=["revision", "updated_at"],
    )

    record_history(
        draft,
        actor,
        "DOCUMENT_REMOVED",
        draft.status,
        f"Document #{document.pk}: {reason}",
    )

    return document
