"""Pure, narrow selection of OCR candidates eligible for manual promotion."""

import re


def _dict(value):
    return value if isinstance(value, dict) else {}


def _ids(values):
    if (
        not isinstance(values, list)
        or not values
        or len(values) > 200
        or any(
            not isinstance(value, str)
            or not re.fullmatch(r"[0-9]+(?:[/\-][0-9A-Za-z]+)*", value)
            or len(value) > 40
            for value in values
        )
        or len(set(values)) != len(values)
    ):
        return []
    return values


def _group(location):
    groups = _dict(location).get("survey_location_groups")
    if not isinstance(groups, list) or len(groups) != 1:
        return None
    group = _dict(groups[0])
    village = group.get("village")
    numbers = _ids(group.get("survey_numbers"))
    evidence = group.get("source_evidence")
    if (
        not isinstance(village, str) or not village.strip() or len(village) > 100
        or not numbers or not isinstance(evidence, list)
        or not evidence or not all(isinstance(item, str) and item.strip() for item in evidence)
        or group.get("verified") is not False
        or group.get("requires_review") is not True
        or group.get("approved_for_search") is not False
        or group.get("eligible_for_alert") is not False
    ):
        return None
    return village, numbers, list(dict.fromkeys(evidence))


def _agreement(validation, field, status):
    item = _dict(_dict(validation.get("validations")).get(field))
    a = _ids(item.get("source_a_candidates"))
    b = _ids(item.get("source_b_candidates"))
    if (
        item.get("status") != status or not a or set(a) != set(b)
        or item.get("verified") is not False or item.get("requires_review") is not True
        or item.get("selected_value") != (a[0] if status == "CONSISTENT_UNVERIFIED" else None)
        or item.get("invalid_candidates") != []
        or item.get("source_a_invalid_evidence") != []
        or item.get("source_b_invalid_evidence") != []
        or field in (validation.get("conflicting_fields") or [])
        or field in (validation.get("invalid_fields") or [])
        or set(_ids(item.get("all_candidates"))) != set(a)
    ):
        return []
    return a


def candidate_options(result, entities):
    """Return the narrow set of offerable actions; never promote automatically.

    This revision handles a single explicit survey village group or a single
    agreed subject site. Mixed/multi-schedule evidence requires separate review.
    Existing entities are supplied by the server, not by the client.
    """
    result = _dict(result)
    if (
        result.get("retain_candidate") is not True
        or result.get("decision") != "ACCEPT"
        or result.get("verified") is not False
        or result.get("requires_review") is not True
        or result.get("eligible_for_alert") is not False
    ):
        return []

    validation = _dict(result.get("ocr_validation"))
    fields = _dict(result.get("fields"))
    blocked = fields.get("blocked_identifier_fields")
    if not isinstance(blocked, list) or not all(isinstance(x, str) for x in blocked):
        return []

    location = _dict(result.get("location_validation"))
    options = []
    existing = {(item["entity_type"], item["value"].strip().casefold()) for item in entities}

    # One explicit village group, matching the complete list in both OCR
    # sources. No candidate when another village group conflicts.
    survey = _agreement(validation, "survey_numbers", "MULTIPLE_CANDIDATES")
    primary_group = _group(location.get("primary_result"))
    secondary_result = _dict(location.get("secondary_result"))
    secondary_group = _group(secondary_result)
    secondary_mentions_groups = bool(secondary_result.get("survey_location_groups"))
    location_village = _dict(_dict(location.get("validations")).get("village"))
    existing_surveys = {value for kind, value in existing if kind == "SURVEY_NUMBER"}
    if (
        len(survey) > 1 and "survey_numbers" in blocked
        and primary_group is not None
        and set(primary_group[1]) == set(survey)
        and location.get("secondary_available") is True
        and location_village.get("status") == "CONSISTENT_UNVERIFIED"
        and location_village.get("original_source_a_candidates") == [primary_group[0]]
        and location_village.get("original_source_b_candidates") == [primary_group[0]]
        and "village" not in (location.get("conflicting_fields") or [])
        and (not secondary_mentions_groups or (
            secondary_group is not None
            and secondary_group[0].casefold() == primary_group[0].casefold()
            and set(secondary_group[1]) == set(survey)
        ))
        and existing_surveys <= {value.casefold() for value in survey}
    ):
        village, numbers, evidence = primary_group
        for value in numbers:
            if ("SURVEY_NUMBER", value.casefold()) not in existing:
                options.append({
                    "key": f"survey:{value}",
                    "entity_type": "SURVEY_NUMBER",
                    "value": value,
                    "context": f"Survey group: {village}",
                    "source_text": " | ".join(evidence),
                    "replacement_ids": [],
                    "allow_add": True,
                })

    # Single agreed subject site. A former party flat may be corrected
    # only when its exact number appears in the non-subject evidence.
    site = _agreement(validation, "site_numbers", "CONSISTENT_UNVERIFIED")
    primary_fields = _dict(_dict(result.get("primary_result")).get("fields"))
    subject = primary_fields.get("subject_text")
    non_subject = _dict(primary_fields.get("non_subject_identifiers"))
    if (
        len(site) == 1 and "site_numbers" not in blocked and "site_number" not in blocked
        and fields.get("site_numbers") == site
        and isinstance(subject, str) and subject.strip()
    ):
        value = f"Site No. {site[0]}"
        if ("PROPERTY_NUMBER", value.casefold()) not in existing:
            property_rows = [item for item in entities if item["entity_type"] == "PROPERTY_NUMBER"]
            party_flats = {f"flat no. {num}".casefold() for num in _ids(non_subject.get("flat_numbers"))}
            replacements = [
                item["id"] for item in property_rows
                if item["confidence"] == "LOW"
                and item["value"].strip().casefold() in party_flats
            ]
            # Don't infer which other property identifier should be replaced.
            if not property_rows or (len(property_rows) == len(replacements) == 1):
                options.append({
                    "key": f"site:{site[0]}",
                    "entity_type": "PROPERTY_NUMBER",
                    "value": value,
                    "context": "Subject property schedule (both OCR sources agree)",
                    "source_text": subject,
                    "replacement_ids": replacements,
                    "allow_add": not property_rows,
                })
    return options
