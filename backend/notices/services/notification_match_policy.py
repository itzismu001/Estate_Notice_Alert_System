"""Conservative screening of saved search matches for alerts."""

from notices.services.search_normalizer import (
    IDENTIFIER_TYPES,
)

from notices.services.search_keys import (
    build_exact_search_key,
)


LOCATION_FIELDS = frozenset({
    "LOCATION",
    "PROPERTY_ADDRESS",
})


def evaluate_notification_match(match):

    result = {
        "eligible_for_notification_review": False,
        "eligible_for_alert": False,
        "property_identity_verified": False,
        "requires_property_verification": True,
        "reason": "",
    }

    def reject(reason):

        result["reason"] = reason
        return result

    if not isinstance(match, dict):
        return reject("INVALID_MATCH")

    if match.get("property_identity_verified") is not False:
        return reject("INVALID_VERIFICATION_STATE")

    if match.get("requires_property_verification") is not True:
        return reject("INVALID_VERIFICATION_STATE")

    if match.get("match_mode") != "ALL":
        return reject("ALL_MATCH_MODE_REQUIRED")

    criteria = match.get("matched_criteria")

    if not isinstance(criteria, list) or not criteria:
        return reject("MISSING_MATCH_EVIDENCE")

    total = match.get("criteria_count")
    matched = match.get("matched_count")

    if (
        type(total) is not int
        or type(matched) is not int
        or total < 2
        or total != matched
        or matched != len(criteria)
    ):
        return reject("INCOMPLETE_CRITERIA_MATCH")

    exact_identifier = False
    exact_location = False
    seen_indexes = set()

    for criterion in criteria:

        if not isinstance(criterion, dict):
            return reject("INVALID_CRITERION")

        index = criterion.get("criterion_index")

        if (
            type(index) is not int
            or index < 0
            or index >= total
            or index in seen_indexes
        ):
            return reject("INVALID_CRITERION_INDEX")

        seen_indexes.add(index)

        field = criterion.get("field_type")
        mode = criterion.get("match_type")
        query = criterion.get("search_value")
        entities = criterion.get("entities")

        if not isinstance(field, str):
            return reject("INVALID_FIELD")

        if not isinstance(query, str) or not query.strip():
            return reject("INVALID_SEARCH_VALUE")

        if not isinstance(entities, list) or not entities:
            return reject("MISSING_ENTITY_EVIDENCE")

        if mode != "EXACT":
            continue

        if field not in IDENTIFIER_TYPES | LOCATION_FIELDS:
            continue

        query_key = build_exact_search_key(
            field,
            query,
        )

        if query_key is None:
            continue

        for entity in entities:

            if not isinstance(entity, dict):
                return reject("INVALID_ENTITY_EVIDENCE")

            if entity.get("entity_type") != field:
                return reject("ENTITY_TYPE_CONFLICT")

            value = entity.get("value")

            if not isinstance(value, str):
                return reject("INVALID_ENTITY_VALUE")

            entity_key = build_exact_search_key(
                field,
                value,
            )

            if entity_key != query_key:
                return reject("ENTITY_VALUE_CONFLICT")

        if field in IDENTIFIER_TYPES:
            exact_identifier = True

        if field in LOCATION_FIELDS:
            exact_location = True

    if not exact_identifier:
        return reject("EXACT_IDENTIFIER_REQUIRED")

    if not exact_location:
        return reject("EXACT_LOCATION_REQUIRED")

    result["eligible_for_notification_review"] = True

    result["reason"] = (
        "EXACT_IDENTIFIER_AND_LOCATION_MATCH"
    )

    return result
