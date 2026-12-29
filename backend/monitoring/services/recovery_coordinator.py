import json
import logging
from io import StringIO

from django.core.management import call_command
from django.db import connection

logger = logging.getLogger(__name__)

RECOVERY_LOCK_ID = 817240120

RECOVERY_COMMANDS = (
    "recover_abandoned_collections",
    "recover_collection_dispatches",
    "recover_abandoned_jobs",
    "recover_interrupted_dispatches",
    "recover_dispatches",
    "recover_submitted_dispatches",
    "recover_company_deliveries",
    "recover_reevaluations",
    "recover_stale_monitoring",
)


def coordinate_recovery(*, apply=False):
    if connection.in_atomic_block:
        raise RuntimeError("Recovery requires autocommit.")

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL is required.")

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(%s)",
            [RECOVERY_LOCK_ID],
        )
        acquired = cursor.fetchone()[0]

    if not acquired:
        return {"status": "SKIPPED", "reason": "Recovery already running"}

    report = {
        "status": "COMPLETED",
        "dry_run": not apply,
        "operations": {},
        "errors": [],
    }

    try:
        for command in RECOVERY_COMMANDS:
            output = StringIO()

            try:
                call_command(
                    command,
                    apply=(
                        apply
                        and command != "recover_submitted_dispatches"
                    ),
                    stdout=output,
                    limit=50,
                )

                operation = json.loads(output.getvalue())
                report["operations"][command] = operation

                if operation.get("errors"):
                    report["status"] = "PARTIAL"
                    report["errors"].append({
                        "command": command,
                        "error": "Recovery operations reported errors",
                    })

            except Exception as error:
                logger.exception("Recovery command failed: %s", command)

                report["errors"].append({
                    "command": command,
                    "error": type(error).__name__,
                })

                report["status"] = "PARTIAL"
                continue

        return report

    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(%s)",
                [RECOVERY_LOCK_ID],
            )
