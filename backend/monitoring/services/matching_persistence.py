"""Trusted monitoring entry point for property matching."""

from matching.services.verified_associations import (
    persist_verified_match,
)

from django.db import transaction

from monitoring.services.match_provenance import (
    record_match_provenance,
)

from notices.models import Notice

from monitoring.services.eligibility import (
    is_property_still_eligible,
)


@transaction.atomic
def persist_monitoring_candidate(
    *,
    property,
    notice,
):
    """
    Persist a monitoring candidate using authoritative
    administrator-verified schedule associations.

    Caller-supplied associations are not accepted.
    This service never generates automatic alerts.
    """

    def outcome(status, reason):
        return {
            "status": status,
            "reason": reason,
            "match_id": None,
            "automatic_alert_allowed": False,
        }

    if not property.pk or not notice.pk:
        return outcome(
            "BLOCKED",
            "Unsaved property or notice",
        )

    if not is_property_still_eligible(property.pk):
        return outcome(
            "BLOCKED",
            "Property is no longer eligible",
        )

    if notice.status == Notice.Status.REJECTED:
        return outcome(
            "BLOCKED",
            "Notice has been rejected",
        )

    if notice.status != Notice.Status.APPROVED:
        return outcome(
            "BLOCKED",
            "Notice approval is pending",
        )

    result = persist_verified_match(
        property_id=property.pk,
        notice_id=notice.pk,
    )

    if result["status"] == "CREATED":
        record_match_provenance(
            match_id=result["match_id"],
            revision_id=result["association_revision"],
        )

    if result["status"] == "EXISTS":
        return outcome(
            "MANUAL_REVIEW",
            "Existing match requires association revision validation",
        )

    return {
        **result,
        "automatic_alert_allowed": False,
    }
