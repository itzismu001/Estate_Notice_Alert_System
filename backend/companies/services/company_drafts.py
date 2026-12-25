from collections.abc import Mapping

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework.exceptions import APIException, ValidationError

from companies.internal_api import InternalCompanySerializer
from companies.internal_permissions import has_internal_permission
from companies.models import (
    Company,
    CompanyRegistrationDraft,
    CompanyRegistrationHistory,
)

from companies.services.internal_roles import (
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
    get_internal_role,
)


class DraftConflict(APIException):
    status_code = 409
    default_detail = "Draft revision or status conflict."


ALLOWED_FIELDS = {
    "company_code",
    "name",
    "registration_number",
    "contact_person",
    "email",
    "phone",
    "address",
    "city",
    "state",
    "postal_code",
    "notes",
}


def clean_payload(payload):

    if not isinstance(payload, Mapping):
        raise ValidationError("Invalid company details.")

    unknown = set(payload) - ALLOWED_FIELDS

    if unknown:
        raise ValidationError({
            key: "This field cannot be submitted."
            for key in sorted(unknown)
        })

    cleaned = {}

    for key, value in payload.items():

        if not isinstance(value, str):
            raise ValidationError({
                key: "A text value is required."
            })

        maximum = (
            Company._meta.get_field(key).max_length
            or 5000
        )

        value = value.strip()

        if len(value) > maximum:
            raise ValidationError({
                key: "Value is too long."
            })

        cleaned[key] = value

    return cleaned


def locked_actor(actor):

    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("Authentication required.")

    user = get_object_or_404(
        get_user_model().objects.select_for_update(),
        pk=actor.pk,
    )

    role = get_internal_role(user)

    if role not in {ROLE_OWNER, ROLE_MANAGER, ROLE_EMPLOYEE}:
        raise PermissionDenied("Invalid internal role.")

    return user, role


def visible_drafts(actor):

    role = get_internal_role(actor)

    queryset = CompanyRegistrationDraft.objects.select_related(
        "created_by",
        "reviewed_by",
        "approved_company",
    )

    if role in {ROLE_OWNER, ROLE_MANAGER}:
        return queryset

    if role == ROLE_EMPLOYEE:
        return queryset.filter(created_by=actor)

    return queryset.none()


def lock_draft(actor, role, draft_id):

    queryset = CompanyRegistrationDraft.objects.select_for_update()

    if role == ROLE_EMPLOYEE:
        queryset = queryset.filter(created_by=actor)

    return get_object_or_404(queryset, pk=draft_id)


def verify_revision(draft, expected_revision):

    if draft.revision != expected_revision:
        raise DraftConflict("The draft has changed. Refresh and retry.")


def record_history(
    draft,
    actor,
    action,
    previous_status="",
    reason="",
):
    CompanyRegistrationHistory.objects.create(
        draft=draft,
        actor=actor,
        action=action,
        previous_status=previous_status,
        new_status=draft.status,
        revision=draft.revision,
        payload_snapshot=draft.payload,
        reason=reason,
    )


@transaction.atomic
def create_company_draft(*, actor, payload):

    actor, _ = locked_actor(actor)

    draft = CompanyRegistrationDraft.objects.create(
        created_by=actor,
        payload=clean_payload(payload),
    )

    record_history(draft, actor, "CREATED")

    return draft


@transaction.atomic
def edit_company_draft(
    *,
    actor,
    draft_id,
    expected_revision,
    payload,
):
    actor, role = locked_actor(actor)
    draft = lock_draft(actor, role, draft_id)

    if draft.created_by_id != actor.pk:
        raise PermissionDenied(
            "Only the draft creator can edit it."
        )

    verify_revision(draft, expected_revision)

    if draft.status not in {"DRAFT", "RETURNED"}:
        raise DraftConflict(
            "Only draft or returned registrations can be edited."
        )

    previous = draft.status

    draft.payload = clean_payload({
        **draft.payload,
        **clean_payload(payload),
    })

    draft.revision += 1
    draft.save()

    record_history(
        draft, actor, "EDITED", previous
    )

    return draft


@transaction.atomic
def submit_company_draft(
    *,
    actor,
    draft_id,
    expected_revision,
):
    actor, role = locked_actor(actor)
    draft = lock_draft(actor, role, draft_id)

    if draft.created_by_id != actor.pk:
        raise PermissionDenied(
            "Only the creator can submit the draft."
        )

    verify_revision(draft, expected_revision)

    if draft.status not in {"DRAFT", "RETURNED"}:
        raise DraftConflict("Draft cannot be submitted.")

    serializer = InternalCompanySerializer(
        data=draft.payload
    )

    serializer.is_valid(raise_exception=True)

    previous = draft.status

    draft.payload = {
        key: value
        for key, value in serializer.validated_data.items()
        if key in ALLOWED_FIELDS
    }

    draft.status = "SUBMITTED"
    draft.reviewed_by = None
    draft.reviewed_at = None
    draft.review_reason = ""
    draft.revision += 1

    draft.save()

    record_history(
        draft, actor, "SUBMITTED", previous
    )

    return draft


@transaction.atomic
def review_company_draft(
    *,
    actor,
    draft_id,
    expected_revision,
    action,
    reason,
):
    actor, role = locked_actor(actor)

    if (
        role not in {ROLE_OWNER, ROLE_MANAGER}
        or not has_internal_permission(
            actor, "companies.add_company"
        )
    ):
        raise PermissionDenied(
            "Manager authorization is required."
        )

    draft = lock_draft(actor, role, draft_id)

    verify_revision(draft, expected_revision)

    if draft.status != "SUBMITTED":
        raise DraftConflict(
            "Only submitted drafts can be reviewed."
        )

    if action not in {"APPROVED", "RETURNED", "REJECTED"}:
        raise ValidationError("Invalid review action.")

    if not isinstance(reason, str):
        raise ValidationError("A review reason is required.")

    reason = reason.strip()

    if not reason or len(reason) > 2000:
        raise ValidationError("A valid review reason is required.")

    previous = draft.status

    if action == "APPROVED":

        serializer = InternalCompanySerializer(
            data=draft.payload
        )

        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():
                company = serializer.save(
                    created_by=actor,
                    status="ACTIVE",
                )
        except IntegrityError as exc:
            raise DraftConflict(
                "Company details conflict with an existing record."
            ) from exc

        draft.approved_company = company

    draft.status = action
    draft.reviewed_by = actor
    draft.reviewed_at = timezone.now()
    draft.review_reason = reason
    draft.revision += 1

    draft.save()

    record_history(
        draft,
        actor,
        action,
        previous,
        reason,
    )

    return draft
