import json

from django.core.management.base import BaseCommand, CommandError

from notifications.services import recover_notification_deliveries


class Command(BaseCommand):
    help = "Recover queued, retryable, or interrupted WhatsApp notifications; defaults to dry-run."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            report = recover_notification_deliveries(limit=options["limit"], dry_run=not options["apply"])
        except ValueError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(report, indent=2))
