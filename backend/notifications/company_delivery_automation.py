from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from notifications.models import CompanyAlertDelivery
from notifications.company_delivery_execution import (
    execute_mock_delivery,
)


def execute_due_mock_deliveries(*, limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    if (
        not getattr(settings, "WHATSAPP_USE_MOCK_PROVIDER", False)
        or getattr(settings, "WHATSAPP_DELIVERY_ENABLED", False)
    ):
        return {
            "status": "DISABLED",
            "external_delivery": False,
        }

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL required")

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s)",
            [817240123],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {
            "status": "SKIPPED",
            "external_delivery": False,
        }

    try:
        now = timezone.now()

        eligible_recipients = Q(
            recipient_key__startswith="MOCK:",
            recipient_address="",
            channel="WHATSAPP",
        )

        if getattr(
            settings,
            "COMPANY_CONTACT_MOCK_ENABLED",
            False,
        ):
            eligible_recipients |= Q(
                recipient_key__startswith="CONTACT:",
                channel__in=["WHATSAPP", "EMAIL"],
            )

        ids = list(
            CompanyAlertDelivery.objects.filter(
                eligible_recipients,
                alert__status="ACTIVE",
            ).filter(
                Q(
                    status="PENDING",
                    next_retry_at__isnull=True,
                )
                | Q(
                    status__in=["PENDING", "RETRY_WAIT"],
                    next_retry_at__lte=now,
                )
            ).order_by(
                "created_at", "pk"
            ).values_list("pk", flat=True)[:limit]
        )

        outcomes = []
        errors = []

        for delivery_id in ids:
            try:
                outcomes.append(
                    execute_mock_delivery(delivery_id)
                )
            except Exception as exc:
                errors.append({
                    "delivery_id": delivery_id,
                    "error": type(exc).__name__,
                })

        return {
            "status": "PARTIAL" if errors else "COMPLETED",
            "selected": len(ids),
            "executed": sum(
                bool(row.get("executed"))
                for row in outcomes
            ),
            "outcomes": outcomes,
            "errors": errors,
            "external_delivery": False,
        }

    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(%s)",
                [817240123],
            )
