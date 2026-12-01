"""Customer API access permissions."""

from rest_framework.permissions import BasePermission


class IsActiveCustomer(BasePermission):

    message = "An active customer account is required."

    def has_permission(self, request, view):

        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and not user.is_staff
            and not user.is_superuser
        )
