import json

from django.core.management.base import BaseCommand, CommandError

from monitoring.services.stale_recovery import (
    recover_stale_monitoring_runs,
)


class Command(BaseCommand):
    help = "Safely recover stale monitoring results."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--stale-minutes", type=int, default=30)
        parser.add_argument("--run-id", type=int)

    def handle(self, *args, **options):
        try:
            report = recover_stale_monitoring_runs(
                apply=options["apply"],
                limit=options["limit"],
                stale_minutes=options["stale_minutes"],
                run_id=options["run_id"],
            )
        except (ValueError, RuntimeError) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            json.dumps(report, indent=2, default=str)
        )

        if report["errors"]:
            raise CommandError("Monitoring recovery reported errors.")
