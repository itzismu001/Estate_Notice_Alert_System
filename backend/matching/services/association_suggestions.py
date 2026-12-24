"""Read-only, unverified hints for a reviewer. Never supply these to persistence."""
import re
import unicodedata

# Match on the original text to preserve reviewer offsets, even after OCR errors.
_HEADER = re.compile(
    r"(?im)^[ \t]*(?:schedule(?:d)?(?:[ \t]+(?:of[ \t]+)?property)?"
    r"|property[ \t]+schedule|description of (?:immovable )?property"
    r"|(?:ಸ್ವತ್ತಿನ|ಸ್ಥತ್ತಿನ|ಆಸ್ತಿಯ|ಸ್ಥಿರಾಸ್ತಿಯ|ಪಹಣಿಯ)[ \t]+(?:ವಿವರ|ವಿವರಣೆ)"
    r"|ಷೆಡ್ಯೂಲ್(?:[ \t]+(?:ಸ್ವತ್ತು|ಆಸ್ತಿ))?)(?=[ \t\r\n:.(\-]|$)"
)
_STOP = re.compile(
    r"(?i)\b(?:boundaries|boundary|bounded|adjacent|adjoining|neighbou?ring"
    r"|advocate|office address|contact details)\b"
    r"|\b(?:east|west|north|south)\s*(?:by\b|:)"
    r"|ಚಕ್ಕುಬಂದಿ|ಚತುರ್ಬಂದಿ|ಪೂರ್ವಕ್ಕೆ|ಪಶ್ಚಿಮಕ್ಕೆ|ಉತ್ತರಕ್ಕೆ|ದಕ್ಷಿಣಕ್ಕೆ|ವಕೀಲ|ಕಛೇರಿ"
)
_LABEL = {
    "SURVEY": r"(?:\b(?:survey|sy\.?)\s*(?:number|no\.?|#)|ಸರ್ವ[ೆೇ]\s*(?:ಸಂಖ್ಯೆ|ನಂ\.?|ಸಂ\.?))",
    "SITE": r"(?:\bsite\s*(?:number|no\.?|#)|(?:ನಿವೇಶನ|ಸೈಟ್)\s*(?:ಸಂಖ್ಯೆ|ನಂ\.?|ಸಂ\.?))",
    "PLOT": r"\bplot\s*(?:number|no\.?|#)",
    "PID": r"\bpid\b(?:\s*(?:number|no\.?))?",
    "KHATA": r"\bkhata\s*(?:number|no\.?)",
}
_TOKEN = re.compile(
    "|".join(f"(?P<{key}>{value})" for key, value in _LABEL.items()), re.I,
)
_NUMBER = re.compile(
    r"\s*[:.]?\s*(\d+[a-z]?(?:\s*[/.-]\s*[a-z0-9\d]+)*)"
    r"(?![\w/\-]|\s*[/\-]|\s*\.\s*\d)", re.I
)
_LOCATION = re.compile(r"(state|district|taluk|hobli|village|locality)\s*:\s*(.+)", re.I)


def _key(text):
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    return re.sub(r"\s+", "", text).casefold()


def _tokens(text):
    for label in _TOKEN.finditer(text):
        number = _NUMBER.match(text, label.end())
        if number:
            yield label.lastgroup, _key(number[1]), label.start(), number.end()


def _identifier(entity):
    value = entity.value.strip()
    kind = {"SURVEY_NUMBER": "SURVEY", "PLOT_NUMBER": "PLOT"}.get(entity.entity_type)
    if kind and _NUMBER.fullmatch(value):
        return kind, _key(value)
    if kind or entity.entity_type == "PROPERTY_NUMBER":
        for field, key, start, end in _tokens(value):
            if start == 0 and end == len(value) and (not kind or kind == field):
                return field, key
    return None


def suggest_notice_associations(notice):
    """Return JSON-ready spans [start,end) in notice_text. No database writes."""
    text = notice.notice_text or ""
    rows = list(notice.entities.all())
    headers = list(_HEADER.finditer(text))
    sections, hints, unresolved, issues = [], [], [], []
    if not headers:
        issues.append("NO_EXPLICIT_SCHEDULE")
    if not rows:
        issues.append("NO_ENTITIES")
    if not notice.pk or len({e.pk for e in rows}) != len(rows) or any(
        not e.pk or e.notice_id != notice.pk for e in rows
    ):
        raise ValueError("Expected distinct saved entities belonging to this notice")

    for i, header in enumerate(headers):
        end = headers[i+1].start() if i+1 < len(headers) else len(text)
        stop = _STOP.search(text, header.end(), end)
        limit = stop.start() if stop else end
        start = header.end()
        key = f"SCHEDULE_{i+1}"
        section = dict(schedule_key=key, start=start, end=limit)
        sections.append(section)
        tokens = list(_tokens(text[start:limit]))
        if not tokens:
            issues.append(f"{key}:NO_LABELLED_IDENTIFIER")
        for field in _LABEL:
            if len({t[1] for t in tokens if t[0] == field}) > 1:
                issues.append(f"{key}:MULTIPLE_{field}")

    for row in rows:
        identifier = _identifier(row)
        location = _LOCATION.fullmatch(row.value.strip()) if row.entity_type == "LOCATION" else None
        hits = []
        for section in sections:
            base = section["start"]
            body = text[base:section["end"]]
            if identifier:
                spans = [(a, b) for field, val, a, b in _tokens(body)
                         if (field, val) == identifier]
            elif location:
                # Literal location only. Never infer translations or repair OCR here.
                pattern = r"(?<![\w\u0c80-\u0cff])" + re.escape(location[2]) + r"(?![\w\u0c80-\u0cff])"
                spans = [m.span() for m in re.finditer(pattern, body, re.I)]
            else:
                spans = []
            for a, b in spans:
                hits.append(dict(schedule_key=section["schedule_key"],
                                 start=base+a, end=base+b, text=body[a:b]))
        keys = {hit["schedule_key"] for hit in hits}
        if len(keys) == 1:
            hints.append(dict(entity_id=row.pk, suggested_section=hits[0]["schedule_key"],
                              spans=hits, confidence=getattr(row, "confidence", None)))
        else:
            reason = "MULTIPLE_SECTIONS" if keys else (
                "NO_SAFE_SPAN" if identifier or location else "UNSUPPORTED_ENTITY")
            unresolved.append(dict(entity_id=row.pk, reason=reason, spans=hits))

    return dict(notice_id=notice.pk, sections=sections, suggestions=hints,
                unresolved=unresolved, issues=issues, status="REVIEW_REQUIRED",
                verified_associations=[], requires_review=True,
                automatic_alert_allowed=False, can_persist=False)
