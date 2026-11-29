import json

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from documents.services.dispatch_recovery import (
    recover_due_dispatches,
)


class Command(BaseCommand):

    help = (
        "Recover pending and overdue processing "
        "dispatch requests independently of Celery."
    )

    def add_arguments(self, parser):

        parser.add_argument(
            "--document-id",
            type=int,
            default=None,
            help="Recover requests for a specific document.",
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="Maximum requests to examine.",
        )

        mode = parser.add_mutually_exclusive_group()

        mode.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview requests without submitting tasks.",
        )

        mode.add_argument(
            "--apply",
            action="store_true",
            help="Submit eligible persistent requests.",
        )

    def handle(self, *args, **options):

        document_id = options["document_id"]
        limit = options["limit"]

        if document_id is not None and document_id < 1:

            raise CommandError(
                "Document ID must be positive."
            )

        if limit < 1 or limit > 1000:

            raise CommandError(
                "Limit must be between 1 and 1000."
            )

        report = recover_due_dispatches(
            document_id=document_id,
            limit=limit,
            dry_run=not options["apply"],
        )

        self.stdout.write(
            json.dumps(
                report,
                indent=4,
                default=str,
            )
        )

        if report["errors"]:

            raise CommandError(
                "One or more recovery operations failed."
            )
