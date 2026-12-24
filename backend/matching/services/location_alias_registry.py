"""Context-aware multilingual location aliases."""

from matching.services.location_matcher import (
    build_location_aliases,
    normalize_location_value,
)


LOCATION_ALIAS_REGISTRY = (
    {
        "state": "Karnataka",
        "district": "Bengaluru Urban",
        "taluk": "Bengaluru North",
        "aliases": (
            ("village", "Mallathahalli", "ಮಲ್ಲತ್ತಹಳ್ಳಿ"),
            ("hobli", "Yeshwanthpur", "ಯಶವಂತಪುರ"),
        ),
    },
)


def get_property_location_aliases(
    registered_property,
    candidates,
):
    """
    Return configured aliases for a matching geographic context.

    Require a matching extracted taluk.
    Reject ambiguous or conflicting geographic context.
    """

    entries = []

    locations = candidates.get("locations", {})

    for region in LOCATION_ALIAS_REGISTRY:

        supported = True

        for field in ("state", "district", "taluk"):

            expected = normalize_location_value(
                region[field]
            )

            registered = normalize_location_value(
                getattr(registered_property, field, "")
            )

            if not registered or registered != expected:
                supported = False
                break

            extracted_values = {
                normalize_location_value(
                    item.get("original_value", "")
                )
                for item in locations.get(field, [])
            }

            if field == "taluk" and not extracted_values:
                supported = False
                break

            if extracted_values and extracted_values != {expected}:
                supported = False
                break

        if supported:
            entries.extend(region["aliases"])

    return build_location_aliases(entries)
