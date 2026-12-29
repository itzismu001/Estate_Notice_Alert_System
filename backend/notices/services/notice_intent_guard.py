"""Conservative Kannada editorial false-positive filter.

This is a narrow negative-evidence guard, not a positive notice classifier.
Ordinary property and legal keywords alone are never grounds for rejection.
Formal, parcel-specific, mixed-language and unclear evidence is preserved.
"""

import re
import unicodedata


def normalize(text):
    text = unicodedata.normalize("NFC", text or "").casefold()
    text = text.replace("\u200c", "").replace("\u200d", "")
    return re.sub(r"\s+", " ", text).strip()


# Strong positive evidence takes precedence over editorial clues.
FORMAL_PHRASES = (
    "ಸಾರ್ವಜನಿಕ ಪ್ರಕಟಣೆ", "ಸಾರ್ವಜನಿಕ ಪ್ರಕಟಣಿ", "ಸಾರ್ವಜನಿಕ ಸೂಚನೆ",
    "ಈ ಮೂಲಕ", "ಈ ಪ್ರಕಟಣೆಯ ಮೂಲಕ", "ಸಾರ್ವಜನಿಕರಿಗೆ ಈ ಮೂಲಕ",
    "ಆಕ್ಷೇಪಣೆ", "ಆಕ್ಷೇಪಣೆಗಳನ್ನು", "ತಕರಾರು", "ಚಕ್ಕುಬಂದಿ",
    "ನಿಗದಿತ ಅವಧಿ", "ದಿನಗಳೊಳಗಾಗಿ", "ದಿನಗಳ ಒಳಗಾಗಿ",
    "ದಿನಗಳೊಳಗೆ", "ಆಸಕ್ತರು", "ಕಕ್ಷಿದಾರರ", "ಮಾಲೀಕರ ಪರವಾಗಿ",
    "ಭೂಸ್ವಾಧೀನ", "ಭೂ ಸ್ವಾಧೀನ", "ಸ್ವಾಧೀನಪಡಿಸಿಕೊಳ್ಳಲು",
    "ಹರಾಜು ಪ್ರಕಟಣೆ", "ಟೆಂಡರ್ ಪ್ರಕಟಣೆ",
    "public notice", "legal notice", "notice is hereby",
    "hereby informed", "hereby given", "objections",
    "schedule of property", "property schedule", "on behalf of my client",
    "sarfaesi", "auction notice", "possession notice", "court notice",
    "land acquisition", "interested persons",
)

PARCEL_NUMBER = re.compile(
    r"(?:ಸರ್ವೆ|ಸರ್ವೇ|ಸರ್ವೇಕ್ಷಣೆ|ಖಾತೆ|ನಿವೇಶನ|ಪಿ\s*\.?\s*ಐ\s*\.?\s*ಡಿ"
    r"|\bsurvey\b|\bsy\.?|\bkhata\b|\bplot\b|\bpid\b)"
    r"\s*(?:ಸಂಖ್ಯೆ|ಸಂ\s*\.?|ನಂ\s*\.?|ನಂಬರ್|no\.?|number|#)?"
    r"\s*[:.\-]?\s*[0-9೦-೯]"
)

# A named paper is not required; these phrases describe editorial attribution.
EDITORIAL_ATTRIBUTION = (
    "ಕನ್ನಡಪ್ರಭ ವಾರ್ತೆ", "ಕನ್ನಡ ಪ್ರಭ ವಾರ್ತೆ", "ವಿಜಯವಾಣಿ ವಾರ್ತೆ",
    "ವಿಶ್ವವಾಣಿ ವಾರ್ತೆ", "ಪ್ರಜಾವಾಣಿ ವಾರ್ತೆ",
    "ವಿಶೇಷ ವರದಿಗಾರ", "ನಮ್ಮ ವರದಿಗಾರ",
)
PRESS_CONTEXT = (
    "ಪತ್ರಿಕಾಗೋಷ್ಠಿ", "ಸುದ್ದಿಗೋಷ್ಠಿ", "ಸುದ್ದಿಗಾರರೊಂದಿಗೆ",
    "ಸುದ್ದಿಗಾರರಿಗೆ", "ಪತ್ರಕರ್ತರೊಂದಿಗೆ", "ಮಾಧ್ಯಮದವರೊಂದಿಗೆ",
)
REPORTED_SPEECH = (
    "ಎಂದರು", "ತಿಳಿಸಿದರು", "ಹೇಳಿದರು", "ಅಭಿಪ್ರಾಯಪಟ್ಟರು",
    "ಪ್ರತಿಕ್ರಿಯಿಸಿದರು", "ಮಾತನಾಡಿದರು", "ಎಂದು ಹೇಳಿದರು",
)
PUBLIC_ASSET = ("ಸಾರ್ವಜನಿಕ ಸ್ವತ್ತು", "ಸಾರ್ವಜನಿಕ ಆಸ್ತಿ", "ಸಾರ್ವಜನಿಕ ಆಸ್ತಿಯ")
# Distinct concepts must be present, not just spelling variants of one term.
TRANSPORT_GROUPS = (
    ("ರೈಲ್ವೆ", "ರೈಲು", "ರೈಲಿನಲ್ಲಿ", "ರೈಲಿಗೆ"),
    ("ಪ್ರಯಾಣಿಕ", "ಪ್ರಯಾಣಿಕರ"),
    ("ಬೋಗಿ", "ಆಸನ", "ಸೀಟು", "ಕಿಟಕಿ"),
)
DAMAGE_CONTEXT = ("ಹಾನಿ", "ದಂಡ", "ಒಡೆಯ", "ಕಲ್ಲೆಸೆ", "ಕದ್ದೊಯ್ಯ")


def matches(text, terms):
    return [term for term in terms if normalize(term) in text]


def inspect_notice_intent(raw_text):
    text = normalize(raw_text)
    kn = len(re.findall(r"[\u0c85-\u0cb9]", text))
    en = len(re.findall(r"[a-z]", text))
    # Limit the first release to Kannada-dominant text, including OCR noise.
    eligible = kn >= 15 and kn / max(1, kn + en) >= 0.5
    formal = matches(text, FORMAL_PHRASES)
    if PARCEL_NUMBER.search(text):
        formal.append("parcel_number")

    news = []
    if matches(text, EDITORIAL_ATTRIBUTION):
        news.append("editorial_attribution")
    if matches(text, PRESS_CONTEXT) and matches(text, REPORTED_SPEECH):
        news.append("reported_press_statement")
    transport = sum(bool(matches(text, group)) for group in TRANSPORT_GROUPS)
    if (
        matches(text, PUBLIC_ASSET)
        and transport >= 2
        and matches(text, DAMAGE_CONTEXT)
    ):
        news.append("public_transport_asset_article")

    return {
        "kannada_dominant": eligible,
        "formal_evidence": formal,
        "editorial_evidence": news,
        "clear_editorial": bool(eligible and news and not formal),
    }


def evaluate_editorial_guard(raw_text, secondary_text=None):
    """Reject only clear editorial evidence with no conflicting OCR source.

    When secondary OCR exists, both passes must independently support a news
    article. Empty or uncertain secondary OCR never supplies corroboration.
    """
    sources = {"primary": inspect_notice_intent(raw_text)}
    if secondary_text is not None:
        sources["secondary"] = inspect_notice_intent(secondary_text)
    return {
        "version": "kannada_editorial_v1",
        "sources": sources,
        "reject_editorial": all(
            result["clear_editorial"] for result in sources.values()
        ),
    }
