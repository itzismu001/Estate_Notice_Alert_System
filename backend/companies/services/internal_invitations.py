"""Secure internal account invitation services."""

import hashlib
import secrets

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from companies.models import InternalAccountInvitation

from companies.services.internal_roles import (
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
    ROLE_GROUPS,
    ROLE_PERMISSIONS,
    EMPLOYEE_GROUP,
    get_internal_role,
)


class InvitationConflict(Exception):
    pass


def hash_invitation_code(code):
    return hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()


def normalize_invitation_email(email):

    if not isinstance(email, str):
        raise ValidationError("Invalid email address.")

    email = email.strip().lower()

    if len(email) > 254:
        raise ValidationError("Email is too long.")

    validate_email(email)

    return email


def configured_group(role):

    if role not in ROLE_GROUPS:
        raise ValidationError("Invalid invitation role.")

    try:
        group = Group.objects.get(
            name=ROLE_GROUPS[role]
        )
    except Group.DoesNotExist:
        raise ValidationError(
            "Internal permission groups are not configured."
        )

    actual = {
        f"{app}.{codename}"
        for app, codename in group.permissions.values_list(
            "content_type__app_label",
            "codename",
        )
    }

    if actual != ROLE_PERMISSIONS[role]:
        raise ValidationError(
            "Permission group configuration is invalid."
        )

    return group


def locked_actor(actor):

    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("Authentication required.")

    User = get_user_model()

    try:
        return User.objects.select_for_update().get(
            pk=actor.pk
        )
    except User.DoesNotExist:
        raise PermissionDenied("Invalid account.")


@transaction.atomic
def issue_invitation(
    *,
    actor,
    email,
    role,
    ttl_hours=24,
):
    actor = locked_actor(actor)
    actor_role = get_internal_role(actor)

    if actor_role not in {ROLE_OWNER, ROLE_MANAGER}:
        raise PermissionDenied(
            "Invitation authority is required."
        )

    if role not in {ROLE_MANAGER, ROLE_EMPLOYEE}:
        raise ValidationError("Invalid invitation role.")

    if actor_role == ROLE_MANAGER and role != ROLE_EMPLOYEE:
        raise PermissionDenied(
            "Managers can invite employees only."
        )

    if (
        type(ttl_hours) is not int
        or not 1 <= ttl_hours <= 72
    ):
        raise ValidationError(
            "Expiry must be between 1 and 72 hours."
        )

    email = normalize_invitation_email(email)
    group = configured_group(role)

    User = get_user_model()

    if User.objects.filter(email__iexact=email).exists():
        raise InvitationConflict(
            "An account already exists for this email."
        )

    now = timezone.now()

    previous = (
        InternalAccountInvitation.objects
        .select_for_update()
        .filter(
            email__iexact=email,
            used_at__isnull=True,
            revoked_at__isnull=True,
        )
        .first()
    )

    if previous:
        if previous.expires_at > now:
            raise InvitationConflict(
                "An active invitation already exists."
            )

        if (
            actor_role == ROLE_MANAGER
            and previous.group.name != EMPLOYEE_GROUP
        ):
            raise PermissionDenied(
                "Owner authorization is required."
            )

        previous.revoked_at = now
        previous.revoked_by = actor

        previous.save(
            update_fields=[
                "revoked_at",
                "revoked_by",
            ]
        )

    # Recheck after locking any existing invitation.
    # Another transaction may have registered this email.
    if User.objects.filter(email__iexact=email).exists():
        raise InvitationConflict(
            "An account already exists for this email."
        )

    code = secrets.token_urlsafe(32)

    try:
        with transaction.atomic():
            invitation = InternalAccountInvitation.objects.create(
                email=email,
                token_hash=hash_invitation_code(code),
                group=group,
                issued_by=actor,
                expires_at=now + timedelta(hours=ttl_hours),
            )
    except IntegrityError as exc:
        raise InvitationConflict(
            "Invitation could not be created."
        ) from exc

    return invitation, code


@transaction.atomic
def revoke_invitation(*, actor, invitation_id):

    actor = locked_actor(actor)
    actor_role = get_internal_role(actor)

    if actor_role not in {ROLE_OWNER, ROLE_MANAGER}:
        raise PermissionDenied(
            "Invitation authority is required."
        )

    invitation = (
        InternalAccountInvitation.objects
        .select_for_update()
        .get(pk=invitation_id)
    )

    if (
        actor_role == ROLE_MANAGER
        and invitation.group.name != EMPLOYEE_GROUP
    ):
        raise PermissionDenied(
            "Owner authorization is required."
        )

    if invitation.used_at or invitation.revoked_at:
        raise InvitationConflict(
            "Invitation is already closed."
        )

    invitation.revoked_at = timezone.now()
    invitation.revoked_by = actor

    invitation.save(
        update_fields=["revoked_at", "revoked_by"]
    )

    return invitation


class RegistrationRejected(Exception):
    pass


@transaction.atomic
def redeem_invitation(
    *,
    email,
    username,
    first_name,
    last_name="",
    password,
    password_confirm,
    invitation_code,
):
    from django.conf import settings
    from django.contrib.auth.password_validation import (
        validate_password,
    )

    # Registration remains disabled unless the security
    # boundary is configured.
    middleware = (
        "companies.access_boundary."
        "InternalAccessBoundaryMiddleware"
    )

    authentication = (
        "companies.access_boundary."
        "OwnerBasicAuthentication"
    )

    auth_classes = settings.REST_FRAMEWORK.get(
        "DEFAULT_AUTHENTICATION_CLASSES", []
    )

    if (
        middleware not in settings.MIDDLEWARE
        or authentication not in auth_classes
        or "rest_framework.authentication.BasicAuthentication"
            in auth_classes
    ):
        raise RegistrationRejected(
            "Registration is currently unavailable."
        )

    email = normalize_invitation_email(email)

    User = get_user_model()

    username = User.normalize_username(username).strip()

    User._meta.get_field("username").clean(
        username, None
    )

    if not 12 <= len(password) <= 128:
        raise ValidationError(
            "Password must contain 12 to 128 characters."
        )

    if password != password_confirm:
        raise ValidationError("Passwords do not match.")

    if not isinstance(invitation_code, str):
        raise RegistrationRejected("Invalid invitation.")

    invitation_code = invitation_code.strip()

    if not 1 <= len(invitation_code) <= 128:
        raise RegistrationRejected("Invalid invitation.")

    invite = (
        InternalAccountInvitation.objects
        .select_for_update()
        .filter(
            token_hash=hash_invitation_code(invitation_code)
        )
        .first()
    )

    if (
        invite is None
        or invite.used_at is not None
        or invite.revoked_at is not None
        or invite.expires_at <= timezone.now()
        or invite.email != email
    ):
        raise RegistrationRejected(
            "Invalid or unavailable invitation."
        )

    role = next(
        (
            role
            for role, name in ROLE_GROUPS.items()
            if name == invite.group.name
        ),
        None,
    )

    if role not in {ROLE_MANAGER, ROLE_EMPLOYEE}:
        raise RegistrationRejected("Invalid invitation role.")

    issuer_role = get_internal_role(invite.issued_by)

    if issuer_role not in {ROLE_OWNER, ROLE_MANAGER}:
        raise RegistrationRejected(
            "Invitation authorization is no longer valid."
        )

    if issuer_role == ROLE_MANAGER and role != ROLE_EMPLOYEE:
        raise RegistrationRejected("Invalid invitation role.")

    group = configured_group(role)

    if (
        User.objects.filter(username__iexact=username).exists()
        or User.objects.filter(email__iexact=email).exists()
    ):
        raise RegistrationRejected(
            "An account already exists."
        )

    user = User(
        username=username,
        email=email,
        first_name=first_name,
        last_name=last_name,
        is_staff=True,
        is_active=True,
        is_superuser=False,
    )

    validate_password(password, user=user)

    user.set_password(password)

    try:
        with transaction.atomic():
            user.save(force_insert=True)

            user.groups.add(group)

            invite.used_by = user
            invite.used_at = timezone.now()

            invite.save(
                update_fields=["used_by", "used_at"]
            )

    except IntegrityError as exc:
        raise RegistrationRejected(
            "Account registration could not be completed."
        ) from exc

    return user
