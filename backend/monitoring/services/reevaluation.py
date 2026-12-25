from django.db import transaction
from django.db.models import Exists, F, OuterRef, Subquery
from django.utils import timezone

from companies.models import Company
from properties.models import Property
from notices.models import Notice
from matching.models import ScheduleAssociationReview

from monitoring.models import (
    MonitoringRun,
    MonitoringResult,
    MonitoringReevaluation,
)

from monitoring.services.notice_selection import (
    get_monitorable_notices,
)

from monitoring.services.matching_persistence import (
    persist_monitoring_candidate,
)

from monitoring.services.eligibility import (
    is_property_still_eligible,
)

from matching.services.verified_associations import (
    get_verified_associations,
)


def discover_reevaluations(*, run_id, limit=100):

    if not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    run = MonitoringRun.objects.get(pk=run_id)

    if run.status not in ("PARTIAL", "COMPLETED", "FAILED"):
        return {"created": 0, "reason": "Run is not finalized"}

    if not run.sources_initialized or not run.properties_initialized:
        return {"created": 0, "reason": "Run initialization incomplete"}

    latest = ScheduleAssociationReview.objects.filter(
        notice_id=OuterRef("notice_id")
    ).order_by("-pk").values("pk")[:1]

    reviews = ScheduleAssociationReview.objects.filter(
        pk=Subquery(latest),
        decision="VERIFIED",
        notice_id__in=get_monitorable_notices(run).filter(
            status="APPROVED"
        ).values("pk"),
    ).order_by("pk")

    created = 0

    for review in reviews.iterator():

        existing = MonitoringReevaluation.objects.filter(
            monitoring_result_id=OuterRef("pk"),
            notice_id=review.notice_id,
            association_review_id=review.pk,
        )

        results = run.results.filter(
            status__in=[
                "INCOMPLETE",
                "CANDIDATES_FOUND",
                "NO_CANDIDATES",
            ]
        ).filter(
            ~Exists(existing)
        ).order_by("pk")

        for result in results[:limit - created]:

            _, was_created = (
                MonitoringReevaluation.objects.get_or_create(
                    monitoring_result=result,
                    notice_id=review.notice_id,
                    association_review=review,
                )
            )

            created += int(was_created)

            if created >= limit:
                return {
                    "created": created,
                    "automatic_alert_allowed": False,
                }

    return {
        "created": created,
        "automatic_alert_allowed": False,
    }


@transaction.atomic
def execute_reevaluation(reevaluation_id):

    reference = MonitoringReevaluation.objects.get(
        pk=reevaluation_id
    )

    result = MonitoringResult.objects.get(
        pk=reference.monitoring_result_id
    )

    run = MonitoringRun.objects.select_for_update().get(
        pk=result.monitoring_run_id
    )

    job = MonitoringReevaluation.objects.select_for_update().get(
        pk=reevaluation_id
    )

    result = MonitoringResult.objects.select_for_update().get(
        pk=job.monitoring_result_id
    )

    if job.status != "PENDING":
        return {
            "id": job.pk,
            "status": job.status,
            "executed": False,
        }

    job.status = "RUNNING"
    job.started_at = timezone.now()
    job.attempt_count += 1
    job.save()

    def finish(status, outcome):

        job.status = status
        job.outcome = {
            **outcome,
            "automatic_alert_allowed": False,
        }

        job.completed_at = timezone.now()

        if outcome.get("match_id"):
            job.match_id = outcome["match_id"]

        job.save()

        return {
            "id": job.pk,
            "status": job.status,
            "outcome": job.outcome,
        }

    if run.status not in ("PARTIAL", "COMPLETED", "FAILED"):
        return finish("BLOCKED", {
            "reason": "Monitoring run is not finalized"
        })

    if not run.sources_initialized or not run.properties_initialized:
        return finish("BLOCKED", {
            "reason": "Monitoring initialization incomplete"
        })

    if result.status not in (
        "INCOMPLETE", "CANDIDATES_FOUND", "NO_CANDIDATES"
    ):
        return finish("BLOCKED", {
            "reason": "Monitoring result is not eligible"
        })

    if job.association_review.notice_id != job.notice_id:
        return finish("BLOCKED", {
            "reason": "Association notice identity mismatch"
        })

    prop = Property.objects.select_for_update().get(
        pk=result.property_id
    )

    Company.objects.select_for_update().get(
        pk=prop.company_id
    )

    notice = Notice.objects.select_for_update().get(
        pk=job.notice_id
    )

    if not is_property_still_eligible(prop.pk):
        return finish("BLOCKED", {
            "reason": "Property is no longer eligible"
        })

    if not get_monitorable_notices(run).filter(
        pk=notice.pk,
        status="APPROVED",
    ).exists():

        return finish("BLOCKED", {
            "reason": "Notice approval or coverage is invalid"
        })

    links = get_verified_associations(
        notice_id=notice.pk
    )

    latest = ScheduleAssociationReview.objects.filter(
        notice_id=notice.pk
    ).order_by("-pk").first()

    if (
        not links
        or not latest
        or latest.pk != job.association_review_id
        or latest.decision != "VERIFIED"
    ):
        return finish("BLOCKED", {
            "reason": "Association revision is no longer valid"
        })

    outcome = persist_monitoring_candidate(
        property=prop,
        notice=notice,
    )

    if outcome["status"] in ("CREATED", "SKIPPED"):
        return finish("COMPLETED", outcome)

    return finish("BLOCKED", outcome)


def execute_pending_reevaluations(*, limit=100):

    if not 1 <= limit <= 1000:
        raise ValueError("Invalid limit")

    ids = list(
        MonitoringReevaluation.objects.filter(
            status="PENDING"
        ).order_by("pk").values_list(
            "pk", flat=True
        )[:limit]
    )

    outcomes = []
    errors = []

    for job_id in ids:
        try:
            outcomes.append(
                execute_reevaluation(job_id)
            )

        except Exception as exc:

            MonitoringReevaluation.objects.filter(
                pk=job_id,
                status="PENDING",
            ).update(
                status="FAILED",
                attempt_count=F("attempt_count") + 1,
                error_message=str(exc)[:2000],
                completed_at=timezone.now(),
                updated_at=timezone.now(),
            )

            errors.append({
                "id": job_id,
                "error": str(exc),
            })

    return {
        "selected": len(ids),
        "outcomes": outcomes,
        "errors": errors,
        "automatic_alert_allowed": False,
    }
