from monitoring.models import NoticeAssociationReview

from monitoring.services.association_integrity import (
    check_association_integrity,
)


def get_verified_associations(notice_id):
    """
    Retrieve administrator-approved, current associations.

    This service is read-only.
    It does not authorize customer alerts.
    """

    def blocked(reason, review_id=None):
        return {
            "status": "BLOCKED",
            "reason": reason,
            "notice_id": notice_id,
            "review_id": review_id,
            "verified_associations": [],
            "automatic_alert_allowed": False,
        }

    review = (
        NoticeAssociationReview.objects
        .filter(
            notice_id=notice_id,
            status=NoticeAssociationReview.Status.APPROVED,
        )
        .first()
    )

    if review is None:
        return blocked("NO_APPROVED_ASSOCIATION")

    integrity = check_association_integrity(review)

    if not integrity["valid"]:
        return blocked(
            integrity["reason"],
            review.pk,
        )

    associations = [
        (
            assignment["entity_id"],
            assignment["schedule_key"],
        )
        for assignment in
        review.evidence_snapshot["assignments"]
    ]

    if not associations:
        return blocked(
            "NO_VERIFIED_ASSOCIATIONS",
            review.pk,
        )

    return {
        "status": "READY",
        "reason": "CURRENT_VERIFIED_ASSOCIATIONS",
        "notice_id": notice_id,
        "review_id": review.pk,
        "review_version": review.version,
        "evidence_fingerprint": review.evidence_fingerprint,
        "verified_associations": associations,
        "automatic_alert_allowed": False,
    }
