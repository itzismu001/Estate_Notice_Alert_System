from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef

from companies.models import CompanyMembership

from monitoring.models import CompanyAlert, AlertReadStatus
from monitoring.services.alert_validation import validate_company_alert


def get_alert_user(user):
    if not user.is_authenticated:
        raise PermissionDenied

    current = get_user_model().objects.filter(
        pk=user.pk,
        is_active=True,
        is_staff=False,
        is_superuser=False,
    ).first()

    if not current:
        raise PermissionDenied

    return current


def get_company_alerts(user):
    user = get_alert_user(user)

    memberships = CompanyMembership.objects.filter(
        user=user,
        is_active=True,
        company__status="ACTIVE",
    )

    alerts = CompanyAlert.objects.filter(
        company_id__in=memberships.values("company_id"),
        status="ACTIVE",
    )

    from django.db.models import F

    alerts = alerts.filter(
        company_id=F("match__property__company_id")
    )

    valid_ids = [
        alert_id
        for alert_id in alerts.values_list("pk", flat=True)
        if validate_company_alert(alert_id)
    ]

    return alerts.filter(
        pk__in=valid_ids
    ).annotate(
        is_read=Exists(
            AlertReadStatus.objects.filter(
                alert_id=OuterRef("pk"),
                user=user,
            )
        )
    ).order_by("-created_at")


@transaction.atomic
def mark_alert_as_read(*, user, alert_id):
    user = get_alert_user(user)

    alert = get_company_alerts(user).filter(
        pk=alert_id
    ).first()

    if not alert:
        raise PermissionDenied

    receipt, created = AlertReadStatus.objects.get_or_create(
        alert=alert,
        user=user,
    )

    return {
        "alert_id": alert.pk,
        "is_read": True,
        "read_at": receipt.read_at,
    }


def get_unread_alert_count(user):
    return get_company_alerts(user).filter(
        is_read=False
    ).count()


@transaction.atomic
def mark_alert_as_unread(*, user, alert_id):
    user = get_alert_user(user)

    alert = get_company_alerts(user).filter(
        pk=alert_id
    ).first()

    if not alert:
        raise PermissionDenied

    AlertReadStatus.objects.filter(
        alert=alert,
        user=user,
    ).delete()

    return {
        "alert_id": alert.pk,
        "is_read": False,
    }
