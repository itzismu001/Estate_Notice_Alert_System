import re
import unicodedata


IDENTIFIER_TYPES = frozenset({
    "PROPERTY_NUMBER",
    "SURVEY_NUMBER",
    "SUBDIVISION_NUMBER",
    "TP_NUMBER",
    "PLOT_NUMBER",
})


def normalize_unicode_digits(value):
    """
    Convert Unicode decimal digits to ASCII digits.

    Supports Kannada, Hindi, Gujarati and other
    Unicode decimal digit systems.
    """

    return "".join(
        str(unicodedata.decimal(char))
        if char.isdecimal()
        else char
        for char in value
    )


def normalize_text(value):
    """
    Normalize text for comparison without modifying
    the original stored extraction evidence.
    """

    if not isinstance(value, str):
        raise ValueError("Search value must be a string.")

    value = unicodedata.normalize("NFC", value)

    value = normalize_unicode_digits(value)

    value = value.casefold()

    value = re.sub(r"\s+", " ", value).strip()

    return value


def normalize_identifier(value):
    """
    Normalize property identifier formatting.

    Preserve meaningful separators and leading zeros.
    """

    value = normalize_text(value)

    value = re.sub(r"\s*([/-])\s*", r"\1", value)

    return value


def normalize_search_value(field_type, value):
    """
    Apply field-specific search normalization.
    """

    if field_type in IDENTIFIER_TYPES:
        return normalize_identifier(value)

    return normalize_text(value)
