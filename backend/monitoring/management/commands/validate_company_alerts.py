import json

from django.core.management.base import BaseCommand, CommandError

from monitoring.models import CompanyAlert
from monitoring.services.alert_validation import (
    validate_active_alerts,
)


class Command(BaseCommand):
    help = "Inspect or validate active company alerts."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--after-id", type=int, default=0)

    def handle(self, *args, **options):
        limit = options["limit"]
        after_id = options["after_id"]

        if not 1 <= limit <= 500:
            raise CommandError("Limit must be between 1 and 500.")

        if after_id < 0:
            raise CommandError("Invalid cursor.")

        if options["apply"]:
            report = validate_active_alerts(
                limit=limit,
                after_id=after_id,
            )
            report["dry_run"] = False
        else:
            ids = list(
                CompanyAlert.objects.filter(
                    status="ACTIVE",
                    pk__gt=after_id,
                ).order_by("pk").values_list(
                    "pk", flat=True
                )[:limit + 1]
            )

            selected = ids[:limit]

            report = {
                "dry_run": True,
                "selected": len(selected),
                "alert_ids": selected,
                "has_more": len(ids) > limit,
                "next_cursor": (
                    selected[-1]
                    if len(ids) > limit
                    else None
                ),
            }

        report["external_delivery"] = False

        self.stdout.write(
            json.dumps(report, indent=2)
        )

        if report.get("failed"):
            raise CommandError("Some alert validations failed.")
