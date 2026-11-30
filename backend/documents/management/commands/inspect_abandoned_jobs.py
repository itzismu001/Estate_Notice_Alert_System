import json

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from documents.services.abandoned_job_detection import (
    DEFAULT_STALE_SECONDS,
    DEFAULT_LIMIT,
    inspect_abandoned_jobs,
)


class Command(BaseCommand):

    help = (
        "Inspect potentially abandoned processing jobs "
        "without modifying database records."
    )

    def add_arguments(self, parser):

        parser.add_argument(
            "--document-id",
            type=int,
            default=None,
        )

        parser.add_argument(
            "--stale-seconds",
            type=int,
            default=DEFAULT_STALE_SECONDS,
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=DEFAULT_LIMIT,
        )

    def handle(self, *args, **options):

        document_id = options["document_id"]

        if document_id is not None and document_id < 1:
            raise CommandError(
                "Document ID must be positive."
            )

        try:
            result = inspect_abandoned_jobs(
                document_id=document_id,
                stale_seconds=options["stale_seconds"],
                limit=options["limit"],
            )

        except ValueError as error:
            raise CommandError(str(error)) from error

        self.stdout.write(
            json.dumps(result, indent=2)
        )
