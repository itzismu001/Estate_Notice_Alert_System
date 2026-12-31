"""Advisory OCR triage; never runs an OCR engine or changes an entity."""

from notices.services.kannada_identifier_parser import parse_kannada_identifiers

IDENTIFIER_TYPES = frozenset({
    "SURVEY_NUMBER", "PROPERTY_NUMBER", "PLOT_NUMBER",
    "SUBDIVISION_NUMBER", "TP_NUMBER",
})
MAX_PAGE_TEXT = 20_000


def recommend_secondary_ocr(*, page_text, identifiers):
    """Return warnings, not a prediction of accuracy or verification."""
    reasons = []
    identifiers = list(identifiers)
    populated = [item for item in identifiers if str(item.get("value") or "").strip()]
    uncertain = sum(
        1 for item in populated if item.get("confidence") != "HIGH"
    )
    if not populated:
        reasons.append("NO_STORED_IDENTIFIERS")
    elif uncertain:
        reasons.append("UNCERTAIN_IDENTIFIER_CONFIDENCE")
    if len(populated) != len(identifiers):
        reasons.append("EMPTY_STORED_IDENTIFIER")

    if not isinstance(page_text, str) or not page_text.strip():
        reasons.append("PAGE_TEXT_UNAVAILABLE")
    elif len(page_text) > MAX_PAGE_TEXT:
        # Bound work and do not claim that an unexamined page is clear.
        reasons.append("PAGE_TEXT_LIMIT")
    elif any("\u0c80" <= character <= "\u0cff" for character in page_text):
        # Reuse the existing Kannada parser on the persisted primary OCR text.
        # Do not infer that syntactically valid numbers are accurate.
        parsed = parse_kannada_identifiers(page_text)
        if parsed["invalid_subject_identifiers"]:
            reasons.append("INVALID_SUBJECT_IDENTIFIER")
        if parsed["invalid_boundary_identifiers"]:
            reasons.append("INVALID_BOUNDARY_IDENTIFIER")

    return {
        "recommended": bool(reasons),
        "reason_codes": reasons,
        "stored_identifier_count": len(populated),
        "uncertain_identifier_count": uncertain,
        "human_review_required": True,
        "read_only": True,
        "verified": False,
        "automatic_alert_allowed": False,
    }
