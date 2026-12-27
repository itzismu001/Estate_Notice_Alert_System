import json
import logging

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from documents.models import ProcessingDispatch

from documents.services.submitted_dispatch_recovery import (
    DEFAULT_STALE_SECONDS,
    validate_stale_seconds,
    get_stale_submitted_dispatches,
    recover_submitted_dispatch,
)


logger = logging.getLogger(__name__)


class Command(BaseCommand):

    help = (
        "Investigate and manually recover potentially "
        "lost submitted processing dispatches."
    )

    def add_arguments(self, parser):

        parser.add_argument(
            "--document-id",
            type=int,
            default=None,
        )

        parser.add_argument(
            "--dispatch-id",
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

        parser.add_argument(
            "--confirm-recovery",
            action="store_true",
        )

    def handle(self, *args, **options):

        document_id = options["document_id"]
        dispatch_id = options["dispatch_id"]
        stale_seconds = options["stale_seconds"]
        limit = options["limit"]
        dry_run = not options["apply"]
        confirm_recovery = options["confirm_recovery"]

        if document_id is not None and document_id < 1:
            raise CommandError(
                "Document ID must be positive."
            )

        if dispatch_id is not None and dispatch_id < 1:
            raise CommandError(
                "Dispatch ID must be positive."
            )

        if not 1 <= limit <= 1000:
            raise CommandError(
                "Limit must be between 1 and 1000."
            )

        try:
            validate_stale_seconds(stale_seconds)
        except ValueError as error:
            raise CommandError(str(error)) from error

        if not dry_run:

            if not confirm_recovery:
                raise CommandError(
                    "--apply requires --confirm-recovery."
                )

            if dispatch_id is None:
                raise CommandError(
                    "--apply requires a specific --dispatch-id."
                )

        if dispatch_id is not None:

            queryset = ProcessingDispatch.objects.filter(
                pk=dispatch_id
            )

            if document_id is not None:
                queryset = queryset.filter(
                    document_id=document_id
                )

            dispatches = list(queryset)

            if not dispatches:
                raise CommandError(
                    "Matching dispatch not found."
                )

        else:

            dispatches = get_stale_submitted_dispatches(
                document_id=document_id,
                stale_seconds=stale_seconds,
                limit=limit,
            )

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

                result = recover_submitted_dispatch(
                    dispatch.id,
                    stale_seconds=stale_seconds,
                    dry_run=dry_run,
                    confirm_recovery=confirm_recovery,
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
                    "Submitted dispatch recovery failed "
                    "for dispatch %s (%s)",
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
