"""Evaluate property schedules independently."""

from matching.services.location_alias_registry import (
    get_property_location_aliases,
)

from matching.services.evidence_association import (
    AssociationRequired,
    group_property_evidence,
)

from matching.services.notice_entity_adapter import (
    convert_notice_entities,
)

from matching.services.property_comparison import (
    compare_property_to_candidates,
)

from matching.services.reviewed_address_context import reviewed_address_support

from matching.services.match_scoring import (
    calculate_match_score,
)


def evaluate_property_schedules(
    *,
    registered_property,
    notice,
    verified_associations,
    aliases=None,
):
    """Evaluate trusted schedule assignments without sending alerts."""

    entities = list(notice.entities.all())

    try:
        groups = group_property_evidence(
            notice.pk,
            entities,
            verified_associations or [],
        )

    except AssociationRequired as error:

        return {
            "property_id": registered_property.pk,
            "notice_id": notice.pk,
            "status": "ASSOCIATION_REQUIRED",
            "reason": str(error),
            "schedule_count": 0,
            "schedules": [],
            "requires_review": True,
            "automatic_alert_allowed": False,
        }

    results = []

    # The normal matcher remains conservative unless the complete
    # explicitly selected multi-parcel group and its location rows
    # are present together in this reviewed schedule.
    scope = {}
    if sum(entity.entity_type == "SURVEY_NUMBER" for entity in entities) > 1:
        from matching.services.reviewed_scope import load_reviewed_scope
        scope = load_reviewed_scope(notice)

    for schedule_key, schedule_entities in groups.items():

        candidates = convert_notice_entities(
            notice,
            entities=schedule_entities,
        )

        survey_group = scope.get("survey_group")
        if survey_group:
            row_ids = {entity.pk for entity in schedule_entities}
            survey_ids = {
                item["entity_id"] for item in candidates["identifiers"]
                if item["identifier_type"] == "SURVEY"
            }
            if (
                survey_ids == set(survey_group["entity_ids"])
                and set(survey_group["location_ids"]) <= row_ids
            ):
                candidates["reviewed_survey_group"] = survey_group

        schedule_aliases = aliases

        if schedule_aliases is None:
            schedule_aliases = get_property_location_aliases(
                registered_property,
                candidates,
            )

        comparison = compare_property_to_candidates(
            registered_property,
            candidates,
            aliases=schedule_aliases,
        )

        address_context = reviewed_address_support(
            notice=notice,
            registered_property=registered_property,
            entities=schedule_entities,
            verified_associations=verified_associations,
            candidates=candidates,
            comparison=comparison,
        )
        if address_context:
            candidates["unmapped_entities"] = []
            comparison["reviewed_address_context"] = address_context
            # Address-name correspondence is contextual, not an independently
            # verified locality. Do not add location points or create STRONG.
            if comparison["decision"] == "INSUFFICIENT":
                comparison["decision"] = "POTENTIAL"
                comparison["requires_review"] = True

        scoring = calculate_match_score(comparison)
        if address_context:
            scoring["priority"] = "STANDARD_REVIEW"
            scoring["review_reasons"].append(
                "Reviewed address-name correspondence; verify actual property identity"
            )

        results.append({
            "schedule_key": schedule_key,
            "entity_ids": [
                entity.pk
                for entity in schedule_entities
            ],
            "comparison": comparison,
            "scoring": scoring,
            "unmapped_entities": candidates["unmapped_entities"],
            "requires_review": (
                comparison["requires_review"]
                or scoring["requires_review"]
                or bool(candidates["unmapped_entities"])
            ),
            "automatic_alert_allowed": False,
        })

    return {
        "property_id": registered_property.pk,
        "notice_id": notice.pk,
        "status": "EVALUATED",
        "schedule_count": len(results),
        "schedules": results,
        "requires_review": any(
            item["requires_review"]
            for item in results
        ),
        "automatic_alert_allowed": False,
    }
