"""Allowlisted test notification automation."""

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from notifications.models import CompanyAlertDelivery
from notifications.company_test_execution import execute_test_delivery


def execute_due_test_deliveries(*, limit=10):

    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("Invalid limit")

    if not (
        settings.SETTINGS_MODULE
        == "config.settings_notification_test"
        and connection.settings_dict["NAME"]
        == "estate_notice_notification_test"
        and getattr(
            settings, "COMPANY_TEST_NOTIFICATION_ENABLED", False
        )
        and getattr(
            settings,
            "COMPANY_TEST_NOTIFICATION_AUTOMATION_ENABLED",
            False,
        )
        and not settings.WHATSAPP_DELIVERY_ENABLED
        and not settings.WHATSAPP_USE_MOCK_PROVIDER
        and not settings.COMPANY_CONTACT_MOCK_ENABLED
        and not settings.COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED
    ):
        return {"status": "DISABLED", "executed": 0}

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL required")

    if connection.in_atomic_block:
        raise RuntimeError("Automation requires autocommit")

    recipients = Q(pk__in=[])

    if settings.COMPANY_TEST_WHATSAPP_ENABLED:
        recipients |= Q(
            channel="WHATSAPP",
            recipient_address__in=(
                settings.COMPANY_TEST_WHATSAPP_RECIPIENTS
            ),
        )

    if settings.COMPANY_TEST_EMAIL_ENABLED:
        recipients |= Q(
            channel="EMAIL",
            recipient_address__in=(
                settings.COMPANY_TEST_EMAIL_RECIPIENTS
            ),
        )

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s)",
            [817240125],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {"status": "SKIPPED", "executed": 0}

    try:
        now = timezone.now()

        ids = list(
            CompanyAlertDelivery.objects.filter(
                recipients,
                alert_id__in=settings.COMPANY_TEST_ALERT_IDS,
                alert__status="ACTIVE",
                recipient_key__startswith="CONTACT:",
                provider_message_id="",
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
                    execute_test_delivery(delivery_id)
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
                bool(item.get("executed"))
                for item in outcomes
            ),
            "outcomes": outcomes,
            "errors": errors,
            "test_only": True,
        }

    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(%s)",
                [817240125],
            )
