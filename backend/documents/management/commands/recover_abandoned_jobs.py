import json

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from documents.services.abandoned_job_detection import (
    DEFAULT_STALE_SECONDS,
    DEFAULT_LIMIT,
)

from documents.services.abandoned_job_recovery import (
    recover_abandoned_jobs,
)


class Command(BaseCommand):

    help = (
        "Recover processing jobs with expired heartbeats. "
        "Defaults to dry-run mode."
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

        mode = parser.add_mutually_exclusive_group()

        mode.add_argument(
            "--dry-run",
            action="store_true",
        )

        mode.add_argument(
            "--apply",
            action="store_true",
        )

    def handle(self, *args, **options):

        document_id = options["document_id"]

        if document_id is not None and document_id < 1:
            raise CommandError(
                "Document ID must be positive."
            )

        try:
            report = recover_abandoned_jobs(
                document_id=document_id,
                stale_seconds=options["stale_seconds"],
                limit=options["limit"],
                dry_run=not options["apply"],
            )

        except ValueError as error:
            raise CommandError(str(error)) from error

        self.stdout.write(
            json.dumps(report, indent=2)
        )

        if report["errors"]:
            raise CommandError(
                "One or more recovery operations failed."
            )
