"""Conservative contextual support for an administrator-reviewed named layout.

This neither extracts identifiers from address text nor promotes OCR confidence.
The source clause and named components must be present in the notice itself.
"""
import re
import unicodedata

from matching.services.location_matcher import normalize_location_value


# The wording explicitly identifies a layout, not a party's home address.
_LAYOUT_CLAUSE = re.compile(
    r'\blayout\s+(?:known\s+and\s+called|known|called|named)\s+(?:as\s+)?'
    r'["“](?P<layout>[^"”\n,]{2,120})["”]'
    r'(?:\s*,\s*(?P<component>[^,\n]{2,100})\s*,)?',
    re.IGNORECASE,
)


def _text(value):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFC", value)
    value = value.translate(str.maketrans({"“": '"', "”": '"', "‘": '"', "’": '"'}))
    return re.sub(r"\s*,\s*", ", ", " ".join(value.casefold().split()))


def _name(value):
    value = value.strip()
    if not value or not any(c.isalpha() for c in value):
        return ""
    # No street/house numbers, punctuation or administrative labels.
    if any(not (c.isalpha() or c.isspace() or c in "-") for c in value):
        return ""
    if re.search(r"\b(?:road|street|cross|main|taluk|hobli|district|state|pincode|pin)\b",
                 value, re.IGNORECASE):
        return ""
    return normalize_location_value(value)


def _names(text):
    matches = list(_LAYOUT_CLAUSE.finditer(_text(text)))
    if len(matches) != 1:
        return None
    match = matches[0]
    layout = _name(match.group("layout"))
    if not layout:
        return None
    component = _name(match.group("component") or "")
    return layout, component


def address_context(entity, notice, registered_property):
    """Return a literal address-name correspondence, not a geographic assertion."""
    names = _names(entity.value)
    if not names:
        return None
    # Require an identical, unambiguous named clause in the original extracted
    # notice. A fabricated or stale value cannot establish this correspondence.
    if _names(notice.notice_text) != names:
        return None

    layout, component = names
    # Prefer explicit locality. A village registration can corroborate the
    # adjoining place component, but is not proof it is legally a village.
    locality = normalize_location_value(getattr(registered_property, "locality", ""))
    village = normalize_location_value(getattr(registered_property, "village", ""))
    if locality and locality in (layout, component):
        registered_field = "locality"
        registered = registered_property.locality
        extracted = locality
    elif not locality and village and village == component:
        registered_field = "village"
        registered = registered_property.village
        extracted = village
    else:
        return None

    return {
        "entity_id": entity.pk,
        "registered_field": registered_field,
        "registered": registered,
        "normalized_registered": normalize_location_value(registered),
        "normalized_extracted": extracted,
        "extracted": entity.value,
    }


def reviewed_address_support(*, notice, registered_property, entities,
                            verified_associations, candidates, comparison):
    """Only one current, reviewed address and exact multi-identifier support.

    Unknown entities, ambiguous matches and conflicts stay blocked or reviewed
    according to the existing policy. No extra points or alert eligibility.
    """
    if getattr(notice, "status", None) != "APPROVED":
        return None
    unknown = candidates.get("unmapped_entities", [])
    addresses = [entity for entity in entities if entity.entity_type == "PROPERTY_ADDRESS"]
    if len(unknown) != 1 or len(addresses) != 1:
        return None
    if comparison.get("decision") not in {"INSUFFICIENT", "POTENTIAL", "STRONG"}:
        return None
    if any(comparison.get(key) for key in (
        "conflicting_identifiers", "conflicting_locations",
        "ambiguous_identifiers", "ambiguous_locations",
    )):
        return None
    types = set(comparison.get("matched_identifier_types", []))
    if "PID" not in types or not types.intersection({"SURVEY", "KHATA"}):
        return None
    if not {"district", "taluk"} <= set(comparison.get("matched_locations", [])):
        return None

    entity = addresses[0]
    if unknown[0]["entity_id"] != entity.pk or unknown[0]["entity_type"] != "PROPERTY_ADDRESS":
        return None
    context = address_context(entity, notice, registered_property)
    if not context:
        return None

    # Grouping alone is not proof of a current review. Re-read the authoritative
    # digest-bound associations; never treat caller-supplied links as approval.
    from matching.services.verified_associations import get_verified_associations

    current = get_verified_associations(notice_id=notice.pk)
    if not current or sorted(current) != sorted(verified_associations or []):
        return None
    return context
