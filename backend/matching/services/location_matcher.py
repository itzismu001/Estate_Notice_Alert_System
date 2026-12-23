"""Conservative multilingual location comparison."""

from dataclasses import dataclass

from matching.services.property_normalizer import (
    normalize_location,
)


LOCATION_FIELDS = (
    "state",
    "district",
    "taluk",
    "hobli",
    "village",
    "locality",
)


@dataclass(frozen=True)
class LocationResult:
    field: str
    registered_value: str
    extracted_value: str
    status: str


def normalize_location_value(value):

    if not isinstance(value, str):
        return ""

    value = normalize_location(value)

    return value.strip(" .,")


def compare_location(
    field,
    registered_value,
    extracted_value,
    aliases=None,
):

    if field not in LOCATION_FIELDS:
        raise ValueError("Unsupported location field")

    left = normalize_location_value(registered_value)
    right = normalize_location_value(extracted_value)

    if not left or not right:
        status = "MISSING"

    elif left == right:
        status = "EXACT"

    elif aliases and (
        (field, left, right) in aliases
        or (field, right, left) in aliases
    ):
        status = "ALIAS"

    else:
        status = "CONFLICT"

    return LocationResult(
        field=field,
        registered_value=registered_value,
        extracted_value=extracted_value,
        status=status,
    )


def build_location_aliases(entries):

    result = set()

    for field, first, second in entries:

        if field not in LOCATION_FIELDS:
            raise ValueError("Unsupported alias field")

        left = normalize_location_value(first)
        right = normalize_location_value(second)

        if not left or not right:
            raise ValueError("Empty location alias")

        result.add((field, left, right))

    return frozenset(result)


def compare_property_locations(
    registered_property,
    extracted_locations,
    aliases=None,
):

    results = []

    for field in LOCATION_FIELDS:

        registered = getattr(
            registered_property,
            field,
            "",
        )

        extracted = extracted_locations.get(field, "")

        result = compare_location(
            field=field,
            registered_value=registered,
            extracted_value=extracted,
            aliases=aliases,
        )

        results.append(result)

    matched = [
        result.field
        for result in results
        if result.status in ("EXACT", "ALIAS")
    ]

    conflicts = [
        result.field
        for result in results
        if result.status == "CONFLICT"
    ]

    missing = [
        result.field
        for result in results
        if result.status == "MISSING"
    ]

    if conflicts:
        decision = "CONFLICT_REVIEW"

    elif (
        ("village" in matched or "locality" in matched)
        and ("taluk" in matched or "district" in matched)
    ):
        decision = "LOCATION_SUPPORTED"

    elif matched:
        decision = "PARTIAL_LOCATION"

    else:
        decision = "INSUFFICIENT_INFORMATION"

    return {
        "decision": decision,
        "matched_fields": matched,
        "conflicting_fields": conflicts,
        "missing_fields": missing,
        "evidence": [
            {
                "field": result.field,
                "registered": result.registered_value,
                "extracted": result.extracted_value,
                "status": result.status,
            }
            for result in results
        ],
    }
