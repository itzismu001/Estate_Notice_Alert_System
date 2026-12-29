"""Conservative evidence-based property match scoring."""

IDENTIFIER_WEIGHTS = {
    "PID": 40,
    "SITE": 20,
    "PLOT": 20,
    "KHATA": 20,
    "TP": 15,
    "ASSESSMENT": 15,
    "MUNICIPAL": 15,
}

LOCATION_WEIGHTS = {
    "village": 20,
    "locality": 15,
    "hobli": 10,
    "taluk": 10,
    "district": 5,
    "state": 5,
}


def calculate_match_score(comparison):

    decision = comparison.get("decision", "INSUFFICIENT")

    identifiers = comparison.get(
        "matched_identifiers", []
    )

    locations = comparison.get(
        "matched_locations", []
    )

    identifier_scores = {}
    location_scores = {}

    for item in identifiers:

        field = item.get("field", "")
        value = item.get("registered", "")

        if not value:
            continue

        if field == "SURVEY":
            points = 40 if "/" in value else 30
        else:
            points = IDENTIFIER_WEIGHTS.get(field, 0)

        if points:
            identifier_scores[field] = max(
                identifier_scores.get(field, 0),
                points,
            )

    for field in set(locations):

        points = LOCATION_WEIGHTS.get(field, 0)

        if points:
            location_scores[field] = points

    identifier_total = sum(identifier_scores.values())
    location_total = sum(location_scores.values())

    raw_score = identifier_total + location_total

    score = min(raw_score, 100)

    reasons = []

    has_conflicts = bool(
        comparison.get("conflicting_identifiers")
        or comparison.get("conflicting_locations")
    )

    has_ambiguity = bool(
        comparison.get("ambiguous_identifiers")
        or comparison.get("ambiguous_locations")
    )

    low_confidence = any(
        item.get("confidence") not in ("HIGH", "MEDIUM")
        for item in identifiers
    )

    if not identifier_scores or decision == "NO_MATCH":

        score = 0
        priority = "NO_MATCH"
        reasons.append("No supported identifier match")

    elif has_ambiguity or decision == "AMBIGUOUS":

        score = min(score, 39)
        priority = "AMBIGUOUS_REVIEW"
        reasons.append("Multiple unresolved candidates")

    elif has_conflicts or decision == "CONFLICT":

        score = min(score, 39)
        priority = "CONFLICT_REVIEW"
        reasons.append("Conflicting property information")

    elif decision not in ("STRONG", "POTENTIAL"):

        score = min(score, 29)
        priority = "INSUFFICIENT"
        reasons.append("Insufficient supporting evidence")

    elif decision == "POTENTIAL":

        score = min(score, 69)
        priority = "STANDARD_REVIEW"

    elif score >= 70:

        priority = "HIGH_PRIORITY_REVIEW"

    else:

        priority = "STANDARD_REVIEW"

    if comparison.get("reviewed_survey_group"):
        reasons.append("Explicit reviewed survey group: compared matching member only; individual property verification required")

    if low_confidence:

        reasons.append(
            "Low or unknown identifier extraction confidence"
        )

        if priority == "HIGH_PRIORITY_REVIEW":
            priority = "STANDARD_REVIEW"

    return {
        "decision": decision,
        "identifier_scores": identifier_scores,
        "location_scores": location_scores,
        "identifier_total": identifier_total,
        "location_total": location_total,
        "raw_score": raw_score,
        "match_score": score,
        "priority": priority,
        "low_confidence_identifiers": low_confidence,
        "review_reasons": reasons,
        "requires_review": priority not in (
            "NO_MATCH",
            "INSUFFICIENT",
        ),
        "automatic_alert_allowed": False,
        "algorithm_version": "1.0",
    }
