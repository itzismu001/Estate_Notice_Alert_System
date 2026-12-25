from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from monitoring.models import MonitoringReevaluation


def recover_reevaluations(*, apply=False, limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    cutoff = timezone.now() - timedelta(minutes=5)

    eligible = MonitoringReevaluation.objects.filter(
        status="FAILED",
        attempt_count__lt=3,
        updated_at__lte=cutoff,
    )

    ids = list(
        eligible.order_by("updated_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )

    recovered = 0

    if apply:

        for job_id in ids:

            with transaction.atomic():

                job = (
                    eligible.select_for_update()
                    .filter(pk=job_id)
                    .first()
                )

                if not job:
                    continue

                job.status = "PENDING"
                job.started_at = None
                job.completed_at = None
                job.save(update_fields=[
                    "status",
                    "started_at",
                    "completed_at",
                    "updated_at",
                ])

                recovered += 1

    return {
        "dry_run": not apply,
        "selected": len(ids),
        "recovered": recovered,
        "job_ids": ids,
        "max_attempts": 3,
        "automatic_alert_allowed": False,
    }
