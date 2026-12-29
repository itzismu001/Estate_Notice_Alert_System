
import re

from notices.services.location_extractor import (
    normalize_location_text,
    extract_property_locations
)

from notices.services.location_validator import (
    validate_location_candidates,
    canonicalize_location,
)

from notices.services.kannada_identifier_parser import (
    SCHEDULE_HEADING,
    split_explicit_schedule,
    parse_kannada_identifiers,
)


# ==================================================
# PROPERTY DESCRIPTION MARKERS
# ==================================================

PROPERTY_MARKERS = (

    "schedule property",

    "scheduled property",

    "schedule of property",

    "property schedule",

    "description of property",

    "description of immovable property",

    "immovable property bearing",

    "property bearing",

    "property situated",

    "property located",

    "ಸ್ವತ್ತಿನ ವಿವರ",
    "ಸ್ಥತ್ತಿನ ವಿವರ",
    "ಪಹಣಿಯ ವಿವರ",

    "ಸ್ವತ್ತಿನ ವಿವರಣೆ",

    "ಸ್ಥಿರಾಸ್ತಿಯ ವಿವರ",

    "ಸ್ಥಿರ ಆಸ್ತಿಯ ವಿವರಣೆ",

    "ಆಸ್ತಿಯ ವಿವರ",

    "ಅಡಮಾನಿತ ಆಸ್ತಿಯ ವಿವರ",

    "ಷೆಡ್ಯೂಲ್ ಸ್ವತ್ತು",

    "ಷೆಡ್ಯೂಲ್ ಆಸ್ತಿ",

    "ಪೆಡ್ಯೂಲ್ ಸ್ಥತ್ತಿನ ವಿವರ"
)


# ==================================================
# PROPERTY IDENTIFIER MARKERS
# ==================================================

IDENTIFIER_PATTERN = (

    r"(?:"

    r"\bsurvey\s*(?:no\.?|number)"

    r"|\bsy\.?\s*no\.?"

    r"|\bsite\s*(?:no\.?|number)"

    r"|\bplot\s*(?:no\.?|number)"

    r"|\bpid\s*(?:no\.?|number)?"

    r"|ಸರ್ವ[ೆೇ]\s*(?:ನಂ\.?|ಸಂ\.?|ಸಂಖ್ಯೆ)"

    r"|(?:ನಿವೇಶನ|ಸೈಟ್)\s*"

    r"(?:ನಂ\.?|ಸಂ\.?|ಸಂಖ್ಯೆ)"

    r")"

    r"\s*[:.]?\s*\d+"
)


# ==================================================
# NON-PROPERTY ADDRESS MARKERS
# ==================================================

NON_PROPERTY_MARKERS = (

    "advocate office",
    "advocate ba",
    "advocate llb",
    "advocate ll.b",
    "advocate, office",
    "office :",
    "office:",
    "mobile :",
    "mobile:",
    "e-mail id",

    "advocate's office",

    "office address",

    "registered office",

    "branch office",

    "address of advocate",

    "residential address",

    "residing at",

    "resident of",

    "borrower address",

    "ವಕೀಲರು",

    "ವಕೀಲರ ವಿಳಾಸ",

    "ಕಛೇರಿ ವಿಳಾಸ",

    "ಕಚೇರಿ ವಿಳಾಸ",

    "ನೋಂದಾಯಿತ ಕಛೇರಿ",

    "ಶಾಖಾ ಕಛೇರಿ",

    "ಶಾಖಾ ಕಚೇರಿ",

    "ವಾಸ ನಂ",
    "ವಾಸ "
)


# ==================================================
# BOUNDARY MARKERS
# ==================================================

BOUNDARY_PATTERN = (

    r"ಚಕ್ಕುಬಂದಿಗಳು"

    r"|ಚಕ್ಕುಬಂದಿ"

    r"|ಚಕ್ಕುಬದಿ"

    r"|ಚೆಕ್ಕುಬಂದಿ"

    r"|bounded\s+(?:by|on|as\s+under)"

    r"|boundaries\s*:"

    r"|east\s+by\s*:"
)


# ==================================================
# FIND TEXT MARKERS
# ==================================================

def find_markers(text, markers):

    pattern = "|".join(

        re.escape(marker)

        for marker in sorted(
            markers,
            key=len,
            reverse=True
        )
    )

    return list(

        re.finditer(

            pattern,

            text,

            re.IGNORECASE
        )
    )


# ==================================================
# FIND EXPLICIT PROPERTY DESCRIPTION SECTIONS
# ==================================================

def extract_property_sections(text):

    text = normalize_location_text(text)

    markers = find_markers(
        text,
        PROPERTY_MARKERS
    )

    sections = []

    for index, marker in enumerate(markers):

        start = marker.start()

        end = (

            markers[index + 1].start()

            if index + 1 < len(markers)

            else len(text)
        )

        section = text[start:end]

        # Exclude later non-property addresses.

        stop_markers = find_markers(

            section[marker.end() - start:],

            NON_PROPERTY_MARKERS
        )

        if stop_markers:

            end = (

                marker.end()

                + stop_markers[0].start()
            )

            section = text[start:end]

        # Boundary descriptions can contain
        # neighbouring property locations.

        boundary = re.search(

            BOUNDARY_PATTERN,

            section,

            re.IGNORECASE
        )

        if boundary:

            end = start + boundary.start()

            section = text[start:end]

        if section.strip():

            sections.append({

                "text": section.strip(),

                "start": start,

                "end": end,

                "method": "EXPLICIT_PROPERTY_SECTION",

                "marker": marker.group(),

                "verified": False
            })

    return sections


# ==================================================
# EXPLICIT KANNADA PROPERTY / WORKS SECTIONS
# ==================================================

def trim_subject_section(section):
    stops = find_markers(section, NON_PROPERTY_MARKERS)
    boundary = re.search(BOUNDARY_PATTERN, section, re.IGNORECASE)
    end = len(section)
    if stops:
        end = min(end, stops[0].start())
    if boundary:
        end = min(end, boundary.start())
    return section[:end].strip()


def extract_kannada_property_sections(raw_text):
    preamble, schedule, heading_count = split_explicit_schedule(raw_text)
    nonempty_lines = [
        normalize_location_text(line) for line in (raw_text or "").splitlines()
        if normalize_location_text(line)
    ]

    # A standalone schedule heading, not a reference within prose.
    if heading_count == 1 and (
        preamble or (
            len(nonempty_lines) > 1
            and SCHEDULE_HEADING.fullmatch(nonempty_lines[0])
        )
    ):
        section = trim_subject_section(schedule)
        start = len(preamble) + (1 if preamble else 0)
        return [{
            "text": section,
            "start": start,
            "end": start + len(section),
            "method": "EXPLICIT_PROPERTY_SECTION",
            "marker": "KANNADA_SCHEDULE_HEADING",
            "verified": False,
        }] if section else []

    # A public works description can contain affected parcels without
    # an ordinary property schedule. Use only an explicit works heading
    # plus a labelled village/survey list; do not use generic news text.
    text = normalize_location_text(raw_text)
    markers = list(re.finditer(
        r"(?:ಕಾಮಗಾರಿಯ|ಕಾಮಗಾರಿ|ಯೋಜನೆಯ)\s+ಹೆಸರು\s*:",
        text,
    ))
    sections = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        section = text[marker.start():end]
        end_marker = re.search(
            r"ಅಂದಾಜು\s+ವೆಚ್ಚ|ಸಹಿ\s*[:/\-]|"
            r"ಕಾರ್ಯನಿರ್ವಾಹಕ\s+ಇಂಜಿನಿಯರ್",
            section,
        )
        if end_marker:
            section = section[:end_marker.start()]
        section = trim_subject_section(section)
        parsed = parse_kannada_identifiers(section)
        if not any(
            entry.get("valid_format") and entry.get("survey_group")
            for entry in parsed["subject_evidence"]
        ):
            continue
        sections.append({
            "text": section,
            "start": marker.start(),
            "end": marker.start() + len(section),
            "method": "EXPLICIT_KANNADA_WORKS_SECTION",
            "marker": marker.group(),
            "verified": False,
        })
    return sections


def extract_survey_location_groups(section, section_candidates):
    # Keep each labelled group distinct. Administrative values are
    # section-level context, not verified parcel-to-location links.
    groups = {}
    for entry in parse_kannada_identifiers(section["text"])["subject_evidence"]:
        label = entry.get("survey_group")
        if (
            entry.get("field") != "survey_numbers"
            or not label
            or not entry.get("valid_format")
        ):
            continue
        village = canonicalize_location(label)
        if not village:
            continue
        key = village.casefold()
        group = groups.setdefault(key, {
            "village": village,
            "original_village_label": label,
            "survey_numbers": [],
            "district_candidates": list(section_candidates.get("district", [])),
            "taluk_candidates": list(section_candidates.get("taluk", [])),
            "hobli_candidates": list(section_candidates.get("hobli", [])),
            "source_evidence": [],
            "requires_review": True,
            "verified": False,
            "approved_for_search": False,
            "eligible_for_alert": False,
        })
        value = entry["value"]
        if value not in group["survey_numbers"]:
            group["survey_numbers"].append(value)
        group["source_evidence"].append(entry["source_text"])
    return list(groups.values())


# ==================================================
# IDENTIFIER PROXIMITY FALLBACK
# ==================================================

def extract_identifier_contexts(
    text,
    window=180
):

    text = normalize_location_text(text)

    contexts = []

    for match in re.finditer(

        IDENTIFIER_PATTERN,

        text,

        re.IGNORECASE
    ):

        start = max(

            0,

            match.start() - window
        )

        end = min(

            len(text),

            match.end() + window
        )

        # Restrict context to text after the most
        # recent non-property address marker.

        previous_markers = find_markers(

            text[start:match.start()],

            NON_PROPERTY_MARKERS
        )

        if previous_markers:

            start += previous_markers[-1].end()

        # Stop before later address markers.

        following_markers = find_markers(

            text[match.end():end],

            NON_PROPERTY_MARKERS
        )

        if following_markers:

            end = (

                match.end()

                + following_markers[0].start()
            )

        # Prevent crossing into a boundary section.

        boundary = re.search(

            BOUNDARY_PATTERN,

            text[match.end():end],

            re.IGNORECASE
        )

        if boundary:

            end = (

                match.end()

                + boundary.start()
            )

        # A previous boundary marker makes this
        # identifier's property role uncertain.

        previous_boundary = re.search(

            BOUNDARY_PATTERN,

            text[:match.start()],

            re.IGNORECASE
        )

        if previous_boundary:

            continue

        prefix = text[start:match.start()]

        property_transitions = list(

            re.finditer(

                r"ಇವರುಗಳೇ|ಇವರೇ|"
                r"whereas|"
                r"in respect of|"
                r"property situated",

                prefix,

                re.IGNORECASE
            )
        )

        if property_transitions:

            start += property_transitions[-1].end()

        context = text[start:end].strip()

        if context:

            contexts.append({

                "text": context,

                "start": start,

                "end": end,

                "method": "IDENTIFIER_PROXIMITY",

                "marker": match.group(),

                "verified": False
            })

    return contexts


# ==================================================
# MAIN LOCATION ASSOCIATION
# ==================================================

def associate_property_locations(raw_text):

    text = normalize_location_text(
        raw_text
    )

    # Preserve every location in the original notice.

    original_locations = validate_location_candidates(

        text,

        extract_property_locations(text)
    )

    sections = extract_kannada_property_sections(raw_text)

    if not sections:
        sections = extract_property_sections(text)

    method = sections[0]["method"] if sections else "EXPLICIT_PROPERTY_SECTION"

    if not sections:

        sections = extract_identifier_contexts(
            text
        )

        method = "IDENTIFIER_PROXIMITY"

    if not sections:

        method = "NO_PROPERTY_CONTEXT"

    candidates = {}

    evidence = []

    survey_location_groups = []

    for section in sections:

        section_result = (
            validate_location_candidates(

                section["text"],

                extract_property_locations(
                    section["text"]
                )
            )
        )

        section_candidates = section_result[
            "normalized_location_candidates"
        ]

        groups = extract_survey_location_groups(section, section_candidates)
        survey_location_groups.extend(groups)

        for group in groups:
            values = section_candidates.setdefault("village", [])
            if group["village"].casefold() not in {v.casefold() for v in values}:
                values.append(group["village"])

        for field, values in section_candidates.items():

            candidates.setdefault(
                field,
                []
            )

            for value in values:

                existing = [

                    item.casefold()

                    for item in candidates[field]
                ]

                if value.casefold() not in existing:

                    candidates[field].append(value)

                evidence.append({

                    "field": field,

                    "value": value,

                    "association_method": (
                        section["method"]
                    ),

                    "source_text": section["text"],

                    "verified": False
                })

    ambiguous_fields = [

        field

        for field, values in candidates.items()

        if len(values) > 1
    ]

    return {

        "association_method": method,

        "property_location_candidates": candidates,

        "all_notice_location_candidates": (

            original_locations[
                "normalized_location_candidates"
            ]
        ),

        "property_sections": sections,

        "survey_location_groups": survey_location_groups,

        "location_association_evidence": evidence,

        "ambiguous_location_fields": ambiguous_fields,

        "property_address": None,

        "requires_review": True,

        "verified": False,

        "review_reasons": [

            "Property location association is heuristic",

            "Location candidates require human verification",

            "Multiple property schedules may require separation"
        ]
    }
