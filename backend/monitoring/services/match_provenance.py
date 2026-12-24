from django.db import transaction

from matching.models import (
    PropertyMatch,
    ScheduleAssociationReview,
)

from monitoring.models import MonitoringMatchProvenance


def build_property_snapshot(property):
    return {
        "property_id": property.pk,
        "company_id": property.company_id,
        "state": property.state,
        "district": property.district,
        "taluk": property.taluk,
        "hobli": property.hobli,
        "village": property.village,
        "locality": property.locality,
        "identifiers": list(
            property.identifiers.order_by("pk").values(
                "id",
                "identifier_type",
                "value",
                "hissa_number",
            )
        ),
    }


@transaction.atomic
def record_match_provenance(*, match_id, revision_id):
    match = PropertyMatch.objects.select_for_update().get(
        pk=match_id
    )

    review = ScheduleAssociationReview.objects.get(
        pk=revision_id,
        notice_id=match.notice_id,
        decision="VERIFIED",
    )

    return MonitoringMatchProvenance.objects.create(
        match=match,
        association_review=review,
        evidence_digest=review.evidence_digest,
        assignments_snapshot=review.assignments,
        property_snapshot=build_property_snapshot(
            match.property
        ),
    )


def is_match_provenance_current(match):
    from matching.services.verified_associations import (
        get_verified_associations,
    )

    provenance = MonitoringMatchProvenance.objects.filter(
        match=match
    ).first()

    if not provenance:
        return False

    latest = ScheduleAssociationReview.objects.filter(
        notice_id=match.notice_id
    ).order_by("-pk").first()

    if not latest:
        return False

    if latest.pk != provenance.association_review_id:
        return False

    if latest.decision != "VERIFIED":
        return False

    if latest.evidence_digest != provenance.evidence_digest:
        return False

    if latest.assignments != provenance.assignments_snapshot:
        return False

    links = get_verified_associations(
        notice_id=match.notice_id
    )

    if not links:
        return False

    if provenance.property_snapshot != build_property_snapshot(
        match.property
    ):
        return False

    return True
