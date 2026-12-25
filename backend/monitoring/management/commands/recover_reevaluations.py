import json

from django.core.management.base import BaseCommand

from monitoring.services.reevaluation_recovery import (
    recover_reevaluations,
)


class Command(BaseCommand):

    help = "Recover failed monitoring reevaluation jobs"

    def add_arguments(self, parser):

        parser.add_argument(
            "--apply",
            action="store_true",
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=100,
        )

    def handle(self, *args, **options):

        result = recover_reevaluations(
            apply=options["apply"],
            limit=options["limit"],
        )

        self.stdout.write(json.dumps(result))
