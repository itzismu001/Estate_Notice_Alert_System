import json

from django.core.management.base import BaseCommand, CommandError

from monitoring.services.reevaluation import (
    discover_reevaluations,
    execute_pending_reevaluations,
)


class Command(BaseCommand):

    help = "Re-evaluate finalized monitoring results"

    def add_arguments(self, parser):

        parser.add_argument("--run-id", type=int, required=True)
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):

        if not options["apply"]:
            self.stdout.write(json.dumps({
                "dry_run": True,
                "run_id": options["run_id"],
                "message": "No database changes performed",
            }))
            return

        if not 1 <= options["limit"] <= 1000:
            raise CommandError("Limit must be between 1 and 1000")

        discovery = discover_reevaluations(
            run_id=options["run_id"],
            limit=options["limit"],
        )

        self.stdout.write(json.dumps({
            "discovery": discovery,
            "automatic_alert_allowed": False,
        }, default=str))
