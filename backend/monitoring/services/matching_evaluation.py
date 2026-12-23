from matching.services.notice_entity_adapter import (
    convert_notice_entities,
)

from matching.services.property_comparison import (
    compare_property_to_candidates,
)

from matching.services.match_scoring import (
    calculate_match_score,
)

from notices.models import Notice


def evaluate_property_notice(property, notice):
    """
    Evaluate a registered property against a notice.

    This service performs evaluation only.
    It does not persist matches, change review status,
    finalize monitoring results or generate alerts.
    """

    if notice.status == Notice.Status.REJECTED:
        raise ValueError(
            "Rejected notices cannot be evaluated."
        )

    candidates = convert_notice_entities(notice)

    comparison = compare_property_to_candidates(
        property,
        candidates,
    )

    scoring = calculate_match_score(comparison)

    return {
        "property_id": property.pk,
        "notice_id": notice.pk,
        "decision": comparison["decision"],
        "match_score": scoring["match_score"],
        "priority": scoring["priority"],
        "comparison": comparison,
        "scoring": scoring,
        "automatic_alert_allowed": False,
    }
