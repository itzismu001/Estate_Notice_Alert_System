"""Company-specific property access services."""

from django.core.exceptions import PermissionDenied

from companies.services.access import get_accessible_companies
from properties.models import Property


def get_accessible_properties(user):
    """Return properties belonging to authorized companies."""

    companies = get_accessible_companies(user)

    return (
        Property.objects
        .filter(company__in=companies)
        .select_related("company")
        .prefetch_related("identifiers")
    )


def can_access_property(user, property_id):
    if not property_id:
        return False

    return get_accessible_properties(user).filter(
        pk=property_id
    ).exists()


def require_property_access(user, property_id):

    result = get_accessible_properties(user).filter(
        pk=property_id
    ).first()

    if result is None:
        raise PermissionDenied(
            "You do not have access to this property."
        )

    return result


def get_monitorable_properties():
    """Internal service for daily newspaper matching."""

    return (
        Property.objects.filter(
            monitoring_status=Property.MonitoringStatus.ACTIVE,
            company__status="ACTIVE",
            identifiers__isnull=False,
        )
        .select_related("company")
        .prefetch_related("identifiers")
        .distinct()
    )
