import json

from django.core.management.base import BaseCommand, CommandError

from monitoring.services.recovery_coordinator import coordinate_recovery


class Command(BaseCommand):
    help = "Coordinate collection and processing recovery."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        report = coordinate_recovery(
            apply=options["apply"]
        )

        self.stdout.write(
            json.dumps(report, indent=2, default=str)
        )

        if report.get("errors"):
            raise CommandError("Recovery coordination failed.")
