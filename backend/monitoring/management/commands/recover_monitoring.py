from django.core.management.base import BaseCommand

from monitoring.services.recovery import recover_monitoring_run
from monitoring.services.execution import execute_monitoring_run


class Command(BaseCommand):
    help = "Recover an interrupted monitoring run"

    def add_arguments(self, parser):
        parser.add_argument("run_id", type=int)
        parser.add_argument(
            "--execute",
            action="store_true",
        )

    def handle(self, *args, **options):
        result = recover_monitoring_run(
            options["run_id"]
        )

        self.stdout.write(str(result))

        if options["execute"] and result["status"] == "READY":
            outcome = execute_monitoring_run(
                options["run_id"]
            )

            self.stdout.write(str(outcome))
