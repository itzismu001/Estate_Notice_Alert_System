"""Conservative property-to-notice comparison engine."""

from matching.services.property_normalizer import (
    normalize_registered_identifier,
    typed_identifiers_match,
)

from matching.services.location_matcher import (
    compare_property_locations,
)


def compare_property_to_candidates(
    registered_property,
    candidates,
    aliases=None,
):

    registered_identifiers = []

    for item in registered_property.identifiers.all():

        normalized = normalize_registered_identifier(item)

        if not normalized["normalized_value"]:
            continue

        normalized["property_identifier_id"] = item.pk

        registered_identifiers.append(normalized)

    extracted_identifiers = candidates.get("identifiers", [])

    matched_identifiers = []
    conflicting_identifiers = []
    ambiguous_identifiers = []
    other_group_survey_identifiers = []
    group_applied = False

    registered_by_type = {}
    extracted_by_type = {}

    for item in registered_identifiers:
        registered_by_type.setdefault(
            item["identifier_type"], []
        ).append(item)

    for item in extracted_identifiers:
        extracted_by_type.setdefault(
            item["identifier_type"], []
        ).append(item)

    for identifier_type, extracted_items in extracted_by_type.items():

        registered_items = registered_by_type.get(
            identifier_type, []
        )

        if not registered_items:
            continue

        extracted_values = {
            item["normalized_value"]
            for item in extracted_items
        }

        group = candidates.get("reviewed_survey_group") or {}
        explicit_membership = (
            identifier_type == "SURVEY"
            and len(registered_items) == 1
            and len(extracted_values) > 1
            and {item["entity_id"] for item in extracted_items}
            == set(group.get("entity_ids", []))
            and any(
                typed_identifiers_match(
                    registered_items[0]["identifier_type"],
                    registered_items[0]["normalized_value"],
                    item["identifier_type"], item["normalized_value"],
                )
                for item in extracted_items
            )
        )
        if explicit_membership:
            group_applied = True

        if len(extracted_values) > 1 and not explicit_membership:
            ambiguous_identifiers.append(identifier_type)

        for extracted in extracted_items:

            matching_items = [
                registered
                for registered in registered_items
                if typed_identifiers_match(
                    registered["identifier_type"],
                    registered["normalized_value"],
                    extracted["identifier_type"],
                    extracted["normalized_value"],
                )
            ]

            for registered in matching_items:

                matched_identifiers.append({
                    "field": identifier_type,
                    "property_identifier_id":
                        registered["property_identifier_id"],
                    "entity_id": extracted["entity_id"],
                    "registered":
                        registered["normalized_value"],
                    "extracted":
                        extracted["original_value"],
                    "normalized_extracted":
                        extracted["normalized_value"],
                    "confidence": extracted["confidence"],
                    "source_text": extracted["source_text"],
                })

            if not matching_items:

                destination = (
                    other_group_survey_identifiers if explicit_membership
                    else conflicting_identifiers
                )
                destination.append({
                    "field": identifier_type,
                    "registered": [
                        item["normalized_value"]
                        for item in registered_items
                    ],
                    "extracted": extracted["original_value"],
                    "entity_id": extracted["entity_id"],
                })

    extracted_locations = {}
    ambiguous_locations = []

    for field, values in candidates.get("locations", {}).items():

        unique_values = {
            item["normalized_value"]
            for item in values
        }

        if len(unique_values) > 1:
            ambiguous_locations.append(field)
            continue

        if values:
            extracted_locations[field] = values[0]["original_value"]

    location_result = compare_property_locations(
        registered_property,
        extracted_locations,
        aliases=aliases,
    )

    location_matches = location_result["matched_fields"]

    location_conflicts = location_result["conflicting_fields"]

    matched_types = sorted({
        item["field"]
        for item in matched_identifiers
    })

    has_local_location = (
        "village" in location_matches
        or "locality" in location_matches
    )

    has_strong_identifier = bool(
        {"SURVEY", "PID"} & set(matched_types)
    )

    if not matched_identifiers:

        decision = "NO_MATCH"

    elif group_applied and location_conflicts:

        decision = "CONFLICT"

    elif ambiguous_locations or ambiguous_identifiers:

        decision = "AMBIGUOUS"

    elif location_conflicts or conflicting_identifiers:

        decision = "CONFLICT"

    elif (
        has_strong_identifier
        and location_result["decision"] == "LOCATION_SUPPORTED"
    ):

        decision = "STRONG"

    elif has_local_location:

        decision = "POTENTIAL"

    else:

        decision = "INSUFFICIENT"

    return {
        "property_id": registered_property.pk,
        "property_code": registered_property.property_code,
        "company_id": registered_property.company_id,
        "notice_id": candidates.get("notice_id"),
        "decision": decision,
        "matched_identifier_types": matched_types,
        "matched_identifiers": matched_identifiers,
        "conflicting_identifiers": conflicting_identifiers,
        "ambiguous_identifiers": ambiguous_identifiers,
        "other_group_survey_identifiers": other_group_survey_identifiers,
        "reviewed_survey_group": candidates.get("reviewed_survey_group") if group_applied else None,
        "matched_locations": location_matches,
        "conflicting_locations": location_conflicts,
        "missing_locations": location_result["missing_fields"],
        "ambiguous_locations": ambiguous_locations,
        "location_evidence": location_result["evidence"],
        "requires_review": decision in {
            "STRONG",
            "POTENTIAL",
            "CONFLICT",
            "AMBIGUOUS",
        },
        "automatic_alert_allowed": False,
        "algorithm_version": "1.0",
    }
