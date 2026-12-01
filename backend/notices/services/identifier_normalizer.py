"""Type-aware property identifier normalization."""

import re

from notices.services.search_normalizer import (
    normalize_identifier,
)


IDENTIFIER_PREFIXES = {
    "SITE": r"site",
    "KHATA": r"(?:khata|khatha|katha)",
    "PID": r"p\.?\s*i\.?\s*d\.?",
    "SURVEY": r"(?:survey|sy\.?)",
    "SUBDIVISION": r"sub[\s-]?division",
    "PLOT": r"plot",
    "TP": r"t\.?\s*p\.?",
    "MUNICIPAL": r"municipal",
    "FLAT": r"flat",
    "PROPERTY": r"property",
}


def parse_identifier(value):

    normalized = normalize_identifier(value)

    for identifier_type, prefix in IDENTIFIER_PREFIXES.items():

        pattern = (
            rf"^(?:{prefix})"
            r"(?=\s|[.:#]|$)"
            r"\s*"
            r"(?:(?:no\.?|number)\s*)?"
            r"[:.#]?\s*"
        )

        match = re.match(pattern, normalized)

        if match:

            number = normalized[match.end():].strip()

            return identifier_type, number

    return None, normalized


def match_typed_identifier(
    stored_value,
    search_value,
    *,
    identifier_type=None,
):

    stored_type, stored_number = parse_identifier(
        stored_value
    )

    search_type, search_number = parse_identifier(
        search_value
    )

    if not stored_number or not search_number:
        return False

    if identifier_type is not None:

        if identifier_type not in IDENTIFIER_PREFIXES:
            raise ValueError("Unsupported identifier type")

        if search_type and search_type != identifier_type:
            return False

        search_type = identifier_type

    # Do not match different identifier categories.

    if stored_type != search_type:
        return False

    # Preserve leading zeros and complete boundaries.

    return stored_number == search_number


FIELD_IDENTIFIER_TYPES = {
    "SURVEY_NUMBER": "SURVEY",
    "SUBDIVISION_NUMBER": "SUBDIVISION",
    "PLOT_NUMBER": "PLOT",
    "TP_NUMBER": "TP",
}


def match_field_identifier(
    *,
    field_type,
    stored_value,
    search_value,
):

    stored_type, stored_number = parse_identifier(
        stored_value
    )

    search_type, search_number = parse_identifier(
        search_value
    )

    if not stored_number or not search_number:
        return False

    expected_type = FIELD_IDENTIFIER_TYPES.get(
        field_type
    )

    if expected_type is not None:

        if stored_type not in (None, expected_type):
            return False

        if search_type not in (None, expected_type):
            return False

        return stored_number == search_number

    if field_type == "PROPERTY_NUMBER":

        allowed_types = {
            None,
            "PROPERTY",
            "SITE",
            "KHATA",
            "PID",
            "MUNICIPAL",
            "FLAT",
        }

        if stored_type not in allowed_types:
            return False

        if search_type not in allowed_types:
            return False

        if stored_type != search_type:
            return False

        return stored_number == search_number

    raise ValueError(
        f"Unsupported identifier field: {field_type}"
    )
