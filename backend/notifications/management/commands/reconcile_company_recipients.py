import json

from django.core.management.base import BaseCommand

from notifications.company_recipient_reconciliation import (
    reconcile_pending_recipients,
)


class Command(BaseCommand):

    help = "Revalidate pending company recipient consent"

    def add_arguments(self, parser):

        parser.add_argument(
            "--limit",
            type=int,
            default=100,
        )

    def handle(self, *args, **options):

        result = reconcile_pending_recipients(
            limit=options["limit"]
        )

        self.stdout.write(
            json.dumps(result, indent=2)
        )
