import json

from django.core.management.base import BaseCommand, CommandError

from monitoring.services.stale_recovery import (
    recover_stale_monitoring_runs,
)


class Command(BaseCommand):
    help = "Safely recover an interrupted monitoring run."

    def add_arguments(self, parser):
        parser.add_argument("run_id", type=int)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--stale-minutes", type=int, default=30)

    def handle(self, *args, **options):
        try:
            report = recover_stale_monitoring_runs(
                run_id=options["run_id"],
                apply=options["apply"],
                stale_minutes=options["stale_minutes"],
                limit=1,
            )
        except (ValueError, RuntimeError) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            json.dumps(report, indent=2, default=str)
        )

        if report["errors"]:
            raise CommandError("Monitoring recovery failed.")
