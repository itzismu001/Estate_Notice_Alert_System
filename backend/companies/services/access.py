"""Company-level access control for customer-facing services."""

from django.core.exceptions import PermissionDenied

from companies.models import Company, CompanyMembership


def is_active_customer(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
    )


def get_accessible_companies(user):
    """Return active companies assigned to this customer."""

    if not is_active_customer(user):
        return Company.objects.none()

    return Company.objects.filter(
        status=Company.Status.ACTIVE,
        memberships__user=user,
        memberships__is_active=True,
    ).distinct()


def can_access_company(user, company_id):
    """Check whether a customer can access a company."""

    if not company_id:
        return False

    return get_accessible_companies(user).filter(
        pk=company_id
    ).exists()


def require_company_access(user, company_id):
    """Return the authorized company or deny access."""

    company = get_accessible_companies(user).filter(
        pk=company_id
    ).first()

    if company is None:
        raise PermissionDenied(
            "You do not have access to this company."
        )

    return company


def is_company_admin(user, company_id):
    """Check whether the customer is an active company admin."""

    if not is_active_customer(user):
        return False

    return CompanyMembership.objects.filter(
        company_id=company_id,
        company__status=Company.Status.ACTIVE,
        user=user,
        is_active=True,
        role=CompanyMembership.Role.COMPANY_ADMIN,
    ).exists()
