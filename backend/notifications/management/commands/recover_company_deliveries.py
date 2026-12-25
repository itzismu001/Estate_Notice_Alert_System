import json

from django.core.management.base import BaseCommand

from notifications.company_delivery_recovery import (
    recover_company_deliveries,
)


class Command(BaseCommand):
    help = "Recover interrupted company alert deliveries"

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true"
        )
        parser.add_argument(
            "--limit", type=int, default=100
        )

    def handle(self, *args, **options):
        result = recover_company_deliveries(
            apply=options["apply"],
            limit=options["limit"],
        )

        self.stdout.write(
            json.dumps(result, indent=2)
        )
