from notices.models import Notice

from monitoring.models import NoticeAssociationReview

from monitoring.services.association_fingerprint import (
    build_notice_evidence_snapshot,
    calculate_evidence_fingerprint,
)


def check_association_integrity(review):

    def result(valid, reason):
        return {
            "valid": valid,
            "reason": reason,
            "review_id": review.pk,
            "notice_id": review.notice_id,
            "automatic_alert_allowed": False,
        }

    if review.status != NoticeAssociationReview.Status.APPROVED:
        return result(False, "REVIEW_NOT_APPROVED")

    try:
        snapshot = build_notice_evidence_snapshot(
            review.notice_id
        )
    except Notice.DoesNotExist:
        return result(False, "NOTICE_NOT_FOUND")

    if snapshot["status"] != Notice.Status.APPROVED:
        return result(False, "NOTICE_NOT_APPROVED")

    if not review.reviewed_at or not review.reviewed_by_id:
        return result(False, "MISSING_APPROVAL_METADATA")

    fingerprint = calculate_evidence_fingerprint(snapshot)

    if fingerprint != review.evidence_fingerprint:
        return result(False, "EVIDENCE_CHANGED")

    stored_snapshot = review.evidence_snapshot

    if not isinstance(stored_snapshot, dict):
        return result(False, "INVALID_SNAPSHOT")

    original_evidence = {
        key: value
        for key, value in stored_snapshot.items()
        if key != "assignments"
    }

    if original_evidence != snapshot:
        return result(False, "SNAPSHOT_CHANGED")

    entities = {
        entity["id"]: entity
        for entity in snapshot["entities"]
    }

    if not entities:
        return result(False, "NO_ENTITIES")

    assignments = list(
        review.assignments.all()
        .order_by("entity_id_snapshot")
    )

    if len(assignments) != len(entities):
        return result(False, "INCOMPLETE_ASSIGNMENTS")

    actual_assignments = []
    seen = set()

    for assignment in assignments:
        entity_id = assignment.entity_id_snapshot
        entity = entities.get(entity_id)

        if entity is None:
            return result(False, "UNKNOWN_ENTITY")

        if entity_id in seen:
            return result(False, "DUPLICATE_ASSIGNMENT")

        seen.add(entity_id)

        if assignment.entity_id != entity_id:
            return result(False, "ENTITY_LINK_CHANGED")

        key = assignment.schedule_key

        if not key or key != key.strip():
            return result(False, "INVALID_SCHEDULE_KEY")

        if (
            assignment.entity_type_snapshot
                != entity["entity_type"]
            or assignment.entity_value_snapshot
                != entity["value"]
            or assignment.confidence_snapshot
                != entity["confidence"]
            or assignment.source_text_snapshot
                != entity["source_text"]
        ):
            return result(False, "ASSIGNMENT_EVIDENCE_CHANGED")

        actual_assignments.append({
            "entity_id": entity_id,
            "schedule_key": key,
        })

    if seen != set(entities):
        return result(False, "INCOMPLETE_ASSIGNMENTS")

    if actual_assignments != stored_snapshot.get("assignments"):
        return result(False, "SCHEDULE_ASSIGNMENTS_CHANGED")

    return result(True, "CURRENT")


def inspect_notice_associations(notice_id):
    review = (
        NoticeAssociationReview.objects
        .filter(
            notice_id=notice_id,
            status=NoticeAssociationReview.Status.APPROVED,
        )
        .first()
    )

    if review is None:
        return {
            "valid": False,
            "reason": "NO_APPROVED_ASSOCIATION",
            "notice_id": notice_id,
            "review_id": None,
            "automatic_alert_allowed": False,
        }

    return check_association_integrity(review)
