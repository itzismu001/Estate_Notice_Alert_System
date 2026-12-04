import json

from django.core.management.base import BaseCommand, CommandError

from collection.services.collection_recovery import (
    DEFAULT_LIMIT, DEFAULT_STALE_SECONDS, recover_abandoned_collections,
)


class Command(BaseCommand):
    help = "Recover abandoned collection executions; defaults to a read-only preview."

    def add_arguments(self, parser):
        parser.add_argument("--stale-seconds", type=int, default=DEFAULT_STALE_SECONDS)
        parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            report = recover_abandoned_collections(
                stale_seconds=options["stale_seconds"],
                limit=options["limit"],
                dry_run=not options["apply"],
            )
        except ValueError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(report, indent=2))
        if report["errors"]:
            raise CommandError("One or more collection recovery operations failed.")
