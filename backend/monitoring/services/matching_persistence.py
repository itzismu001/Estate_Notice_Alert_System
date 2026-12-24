"""Connect monitoring to the trusted property matching writer."""

from matching.services.match_persistence import (
    persist_property_match,
)

from notices.models import Notice

from monitoring.services.eligibility import (
    is_property_still_eligible,
)


def persist_monitoring_candidate(
    *,
    property,
    notice,
    verified_associations=None,
):
    """
    Persist a candidate using trusted, reviewed associations.

    This service does not generate alerts or finalize
    monitoring results.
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

    if not verified_associations:
        return outcome(
            "MANUAL_REVIEW",
            "Verified property schedule associations required",
        )

    result = persist_property_match(
        property_id=property.pk,
        notice_id=notice.pk,
        verified_associations=verified_associations,
    )

    return {
        **result,
        "automatic_alert_allowed": False,
    }
