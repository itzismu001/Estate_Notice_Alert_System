import json

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from collection.services.abandoned_collection_detection import (
    DEFAULT_STALE_SECONDS,
    DEFAULT_LIMIT,
    inspect_abandoned_collection_runs,
)


class Command(BaseCommand):

    help = (
        "Inspect potentially abandoned collection runs "
        "without modifying database records."
    )

    def add_arguments(self, parser):

        parser.add_argument(
            "--collection-run-id",
            type=int,
            default=None,
            help="Inspect a specific collection run.",
        )

        parser.add_argument(
            "--stale-seconds",
            type=int,
            default=DEFAULT_STALE_SECONDS,
            help="Minimum heartbeat age in seconds.",
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=DEFAULT_LIMIT,
            help="Maximum number of results.",
        )

    def handle(self, *args, **options):

        try:

            report = inspect_abandoned_collection_runs(
                collection_run_id=options[
                    "collection_run_id"
                ],
                stale_seconds=options[
                    "stale_seconds"
                ],
                limit=options["limit"],
            )

        except ValueError as error:

            raise CommandError(
                str(error)
            ) from error

        self.stdout.write(
            json.dumps(
                report,
                indent=2,
            )
        )
