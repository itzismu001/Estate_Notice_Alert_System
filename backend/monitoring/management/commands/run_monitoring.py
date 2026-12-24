import json

from django.core.management.base import BaseCommand

from monitoring.services.pipeline import run_monitoring_pipeline
from monitoring.services.automation import execute_scheduled_monitoring


class Command(BaseCommand):
    help = "Execute the Phase 1 monitoring pipeline"

    def add_arguments(self, parser):
        parser.add_argument(
            "--run-id",
            type=int,
            default=None,
        )

    def handle(self, *args, **options):
        if options["run_id"] is not None:
            result = run_monitoring_pipeline(
                options["run_id"]
            )
        else:
            result = execute_scheduled_monitoring()

        self.stdout.write(
            json.dumps(
                result,
                indent=2,
                default=str,
            )
        )
