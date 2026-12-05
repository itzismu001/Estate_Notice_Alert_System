import json
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from collection.models import CollectionDispatch
from collection.services.collection_recovery import (
    DEFAULT_LIMIT, DEFAULT_STALE_SECONDS,
    recover_interrupted_collection_dispatch,
)
from collection.services.collection_dispatch_requests import publish_collection_dispatch
from collection.tasks import execute_collection_run_task, execute_scheduled_collection_task


class Command(BaseCommand):
    help = "Recover interrupted or due collection task publications; defaults to dry-run."

    def add_arguments(self, parser):
        parser.add_argument("--stale-seconds", type=int, default=DEFAULT_STALE_SECONDS)
        parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        dry_run = not options["apply"]
        stale_seconds = options["stale_seconds"]
        limit = options["limit"]
        if stale_seconds < DEFAULT_STALE_SECONDS:
            raise CommandError("Stale threshold must be at least 300 seconds.")
        if not 1 <= limit <= 1000:
            raise CommandError("Limit must be between 1 and 1000.")
        cutoff = timezone.now() - timedelta(seconds=stale_seconds)
        interrupted = list(CollectionDispatch.objects.filter(status=CollectionDispatch.Status.SUBMITTING).filter(
            last_attempt_at__lte=cutoff,
        ).order_by("last_attempt_at", "id")[:limit])
        results = [recover_interrupted_collection_dispatch(d.pk, stale_seconds=stale_seconds, dry_run=dry_run) for d in interrupted]
        due = list(CollectionDispatch.objects.filter(
            status__in=[CollectionDispatch.Status.PENDING, CollectionDispatch.Status.RETRY_WAIT],
            collection_run__status="PENDING",
        ).filter(next_retry_at__isnull=True)[:max(0, limit - len(results))])
        due += list(CollectionDispatch.objects.filter(
            status=CollectionDispatch.Status.RETRY_WAIT,
            next_retry_at__lte=timezone.now(),
            collection_run__status="PENDING",
        ).order_by("next_retry_at", "id")[:max(0, limit - len(results) - len(due))])
        publication = []
        if not dry_run:
            for dispatch in due:
                task = execute_scheduled_collection_task if dispatch.collection_run.request_type == "SCHEDULED" else execute_collection_run_task
                updated, submitted = publish_collection_dispatch(dispatch.id, task)
                publication.append({"dispatch_id": updated.id, "status": updated.status, "submitted": submitted})
        else:
            publication = [{"dispatch_id": d.id, "status": d.status, "would_submit": True} for d in due]
        report = {"dry_run": dry_run, "stale_seconds": stale_seconds, "interrupted_selected": len(interrupted), "due_selected": len(due), "interrupted": results, "publication": publication}
        self.stdout.write(json.dumps(report, indent=2, default=str))
