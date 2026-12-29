"""Convert extracted notice entities into matching candidates."""

import re

from notices.services.identifier_normalizer import (
    parse_identifier,
)

from matching.services.property_normalizer import (
    normalize_identifier,
)

from matching.services.location_matcher import (
    normalize_location_value,
)


DIRECT_IDENTIFIER_TYPES = {
    "SURVEY_NUMBER": "SURVEY",
    "PLOT_NUMBER": "PLOT",
    "TP_NUMBER": "TP",
}


SUPPORTED_IDENTIFIER_TYPES = {
    "SURVEY",
    "SITE",
    "PLOT",
    "KHATA",
    "PID",
    "TP",
    "MUNICIPAL",
    "ASSESSMENT",
}


LOCATION_PATTERN = re.compile(
    r"^\s*(state|district|taluk|hobli|village|locality)"
    r"\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)


def convert_identifier(entity):

    raw_value = entity.value

    if not isinstance(raw_value, str):
        return None

    if not raw_value.strip():
        return None

    parsed_type, parsed_value = parse_identifier(raw_value)

    if entity.entity_type in DIRECT_IDENTIFIER_TYPES:

        identifier_type = DIRECT_IDENTIFIER_TYPES[
            entity.entity_type
        ]

        if parsed_type and parsed_type != identifier_type:
            return None

        value = parsed_value if parsed_type else raw_value

    elif entity.entity_type == "PROPERTY_NUMBER":

        if parsed_type not in SUPPORTED_IDENTIFIER_TYPES:
            return None

        identifier_type = parsed_type
        value = parsed_value

    else:
        return None

    normalized = normalize_identifier(value)

    if not normalized:
        return None

    if not any(character.isdigit() for character in normalized):
        return None

    return {
        "entity_id": entity.pk,
        "identifier_type": identifier_type,
        "original_value": raw_value,
        "normalized_value": normalized,
        "confidence": entity.confidence,
        "source_text": entity.source_text,
    }


def convert_location(entity):

    if entity.entity_type == "PROPERTY_ADDRESS":
        # Only a persisted, approved subject address with an explicitly
        # selected site and intact extraction history can supply a locality.
        from matching.services.reviewed_scope import load_reviewed_scope

        notice = getattr(entity, "notice", None)
        layout = load_reviewed_scope(notice).get("layout")
        if not layout or layout["entity_id"] != entity.pk:
            return None
        original = layout["value"]
        return {
            "entity_id": entity.pk,
            "field": "locality",
            "original_value": original,
            "normalized_value": normalize_location_value(original),
            "confidence": entity.confidence,
            "source_text": entity.source_text,
        }

    if entity.entity_type != "LOCATION":
        return None

    if not isinstance(entity.value, str):
        return None

    match = LOCATION_PATTERN.fullmatch(entity.value)

    if not match:
        return None

    field = match.group(1).casefold()

    original = match.group(2).strip()

    normalized = normalize_location_value(original)

    if not normalized:
        return None

    return {
        "entity_id": entity.pk,
        "field": field,
        "original_value": original,
        "normalized_value": normalized,
        "confidence": entity.confidence,
        "source_text": entity.source_text,
    }


def convert_notice_entities(notice, *, entities=None):

    identifiers = []
    locations = {}
    unmapped_entities = []

    if entities is None:
        entities = notice.entities.all()

    for entity in entities:

        identifier = convert_identifier(entity)

        if identifier is not None:
            identifiers.append(identifier)
            continue

        location = convert_location(entity)

        if location is not None:

            field = location["field"]

            locations.setdefault(field, []).append(location)

            continue

        unmapped_entities.append({
            "entity_id": entity.pk,
            "entity_type": entity.entity_type,
            "value": entity.value,
        })

    ambiguous_locations = []

    for field, values in locations.items():

        unique_values = {
            item["normalized_value"]
            for item in values
        }

        if len(unique_values) > 1:
            ambiguous_locations.append(field)

    return {
        "notice_id": notice.pk,
        "notice_status": notice.status,
        "identifiers": identifiers,
        "locations": locations,
        "ambiguous_locations": ambiguous_locations,
        "unmapped_entities": unmapped_entities,
        "requires_review": True,
    }
