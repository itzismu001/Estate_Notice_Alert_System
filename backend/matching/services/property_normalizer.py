"""Normalization utilities for registered property matching."""

import re
import unicodedata


def normalize_digits(value):
    if value is None:
        return ""

    if isinstance(value, bool):
        return ""

    if not isinstance(value, (str, int)):
        return ""

    result = []

    for character in str(value):
        try:
            result.append(str(unicodedata.decimal(character)))
        except ValueError:
            result.append(character)

    return "".join(result)


def normalize_identifier(value):
    """Normalize digits and separator spacing."""

    text = normalize_digits(value)

    text = unicodedata.normalize("NFC", text)
    text = text.strip().casefold()

    text = re.sub(r"\s+", " ", text)

    text = re.sub(
        r"\s*([/-])\s*",
        r"\1",
        text,
    )

    return text


def normalize_location(value):
    """Normalize location text without guessing translations."""

    if not isinstance(value, str):
        return ""

    text = unicodedata.normalize("NFC", value)

    text = normalize_digits(text)

    text = text.strip().casefold()

    text = re.sub(r"\s+", " ", text)

    return text


def build_survey_identifier(value, hissa_number=""):
    """Combine a survey number and subdivision safely."""

    survey = normalize_identifier(value)
    hissa = normalize_identifier(hissa_number)

    if not survey:
        return ""

    if hissa_number not in (None, "") and not hissa:
        return ""

    if not hissa:
        return survey

    if "/" in hissa:
        return ""

    if "/" in survey:
        existing_hissa = survey.rsplit("/", 1)[-1]

        if existing_hissa == hissa:
            return survey

        return ""

    return f"{survey}/{hissa}"


def identifiers_match(first, second):
    """Require exact normalized identifier equality."""

    left = normalize_identifier(first)
    right = normalize_identifier(second)

    if not left or not right:
        return False

    return left == right


def typed_identifiers_match(
    first_type,
    first_value,
    second_type,
    second_value,
):
    """Prevent matches across different identifier types."""

    if not isinstance(first_type, str):
        return False

    if not isinstance(second_type, str):
        return False

    left_type = first_type.strip().upper()
    right_type = second_type.strip().upper()

    supported_types = {
        "SURVEY",
        "SITE",
        "PLOT",
        "KHATA",
        "PID",
        "ASSESSMENT",
        "MUNICIPAL",
        "TP",
    }

    if left_type not in supported_types:
        return False

    if left_type != right_type:
        return False

    return identifiers_match(first_value, second_value)


def normalize_registered_identifier(identifier):
    """Convert a registered PropertyIdentifier into a matching key."""

    identifier_type = identifier.identifier_type

    if identifier_type == "SURVEY":
        value = build_survey_identifier(
            identifier.value,
            identifier.hissa_number,
        )
    else:
        value = normalize_identifier(identifier.value)

    return {
        "identifier_type": identifier_type,
        "normalized_value": value,
        "original_value": identifier.value,
        "original_hissa": identifier.hissa_number,
    }
