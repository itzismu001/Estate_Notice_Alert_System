"""Conservative party and property address candidate mapping."""

from notices.models import NoticeEntity

from notices.services.party_ocr_validator import (
    normalize_party_name,
)

from notices.services.property_address_extractor import (
    extract_property_address_candidates,
)


PARTY_ROLE_MAPPING = {
    "OWNER": NoticeEntity.EntityType.OWNER,
    "LEGAL_HEIR": NoticeEntity.EntityType.LEGAL_HEIR,
    "ADVOCATE": NoticeEntity.EntityType.ADVOCATE,
}


ALLOWED_STATUSES = {
    "CONSISTENT_UNVERIFIED",
    "SECONDARY_NOT_AVAILABLE",
}


def safe_candidate(candidate):

    return (
        isinstance(candidate, dict)
        and candidate.get("verified") is False
        and candidate.get("requires_review") is True
        and candidate.get("eligible_for_alert") is False
    )


def build_party_entities(result):

    unified = result.get("party_validation")

    if not safe_candidate(unified):
        return []

    validation = unified.get("party_validation")

    if not safe_candidate(validation):
        return []

    comparisons = validation.get("comparisons")

    if not isinstance(comparisons, list):
        return []

    blocked_names = set()

    conflict_fields = (
        "possible_name_variations",
        "role_differences",
        "entry_number_differences",
    )

    for field in conflict_fields:

        conflicts = validation.get(field)

        if not isinstance(conflicts, list):
            return []

        for conflict in conflicts:

            if not isinstance(conflict, dict):
                return []

            names = [
                conflict.get("normalized_name"),
                conflict.get("primary_name"),
                conflict.get("secondary_name"),
            ]

            valid_names = [
                normalize_party_name(name)
                for name in names
                if isinstance(name, str) and name.strip()
            ]

            if not valid_names:
                return []

            blocked_names.update(valid_names)

    # Conservatively exclude names associated with
    # multiple roles in the same notice.

    roles_by_name = {}

    for comparison in comparisons:

        if not isinstance(comparison, dict):
            return []

        name = comparison.get("normalized_name")
        role = comparison.get("role")

        if isinstance(name, str) and isinstance(role, str):

            key = normalize_party_name(name)

            roles_by_name.setdefault(
                key, set()
            ).add(role)

    blocked_names.update(
        name
        for name, roles in roles_by_name.items()
        if len(roles) > 1
    )

    entities = []
    seen = set()

    for comparison in comparisons:

        if not safe_candidate(comparison):
            continue

        if comparison.get("status") not in ALLOWED_STATUSES:
            continue

        role = comparison.get("role")

        if role not in PARTY_ROLE_MAPPING:
            continue

        primary = comparison.get("primary_candidates")

        if not isinstance(primary, list) or not primary:
            continue

        for candidate in primary:

            if not safe_candidate(candidate):
                continue

            if candidate.get("role") != role:
                continue

            name = candidate.get("name")

            if not isinstance(name, str):
                continue

            name = name.strip()

            if not name or len(name) > 500:
                continue

            normalized = normalize_party_name(name)

            if normalized in blocked_names:
                continue

            if normalized != comparison.get("normalized_name"):
                continue

            original = candidate.get("original_candidate")

            if not isinstance(original, dict):
                continue

            source_text = original.get("source_text")

            if not isinstance(source_text, str) or not source_text.strip():

                source_text = result.get("raw_text")

            if not isinstance(source_text, str) or not source_text.strip():
                continue

            entity_type = PARTY_ROLE_MAPPING[role]

            key = (entity_type, normalized)

            if key in seen:
                continue

            seen.add(key)

            entities.append({
                "entity_type": entity_type,
                "value": name,
                "source_text": source_text,
            })

    return entities


def clean_address_boundary(value):

    import re

    value = " ".join(value.split())

    # Remove unrelated legal narrative following
    # an extracted property address.

    value = re.split(
        r",\s*(?:"
        r"affirms\s+that|"
        r"states\s+that|"
        r"declares\s+that|"
        r"submits\s+that"
        r")\b",
        value,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]

    # Remove incomplete trailing conjunctions
    # and sentence fragments.

    value = re.sub(
        r"(?:[\s,]+)"
        r"(?:which\s+is|and|wherein|situated)"
        r"[\s,.;]*$",
        "",
        value,
        flags=re.IGNORECASE,
    )

    return value.strip(" ,.;:-")


def normalize_address(value):

    import unicodedata

    value = unicodedata.normalize("NFC", value)

    return " ".join(value.split()).casefold()


def get_single_address(text):

    if not isinstance(text, str) or not text.strip():
        return None

    extraction = extract_property_address_candidates(text)

    if not safe_candidate(extraction):
        return None

    candidates = extraction.get(
        "property_address_candidates"
    )

    evidence = extraction.get("address_evidence")

    if not isinstance(candidates, list):
        return None

    if len(candidates) != 1:
        return None

    if not isinstance(evidence, list):
        return None

    address = candidates[0]

    if not isinstance(address, str):
        return None

    address = address.strip()

    if not 5 <= len(address) <= 220:
        return None

    for item in evidence:

        if not isinstance(item, dict):
            continue

        if item.get("address") != address:
            continue

        if item.get("verified") is not False:
            continue

        if item.get("method") not in {
            "EXPLICIT_ADDRESS",
            "KANNADA_PROPERTY_CONTEXT",
        }:
            continue

        source_text = item.get("source_text")

        if not isinstance(source_text, str):
            continue

        if not source_text.strip():
            continue

        return {
            "address": address,
            "source_text": source_text,
        }

    return None


def build_property_address_entities(result):

    primary = get_single_address(
        result.get("raw_text")
    )

    secondary = get_single_address(
        result.get("secondary_raw_text")
    )

    # Initial conservative policy:
    # require agreement between both extraction sources.

    if primary is None or secondary is None:
        return []

    if normalize_address(primary["address"]) != (
        normalize_address(secondary["address"])
    ):
        return []

    cleaned_address = clean_address_boundary(
        primary["address"]
    )

    if not 5 <= len(cleaned_address) <= 220:
        return []

    return [{
        "entity_type": NoticeEntity.EntityType.PROPERTY_ADDRESS,
        "value": cleaned_address,
        "source_text": primary["source_text"],
    }]


def build_party_address_entities(result):

    return (
        build_party_entities(result)
        + build_property_address_entities(result)
    )
