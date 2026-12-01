"""Canonical search keys preserving existing matching semantics."""

from notices.services.search_normalizer import (
    IDENTIFIER_TYPES,
    normalize_search_value,
)

from notices.services.identifier_normalizer import (
    FIELD_IDENTIFIER_TYPES,
    parse_identifier,
)


PROPERTY_IDENTIFIER_TYPES = frozenset({
    None,
    "PROPERTY",
    "SITE",
    "KHATA",
    "PID",
    "MUNICIPAL",
    "FLAT",
})


def build_exact_search_key(field_type, value):

    if field_type not in IDENTIFIER_TYPES:

        normalized = normalize_search_value(
            field_type,
            value,
        )

        return normalized or None

    identifier_type, number = parse_identifier(value)

    if not number:
        return None

    expected_type = FIELD_IDENTIFIER_TYPES.get(
        field_type
    )

    if expected_type is not None:

        if identifier_type not in (
            None,
            expected_type,
        ):
            return None

        return expected_type, number

    if field_type == "PROPERTY_NUMBER":

        if identifier_type not in PROPERTY_IDENTIFIER_TYPES:
            return None

        return identifier_type, number

    return None
