from django.db import connection

from notifications.company_recipient_backfill import (
    resolve_waiting_recipients,
)

from notifications.company_recipient_reconciliation import (
    reconcile_pending_recipients,
)


def execute_recipient_maintenance(*, limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL required")

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s)",
            [817240124],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {
            "status": "SKIPPED",
            "external_delivery": False,
        }

    try:
        reconciliation = reconcile_pending_recipients(
            limit=limit
        )

        resolution = resolve_waiting_recipients(
            limit=limit
        )

        return {
            "status": (
                "COMPLETED"
                if reconciliation["status"] == "COMPLETED"
                and resolution["status"] == "COMPLETED"
                else "PARTIAL"
            ),
            "reconciliation": reconciliation,
            "resolution": resolution,
            "external_delivery": False,
        }

    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(%s)",
                [817240124],
            )
