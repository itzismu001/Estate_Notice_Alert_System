"""Centralized authorization for the EstateGuard workspace."""

from rest_framework.permissions import BasePermission

from companies.services.internal_roles import (
    ROLE_OWNER,
    ROLE_MANAGER,
    ROLE_EMPLOYEE,
    ROLE_PERMISSIONS,
    get_internal_role,
)


def has_internal_permission(user, permission):
    role = get_internal_role(user)

    if role is None:
        return False

    if role == ROLE_OWNER:
        return user.has_perm(permission)

    # Directly assigned Django permissions cannot expand
    # an account beyond its approved role policy.
    if permission not in ROLE_PERMISSIONS.get(role, ()):
        return False

    return user.has_perm(permission)


class IsInternalMember(BasePermission):

    message = "An authorized EstateGuard account is required."

    def has_permission(self, request, view):
        return get_internal_role(request.user) in {
            ROLE_OWNER,
            ROLE_MANAGER,
            ROLE_EMPLOYEE,
        }


class IsInternalManager(BasePermission):

    message = "Manager authorization is required."

    def has_permission(self, request, view):
        return get_internal_role(request.user) in {
            ROLE_OWNER,
            ROLE_MANAGER,
        }


class InternalActionPermission(BasePermission):

    message = "You do not have permission for this operation."

    def has_permission(self, request, view):

        permission_map = getattr(
            view,
            "internal_permission_map",
            {},
        )

        action = getattr(view, "action", None)

        key = action or request.method

        required = permission_map.get(key)

        # Unconfigured operations are denied by default.
        if not required or isinstance(required, str):
            return False

        return all(
            has_internal_permission(
                request.user,
                permission,
            )
            for permission in required
        )
