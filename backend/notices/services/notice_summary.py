"""Deterministic, unverified summaries of retained OCR notice evidence.

This module produces display text only. It does not approve a notice,
create matching entities, translate arbitrary OCR text, or send alerts.
"""

import re
import unicodedata


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _normalize(value):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFC", value)
    value = value.replace("\u200c", "").replace("\u200d", "")
    value = value.translate(str.maketrans("೦೧೨೩೪೫೬೭೮೯", "0123456789"))
    return " ".join(value.split())


def _strings(values, pattern, limit=80):
    if not isinstance(values, (list, tuple)):
        return []
    clean = []
    seen = set()
    for value in values:
        value = _normalize(value)
        if not value or len(value) > limit or not re.fullmatch(pattern, value):
            continue
        if value.casefold() not in seen:
            seen.add(value.casefold())
            clean.append(value)
    return clean


_IDENTIFIER = r"[0-9]+(?:[/\-][0-9A-Za-z]+)*"
_LOCATION = r"[A-Za-z\u0C80-\u0CFF][A-Za-z\u0C80-\u0CFF .\-']*"
_AREA_UNITS = {
    "square_metres": "square metres",
    "square_feet": "square feet",
    "square_yards": "square yards",
    "acres": "acres",
    "guntas": "guntas",
}
_UNSAFE_STATUSES = {"CONFLICT", "INVALID_IDENTIFIER"}


def _status(validation, field):
    status = _mapping(_mapping(validation.get("validations")).get(field)).get("status")
    return status if isinstance(status, str) else None


def _unsafe(validation, field):
    if _status(validation, field) in _UNSAFE_STATUSES:
        return True
    return any(
        isinstance(validation.get(key), list) and field in validation[key]
        for key in ("conflicting_fields", "invalid_fields")
    )


def _one_location(validation, field):
    if _unsafe(validation, field):
        return None
    item = _mapping(_mapping(validation.get("validations")).get(field))
    if item.get("status") not in (
        "CONSISTENT_UNVERIFIED", "SECONDARY_NOT_AVAILABLE"
    ):
        return None
    originals = item.get("original_source_a_candidates")
    if not isinstance(originals, list) or len(originals) != 1:
        return None
    values = _strings(originals, _LOCATION)
    return values[0] if len(values) == 1 else None


def _format_list(values):
    shown = ", ".join(values[:20])
    if len(values) > 20:
        shown += f" (and {len(values) - 20} more; inspect the original notice)"
    return shown


def _explicit_group_candidates(location):
    primary = _mapping(location.get("primary_result"))
    groups = primary.get("survey_location_groups")
    if not isinstance(groups, list):
        return []
    result = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        if (
            group.get("verified") is not False
            or group.get("requires_review") is not True
            or group.get("approved_for_search") is not False
            or group.get("eligible_for_alert") is not False
        ):
            continue
        village = _strings([group.get("village")], _LOCATION)
        numbers = _strings(group.get("survey_numbers"), _IDENTIFIER, limit=40)
        if village and numbers:
            result.append((village[0], numbers))
    return result


def _deadline_candidate(result, raw, ocr):
    if _unsafe(ocr, "response_deadline"):
        return None
    deadline = _mapping(result.get("deadline_validation"))
    if deadline.get("status") in ("CONSISTENT_UNVERIFIED", "SECONDARY_NOT_AVAILABLE"):
        primary = _mapping(deadline.get("primary"))
        candidates = primary.get("deadline_candidates")
        if isinstance(candidates, list) and len(candidates) == 1:
            candidate = _mapping(candidates[0])
            value = candidate.get("deadline_value")
            raw_unit = candidate.get("deadline_unit")
            unit = {
                "DAYS": "day", "WEEKS": "week",
                "MONTHS": "month", "YEARS": "year",
            }.get(raw_unit) if isinstance(raw_unit, str) else None
            if (
                type(value) is int and 0 < value <= 9999 and unit
                and candidate.get("deadline_role") == "OBJECTION_DEADLINE"
                and candidate.get("verified") is False
                and candidate.get("requires_review") is True
                and candidate.get("eligible_for_alert") is False
                and _normalize(candidate.get("source_text"))
                and _normalize(candidate.get("source_text")) in raw
            ):
                return f"{value} {unit}{'s' if value != 1 else ''}"

    # Single OCR only: permit a narrow, explicitly objection-related
    # Kannada phrase, not an arbitrary number followed by 'days'.
    if _normalize(result.get("secondary_raw_text")):
        return None
    if deadline.get("status") not in (None, "NOT_FOUND", "SECONDARY_NOT_AVAILABLE"):
        return None
    if _mapping(deadline.get("primary")).get("deadline_candidates"):
        return None
    matches = set(re.findall(
        r"ಆಕ್ಷೇಪಣೆ(?:ಗಳು)?[^.!?]{0,140}?"
        r"ಪ್ರಕಟಣೆಯ\s+ದಿನಾಂಕದಿಂದ\s+(\d{1,3})\s+ದಿನಗಳೊಳಗಾಗಿ",
        raw,
    ))
    if len(matches) == 1:
        value = int(next(iter(matches)))
        if value > 0:
            return f"{value} day{'s' if value != 1 else ''}"
    return None


def build_notice_summary(notice_result, notice_text):
    """Return a cautious English summary or an empty string.

    Summaries are created only for ACCEPT candidates. Single-source
    OCR candidates may be described as unverified; known conflicts and
    invalid identifiers are not presented as property facts.
    """
    result = _mapping(notice_result)
    detection = _mapping(result.get("detection"))
    raw = _normalize(result.get("raw_text"))
    if (
        not raw or raw != _normalize(notice_text)
        or result.get("retain_candidate") is not True
        or result.get("decision") != "ACCEPT"
        or detection.get("decision") != "ACCEPT"
    ):
        return ""

    primary = _mapping(_mapping(result.get("primary_result")).get("fields"))
    fields = _mapping(result.get("fields"))
    ocr = _mapping(result.get("ocr_validation"))
    location = _mapping(result.get("location_validation"))
    secondary_raw = _normalize(result.get("secondary_raw_text"))
    lines = []

    # Very narrow topic templates, grounded in explicit OCR terms.
    def works(text):
        return (
            "ಪ್ರಸರಣ ಮಾರ್ಗ" in text
            and "ಯೋಜನೆ" in text
            and any(term in text for term in ("ನಿರ್ಮಿಸುವ", "ಸ್ಥಾಪಿಸುವ"))
        )

    def gpa(text):
        return (
            "ಜಿಪಿಎ" in text
            and "ಹಿಂಪಡೆದು ರದ್ದುಗೊಳ" in text
            and "ಎಚ್ಚರಿಕೆ" in text
            and "ವ್ಯವಹಾರ" in text
        )

    if works(raw) and (not secondary_raw or works(secondary_raw)):
        lines.append("The notice describes a proposed electricity transmission project.")
        if _normalize("ಕರ್ನಾಟಕ ವಿದ್ಯುತ್ ಪ್ರಸರಣ ನಿಗಮ") in raw[:250]:
            lines.append("The OCR heading refers to Karnataka Power Transmission Corporation (KPTCL).")
    elif gpa(raw) and (not secondary_raw or gpa(secondary_raw)):
        lines.append(
            "The notice states that a general power of attorney has been revoked "
            "and cautions against transactions involving the scheduled property."
        )

    labels = (
        ("district", "District"), ("taluk", "Taluk"), ("hobli", "Hobli"),
        ("village", "Village"), ("layout", "Layout"),
    )
    parts = []
    for field, label in labels:
        value = _one_location(location, field)
        if value:
            parts.append(f"{label}: {value}")
    sector = _mapping(_mapping(location.get("validations")).get("sector"))
    if sector.get("status") in ("CONSISTENT_UNVERIFIED", "SECONDARY_NOT_AVAILABLE"):
        originals = sector.get("original_source_a_candidates")
        numbers = _strings(originals, r"\d{1,3}")
        if isinstance(originals, list) and len(originals) == len(numbers) == 1 and not _unsafe(location, "sector"):
            parts.append(f"Sector: {numbers[0]}")
    if parts:
        lines.append("OCR location candidates: " + "; ".join(parts) + ".")

    invalid_subject = primary.get("invalid_subject_identifiers")
    invalid_fields = [
        item.get("field") for item in invalid_subject if isinstance(item, dict)
    ] if isinstance(invalid_subject, list) else []
    groups = _explicit_group_candidates(location)
    # A grouped list is descriptive evidence only. Never merge unrelated
    # villages or use the summary as a substitute for matching entities.
    if (
        groups and "survey_numbers" not in invalid_fields
        and not _unsafe(ocr, "survey_numbers") and not _unsafe(location, "village")
    ):
        secondary_location = _mapping(location.get("secondary_result"))
        secondary_groups = _explicit_group_candidates({"primary_result": secondary_location})
        def signature(items):
            return {(v.casefold(), frozenset(n)) for v, n in items}
        if not secondary_groups or signature(groups) == signature(secondary_groups):
            for village, numbers in groups[:4]:
                lines.append(
                    f"Unverified primary OCR survey group ({village}): {_format_list(numbers)}."
                )
            if len(groups) > 4:
                lines.append("Additional survey groups require review in the source notice.")

    # Subject identifiers only. Avoid party addresses and boundary data.
    for field, label in (
        ("site_numbers", "Site number"), ("plot_numbers", "Plot number"),
        ("survey_numbers", "Survey number"),
    ):
        if field == "survey_numbers" and groups:
            continue
        if field in invalid_fields or _unsafe(ocr, field):
            continue
        # The Kannada subject parser preserves its selected subject text.
        # Do not promote identifiers in older, unscoped extraction formats.
        if not _normalize(primary.get("subject_text")):
            continue
        original = primary.get(field)
        values = _strings(original, _IDENTIFIER, limit=40)
        if isinstance(original, list) and len(original) == len(values) == 1:
            lines.append(f"Unverified OCR {label.lower()} candidate: {values[0]}.")

    blocked = fields.get("blocked_identifier_fields")
    blocked = set(x for x in blocked if isinstance(x, str)) if isinstance(blocked, list) else set()
    area = _normalize(fields.get("property_area"))
    unit = _AREA_UNITS.get(fields.get("property_area_unit")) if isinstance(fields.get("property_area_unit"), str) else None
    if (
        "property_area" not in blocked and not _unsafe(ocr, "property_area")
        and unit and len(area) <= 20 and re.fullmatch(r"\d+(?:\.\d+)?", area)
    ):
        lines.append(f"OCR area candidate: {area} {unit}.")

    duration = _deadline_candidate(result, raw, ocr)
    if duration:
        lines.append(f"OCR objection-period candidate: {duration}; confirm the start date and deadline.")

    if not lines:
        return ""

    # Never imply legal validity, verified ownership or alert eligibility.
    return " ".join(lines + ["OCR-derived draft. Verify all details against the original notice before use."])
