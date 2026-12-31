
import re
import unicodedata


# ==================================================
# TEXT NORMALIZATION
# ==================================================

def normalize_text(text):

    text = unicodedata.normalize(
        "NFC",
        text or ""
    )

    text = text.replace("\u200c", "")
    text = text.replace("\u200d", "")

    text = text.translate(
        str.maketrans(
            "೦೧೨೩೪೫೬೭೮೯",
            "0123456789"
        )
    )

    return re.sub(
        r"\s+",
        " ",
        text
    ).strip()


# ==================================================
# IDENTIFIER CONFIGURATION
# ==================================================

NUMBER_LABEL = (
    r"(?:ನಂ\.?|ಸಂ\.?|ಸಂಖ್ಯೆ|ನಂಬರ್|No\.?)"
)

# Capture the complete digit-led OCR token before validating its format.
# Letters can be legitimate suffixes (69ACC); suspicious punctuation such
# as "%" must be retained as invalid evidence, not cut off to yield "69".
# Keep commas, spaces and sentence punctuation as boundaries. Kannada prose
# can follow a number directly (69ರ), but Kannada letters/marks sandwiched
# between number components (69ಗ00) are suspicious OCR evidence.
IDENTIFIER = (
    r"[0-9][0-9A-Za-z/%@#*?_+=$~\-]*"
    r"(?:[\u0C80-\u0CFF]+[0-9][0-9A-Za-z/%@#*?_+=$~\-]*)*"
)

VALID_IDENTIFIER = r"[0-9][0-9A-Za-z]*(?:[/\-][0-9A-Za-z]+)*"

# Letter-prefixed site numbers are a distinct identifier format. Capture
# unknown Kannada prefixes too, but only accept explicit known letter names.
SITE_IDENTIFIER = (
    r"(?:(?:[A-Za-z]+|[\u0C80-\u0CFF]+)-)?" + IDENTIFIER
)
VALID_SITE_IDENTIFIER = (
    r"(?:[A-Za-z]{1,5}-)?" + VALID_IDENTIFIER
)
SITE_LETTER_NAMES = {"ಸಿ": "C", "ಡಿ": "D"}


def normalize_site_prefix(value):
    prefix, separator, suffix = value.partition("-")
    if separator and prefix in SITE_LETTER_NAMES:
        return SITE_LETTER_NAMES[prefix] + separator + suffix
    return value

PATTERNS = {

    "survey_numbers": (
        r"ಸರ್ವ[ೆೇ]\s*"
        r"(?:(?:ನಂ\.?|ಸಂ\.?|ಸಂಖ್ಯೆ|ನಂಬರ್)"
        r"(?P<plural>\s*ಗಳು)?|ಸ|oe|ಜ್)?"
    ),

    "site_numbers": (
        r"(?<![\w\u0C80-\u0CFF])(?:ನಿವೇಶನ|ನಿವೇಶ|ಸೈಟ್)\s*"
        + NUMBER_LABEL
    ),

    "khata_numbers": (
        r"ಖಾತ[ೆಾ]\s*"
        + NUMBER_LABEL
    ),

    "pid_numbers": (
        r"(?:ಈ|ಇ|E)?[\s\-]*"
        r"(?:ಪಿ\.?\s*ಐ\.?\s*ಡಿ\.?|PID)"
        r"\s*(?:" + NUMBER_LABEL + r")?"
    ),

    "document_numbers": (
        r"(?:ದಸ್ತಾವೇಜು|ದಾಖಲೆ)\s*"
        + NUMBER_LABEL
    ),

    "assessment_numbers": (
        r"ಅಸೆಸ್ಮೆಂಟ್\s*"
        r"(?:" + NUMBER_LABEL + r")?"
    ),

    "property_numbers": (
        r"(?:ಆಸ್ತಿ|ಆಸ್ತಿಯ|ಸ್ವತ್ತು|ಸ್ವತ್ತಿನ)\s*"
        + NUMBER_LABEL
    ),

    "registration_numbers": (
        r"ನೋಂದಣಿ\s*"
        + NUMBER_LABEL
    ),

    "flat_numbers": (
        r"ಫ್ಲಾಟ್\s*"
        + NUMBER_LABEL
    )
}


# ==================================================
# BOUNDARY SEPARATION
# ==================================================

BOUNDARY_PATTERN = (
    r"ಚಕ್ಕುಬಂದಿಗಳು"
    r"|ಚಕ್ಕುಬಂದಿ"
    r"|ಚಕ್ಕುಬದಿ"
    r"|ಚೆಕ್ಕುಬಂದಿ"
    r"|ಗಡಿಗಳು\s*:"
    r"|bounded\s+(?:as\s+under|by|on)"
    r"|boundaries\s*:"
    r"|east\s+by\s*:"
)


SCHEDULE_HEADING = re.compile(
    r"(?:ಅನುಸೂಚಿ|ಅನುಸೂಚಿಯ|ಆಸ್ತಿ\s+ಅನುಸೂಚಿ)"
    r"\s*(?:ಸ್ವತ್ತು|ಆಸ್ತಿ|ವಿವರ)?\s*[:.]?"
)


def split_explicit_schedule(raw_text):
    # A reference to a schedule in running prose is not a heading.
    # Keep line breaks until we have located a standalone heading.
    lines = (raw_text or "").splitlines()
    headings = [
        index for index, line in enumerate(lines)
        if SCHEDULE_HEADING.fullmatch(normalize_text(line))
    ]
    if len(headings) != 1:
        return "", normalize_text(raw_text), len(headings)
    index = headings[0]
    preamble = normalize_text("\n".join(lines[:index]))
    schedule = normalize_text("\n".join(lines[index:]))
    if not normalize_text("\n".join(lines[index + 1:])):
        return "", normalize_text(raw_text), len(headings)
    return preamble, schedule, len(headings)


def split_property_sections(text):

    match = re.search(
        BOUNDARY_PATTERN,
        text,
        re.IGNORECASE
    )

    if match is None:

        return text, ""

    return (
        text[:match.start()].strip(),
        text[match.start():].strip()
    )


# ==================================================
# IDENTIFIER VALIDATION
# ==================================================

def validate_identifier(value, remaining_text="", *, field=None):

    if not value:

        return False, "EMPTY_IDENTIFIER"

    if value.endswith(("/", "-")):

        return False, "INCOMPLETE_IDENTIFIER"

    if re.match(r"\.\d", remaining_text):

        return False, "DECIMAL_NOT_IDENTIFIER"

    if remaining_text.startswith(("/", "-")):

        return False, "POSSIBLE_TRUNCATION"

    format_pattern = (
        VALID_SITE_IDENTIFIER if field == "site_numbers" else VALID_IDENTIFIER
    )
    if not re.fullmatch(
        format_pattern,
        value
    ):

        return False, "INVALID_IDENTIFIER_FORMAT"

    return True, None


# ==================================================
# CONTEXT SAFETY
# ==================================================

def is_loan_account_context(text, position):

    previous_text = text[
        max(0, position - 30):position
    ]

    return bool(

        re.search(
            r"(?:ಸಾಲದ|ಸಾಲಗಾರರ|loan)\s*$",
            previous_text,
            re.IGNORECASE
        )
    )


# ==================================================
# EXTRACT INDIVIDUAL IDENTIFIER GROUPS
# ==================================================

def extract_identifier_groups(
    text,
    field,
    label_pattern
):

    values = []

    invalid_values = []

    evidence = []

    prefix = label_pattern + r"\s*[:.]?\s*"

    if field == "survey_numbers" and "(?P<plural>" in label_pattern:
        # A village group is permitted only after an explicit plural
        # survey label, and must end with its own colon.
        prefix += (
            r"(?(plural)(?:(?P<survey_group>"
            r"[\u0C80-\u0CFF]+(?:\s+[\u0C80-\u0CFF]+){0,2})"
            r"\s*:\s*)?)"
        )

    # A slash directly before a Khata value is ambiguous OCR evidence,
    # not an authorized delimiter. Retain it so another otherwise plausible
    # reading cannot hide the malformed occurrence.
    if field == "khata_numbers":
        identifier_pattern = r"/?" + IDENTIFIER
    elif field == "site_numbers":
        identifier_pattern = SITE_IDENTIFIER
    else:
        identifier_pattern = IDENTIFIER
    pattern = prefix + r"(?P<identifier>" + identifier_pattern + r")"

    for match in re.finditer(
        pattern,
        text,
        re.IGNORECASE
    ):

        if (

            field == "khata_numbers"

            and is_loan_account_context(
                text,
                match.start()
            )
        ):

            continue

        raw_value = match.group("identifier")
        explicit_plural = bool(match.groupdict().get("plural"))
        survey_group = match.groupdict().get("survey_group")

        # Preserve exact OCR evidence.

        candidates = [

            (raw_value, match.end())
        ]

        # Support lists such as:
        # Survey 108/4, 108/2 ಮತ್ತು 108/3.
        #
        # Limit continuation matching to survey
        # numbers to reduce accidental extraction
        # of dates, prices and measurements.

        if field == "survey_numbers":

            position = match.end()

            continuation_pattern = (

                r"\s*(?:,|ಮತ್ತು|and|&)\s*"

                r"(" + IDENTIFIER + r")"
            )

            while True:

                continuation = re.match(

                    continuation_pattern,

                    text[position:],

                    re.IGNORECASE
                )

                if continuation is None:

                    break

                next_value = continuation.group(1)

                next_position = (
                    position + continuation.end()
                )

                # Avoid consuming ordinary numbers
                # following comma-separated prose.

                if "/" not in next_value:
                    # Plain integer lists require the explicit plural
                    # label. Do not consume decimal amounts or prose
                    # numbers with units as survey identifiers.
                    tail = text[next_position:]
                    if not explicit_plural or not next_value.isdigit():
                        break
                    if re.match(r"\.\d", tail):
                        break
                    if not re.match(
                        r"\s*(?:$|[,;.)]|ಮತ್ತು|and\b|&)", tail,
                        re.IGNORECASE
                    ):
                        break

                candidates.append(
                    (next_value, next_position)
                )

                position = next_position

        for value, end_position in candidates:

            remaining_text = text[end_position:]

            # Only translate explicit Kannada letter names in a site prefix.
            # Never repair ambiguous OCR digits (e.g. 0-98 -> D-98).
            candidate = (
                normalize_site_prefix(value)
                if field == "site_numbers" else value
            )

            valid, reason = validate_identifier(
                candidate,
                remaining_text,
                field=field
            )

            context = text[

                max(0, match.start() - 30):

                min(len(text), end_position + 40)
            ]

            record = {

                "field": field,

                "value": value,

                "valid_format": valid,

                "reason": reason,

                "source_text": context,

                "verified": False
            }

            if valid and candidate != value:
                record["normalized_value"] = candidate

            if survey_group:
                record["survey_group"] = survey_group

            evidence.append(record)

            if valid:

                if candidate not in values:

                    values.append(candidate)

            else:

                invalid_values.append(record)

    return {

        "values": values,

        "invalid_values": invalid_values,

        "evidence": evidence
    }


# ==================================================
# EXTRACT IDENTIFIERS FROM A SECTION
# ==================================================

def extract_section_identifiers(text, *, boundary=False):

    identifiers = {}

    invalid_identifiers = []

    evidence = []

    for field, pattern in PATTERNS.items():

        if boundary and field == "site_numbers":
            # Observed OCR substitution in a directional boundary.
            # Do not expand the subject-property pattern with this typo.
            pattern = pattern.replace("ನಿವೇಶನ|ನಿವೇಶ|ಸೈಟ್", "ನಿವೇಶನ|ನಿವೇಶ|ನಿವೇತ|ಸೈಟ್")

        result = extract_identifier_groups(

            text,

            field,

            pattern
        )

        identifiers[field] = result["values"]

        invalid_identifiers.extend(
            result["invalid_values"]
        )

        evidence.extend(
            result["evidence"]
        )

    return {

        "identifiers": identifiers,

        "invalid_identifiers": invalid_identifiers,

        "evidence": evidence
    }


# ==================================================
# MAIN KANNADA IDENTIFIER PARSER
# ==================================================

def parse_kannada_identifiers(raw_text):

    preamble_text, text, schedule_count = split_explicit_schedule(raw_text)

    subject_text, boundary_text = (
        split_property_sections(text)
    )

    preamble = extract_section_identifiers(preamble_text)

    subject = extract_section_identifiers(
        subject_text
    )

    boundary = extract_section_identifiers(
        boundary_text, boundary=True
    )

    review_reasons = []

    if preamble["evidence"]:
        review_reasons.append(
            "Identifiers outside the explicit property schedule require review"
        )

    if schedule_count > 1:
        review_reasons.append(
            "Multiple schedule headings require property association verification"
        )

    if subject["invalid_identifiers"]:

        review_reasons.append(
            "Incomplete or invalid subject identifiers"
        )

    if boundary["invalid_identifiers"]:

        review_reasons.append(
            "Incomplete or invalid boundary identifiers"
        )

    boundary_marker_count = len(

        re.findall(
            BOUNDARY_PATTERN,
            text,
            re.IGNORECASE
        )
    )

    if boundary_marker_count > 1:

        review_reasons.append(
            "Repeated boundary markers require "
            "property schedule verification"
        )

    return {

        "subject_identifiers": (
            subject["identifiers"]
        ),

        "boundary_identifiers": (
            boundary["identifiers"]
        ),

        "invalid_subject_identifiers": (
            subject["invalid_identifiers"]
        ),

        "invalid_boundary_identifiers": (
            boundary["invalid_identifiers"]
        ),

        "non_subject_identifiers": preamble["identifiers"],

        "non_subject_identifier_evidence": preamble["evidence"],

        "subject_evidence": subject["evidence"],

        "boundary_evidence": boundary["evidence"],

        "subject_text": subject_text,

        "boundary_text": boundary_text,

        "requires_review": True,

        "verified": False,

        "review_reasons": review_reasons
    }
