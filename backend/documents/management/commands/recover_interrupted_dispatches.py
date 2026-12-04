import json
import logging

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from documents.services.interrupted_dispatch_recovery import (
    DEFAULT_STALE_SECONDS,
    get_interrupted_dispatches,
    recover_interrupted_dispatch,
)


logger = logging.getLogger(__name__)


class Command(BaseCommand):

    help = (
        "Recover potentially interrupted processing "
        "dispatch submissions."
    )

    def add_arguments(self, parser):

        parser.add_argument(
            "--document-id",
            type=int,
            default=None,
        )

        parser.add_argument(
            "--limit",
            type=int,
            default=50,
        )

        parser.add_argument(
            "--stale-seconds",
            type=int,
            default=DEFAULT_STALE_SECONDS,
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
        limit = options["limit"]
        stale_seconds = options["stale_seconds"]

        dry_run = not options["apply"]

        if document_id is not None and document_id < 1:

            raise CommandError(
                "Document ID must be positive."
            )

        try:

            dispatches = get_interrupted_dispatches(
                document_id=document_id,
                stale_seconds=stale_seconds,
                limit=limit,
            )

        except ValueError as error:

            raise CommandError(str(error)) from error

        report = {
            "dry_run": dry_run,
            "stale_seconds": stale_seconds,
            "selected": len(dispatches),
            "recovered": 0,
            "would_recover": 0,
            "skipped": 0,
            "errors": 0,
            "results": [],
        }

        for dispatch in dispatches:

            try:

                result = recover_interrupted_dispatch(
                    dispatch.id,
                    stale_seconds=stale_seconds,
                    dry_run=dry_run,
                )

                action = result["action"]

                if action in (
                    "recovered",
                    "would_recover",
                    "skipped",
                ):

                    report[action] += 1

                report["results"].append(result)

            except Exception as error:

                report["errors"] += 1

                report["results"].append({
                    "dispatch_id": dispatch.id,
                    "action": "error",
                    "error": type(error).__name__,
                })

                logger.error(
                    "Interrupted recovery failed for dispatch %s (%s)",
                    dispatch.id,
                    type(error).__name__,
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
