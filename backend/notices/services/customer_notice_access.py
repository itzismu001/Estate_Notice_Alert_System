"""Restricted notice access for authenticated customers."""

from django.http import Http404

from rest_framework.exceptions import PermissionDenied

from notices.models import Notice


def validate_customer_access(user):

    if not getattr(user, "is_authenticated", False):

        raise PermissionDenied(
            "Authentication is required."
        )

    if not getattr(user, "is_active", False):

        raise PermissionDenied(
            "Account is inactive."
        )


def customer_notice_queryset(user):

    validate_customer_access(user)

    return Notice.objects.filter(
        status=Notice.Status.APPROVED,
    )


def get_customer_notice(*, user, notice_id):

    queryset = customer_notice_queryset(user)

    try:

        return queryset.get(pk=notice_id)

    except Notice.DoesNotExist:

        raise Http404("Notice not found.")
