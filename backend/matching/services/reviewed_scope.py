"""Read-only scope hints tied to explicit manual candidate selection.

No inference from a schedule name, registered property, or unreviewed OCR.
Hints are not ownership verification, approval, or alert authorization.
"""

from notices.services.candidate_options import candidate_options
from matching.services.location_matcher import normalize_location_value


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _normalized(value):
    return normalize_location_value(value)


def _agreed_location(location, field):
    comparison = _mapping(_mapping(location.get("validations")).get(field))
    a = comparison.get("original_source_a_candidates")
    b = comparison.get("original_source_b_candidates")
    if (
        location.get("secondary_available") is not True
        or comparison.get("status") != "CONSISTENT_UNVERIFIED"
        or not isinstance(a, list) or len(a) != 1
        or not isinstance(b, list) or len(b) != 1
        or not _normalized(a[0]) or _normalized(a[0]) != _normalized(b[0])
        or field in (location.get("conflicting_fields") or [])
    ):
        return None
    return a[0]


def derive_reviewed_scope(result, rows, reviews, evidence_id, evidence_hash):
    """Pure scope evaluation. Rows and reviews must come from the database."""
    options = candidate_options(result, [])
    if not options:
        return {}
    chosen = {}
    for history in reviews:
        if history.get("operation") != "OCR_CANDIDATE_SELECTION":
            continue
        if (
            history.get("requires_property_verification") is not True
            or history.get("verified") is not False
            or history.get("eligible_for_alert") is not False
        ):
            continue
        for candidate in history.get("candidates", []):
            if (
                candidate.get("evidence_id") == evidence_id
                and candidate.get("evidence_hash") == evidence_hash
            ):
                chosen[candidate["entity_id"]] = candidate

    identifiers = [row for row in rows if row["entity_type"] in {
        "SURVEY_NUMBER", "PROPERTY_NUMBER", "PLOT_NUMBER",
        "SUBDIVISION_NUMBER", "TP_NUMBER",
    }]
    locations = _mapping(result.get("location_validation"))
    primary = _mapping(locations.get("primary_result"))
    secondary = _mapping(locations.get("secondary_result"))

    def selected(row, option):
        history = _mapping(chosen.get(row["id"]))
        return (
            row["entity_type"] == option["entity_type"]
            and row["value"] == option["value"]
            and history.get("entity_type") == row["entity_type"]
            and history.get("value") == row["value"]
            and history.get("context") == option["context"]
            and history.get("operation") in {"ADDED_UNVERIFIED", "CORRECTED_EXISTING"}
            and row["confidence"] == "LOW"
        )

    def unique_location(field, expected):
        prefix = field.casefold() + ":"
        matching = [
            row for row in rows
            if row["entity_type"] == "LOCATION"
            and row["value"].casefold().startswith(prefix)
        ]
        if (
            len(matching) == 1
            and _normalized(matching[0]["value"].split(":", 1)[1].strip())
            == _normalized(expected)
        ):
            return matching[0]["id"]
        return None

    # One agreed subject site, one reviewed property-address entity.
    site_options = [x for x in options if x["key"].startswith("site:")]
    if len(site_options) == len(identifiers) == 1 and selected(identifiers[0], site_options[0]):
        if (
            primary.get("association_method") != "EXPLICIT_PROPERTY_SECTION"
            or secondary.get("association_method") != "EXPLICIT_PROPERTY_SECTION"
        ):
            return {}
        address = _agreed_location(locations, "property_address")
        layout = _agreed_location(locations, "layout")
        taluk = _agreed_location(locations, "taluk")
        address_rows = [row for row in rows if row["entity_type"] == "PROPERTY_ADDRESS"]
        local_rows = [
            row for row in rows if row["entity_type"] == "LOCATION"
            and row["value"].casefold().startswith("locality:")
        ]
        if (
            address and layout and taluk and len(address_rows) == 1
            and not local_rows
            and _normalized(address_rows[0]["value"]) == _normalized(address)
            and unique_location("taluk", taluk)
        ):
            return {
                "layout": {
                    "entity_id": address_rows[0]["id"],
                    "value": layout,
                    "site_entity_id": identifiers[0]["id"],
                    "evidence_id": evidence_id,
                }
            }
        return {}

    # Multi-parcel membership, not alternate readings of a single survey.
    survey_options = [x for x in options if x["key"].startswith("survey:")]
    if len(survey_options) < 2 or len(identifiers) != len(survey_options):
        return {}
    by_value = {option["value"]: option for option in survey_options}
    if len({row["value"] for row in identifiers}) != len(survey_options):
        return {}
    if not all(
        row["value"] in by_value and selected(row, by_value[row["value"]])
        and row["source_text"] == by_value[row["value"]]["source_text"]
        for row in identifiers
    ):
        return {}
    groups = primary.get("survey_location_groups")
    if not isinstance(groups, list) or len(groups) != 1:
        return {}
    group = _mapping(groups[0])
    location_ids = []
    for field, group_key in (
        ("village", None), ("taluk", "taluk_candidates"), ("district", "district_candidates")
    ):
        value = _agreed_location(locations, field)
        source_values = [group.get("village")] if group_key is None else group.get(group_key)
        if (
            not value or not isinstance(source_values, list) or len(source_values) != 1
            or _normalized(source_values[0]) != _normalized(value)
        ):
            return {}
        location_id = unique_location(field, value)
        if not location_id:
            return {}
        location_ids.append(location_id)
    return {
        "survey_group": {
            "entity_ids": sorted(row["id"] for row in identifiers),
            "location_ids": sorted(location_ids),
            "village": group["village"],
            "evidence_id": evidence_id,
        }
    }


def load_reviewed_scope(notice):
    """Read current, intact evidence and immutable selection history."""
    if getattr(notice, "status", None) != "APPROVED" or not hasattr(notice, "notice_pages"):
        return {}
    from notices.models import NoticeExtractionEvidence, ReviewHistory
    from notices.services.evidence_persistence import calculate_payload_hash, validate_evidence_payload

    pages = list(notice.notice_pages.order_by("pk")[:2])
    if len(pages) != 1:
        return {}
    evidence = NoticeExtractionEvidence.objects.filter(notice_page=pages[0]).order_by("-pk").first()
    if evidence is None:
        return {}
    payload = evidence.payload
    try:
        if (
            not isinstance(payload, dict)
            or calculate_payload_hash(payload) != evidence.payload_hash
            or payload.get("verified") is not False
            or payload.get("requires_review") is not True
            or payload.get("approved_for_search") is not False
            or payload.get("eligible_for_alert") is not False
        ):
            return {}
        result = payload["notice_result"]
        validate_evidence_payload(result)
        if " ".join(result["raw_text"].split()) != " ".join(notice.notice_text.split()):
            return {}
        rows = list(notice.entities.values(
            "id", "entity_type", "value", "source_text", "confidence",
        ))
        reviews = list(ReviewHistory.objects.filter(
            notice=notice, action=ReviewHistory.Action.CORRECTED,
            previous_status="NEEDS_REVIEW", new_status="NEEDS_REVIEW",
        ).order_by("pk").values_list("changes", flat=True))
        return derive_reviewed_scope(result, rows, reviews, evidence.pk, evidence.payload_hash)
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}
