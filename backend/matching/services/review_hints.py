"""Supplement literal schedule spans with conservative, review-only hints."""
import re
from types import SimpleNamespace

from .association_suggestions import _identifier, _key, _LOCATION, _tokens, suggest_notice_associations

# Restrict repairs to the observed label noise. Never repair the digits.
_SURVEY = re.compile(
    r"(?<![\w\u0c80-\u0cff])ಸರ್ವ[ೆೇ][ \t]+oe[ \t]+"
    r"(?P<number>\d+[ \t]*/[ \t]*\d+[a-z]?)"
    r"(?=$|[ \t\r\n,;.])"
    r"(?!\s*(?:[/.-]\s*[\w\u0c80-\u0cff]|\d|[a-z]\b|ಹಿಸ್ಸಾ))", re.I
)
_TALUK = re.compile(
    r"(?<![\w\u0c80-\u0cff])ಬೆಂಗಳೂರು\s+ಉತ್ತರ\s+ತಾಲ್ಲೂಕು(?![\w\u0c80-\u0cff])"
)


def suggest_review_hints(notice):
    rows = list(notice.entities.all())
    text = notice.notice_text or ""
    snapshot = SimpleNamespace(pk=notice.pk, notice_text=text,
                               entities=SimpleNamespace(all=lambda: rows))
    report = suggest_notice_associations(snapshot)
    hints = {h["entity_id"]: h for h in report["suggestions"]}
    pending = {h["entity_id"]: h for h in report["unresolved"]}
    for hint in hints.values():
        hint["method"] = "LITERAL_OR_NORMALIZED"
    conflicts = set()
    for section in report["sections"]:
        key = section["schedule_key"]
        body = text[section["start"]:section["end"]]
        numbers = {v for kind, v, *_ in _tokens(body) if kind == "SURVEY"}
        numbers.update(_key(m["number"]) for m in _SURVEY.finditer(body))
        if len(numbers) > 1:
            conflicts.add(key)
            issue = key + ":MULTIPLE_SURVEY"
            if issue not in report["issues"]:
                report["issues"].append(issue)
    for row in rows:
        if row.pk in pending and pending[row.pk]["reason"] != "NO_SAFE_SPAN":
            continue
        ident = _identifier(row)
        loc = _LOCATION.fullmatch(row.value.strip()) if row.entity_type == "LOCATION" else None
        if ident and ident[0] == "SURVEY":
            pattern, method = _SURVEY, "OCR_LABEL_CANDIDATE"
        elif (loc and loc[1].casefold() == "taluk" and
              " ".join(loc[2].casefold().split()) == "bengaluru north"):
            pattern, method = _TALUK, "KANNADA_TALUK_CANDIDATE"
        else:
            continue
        extra = []
        for section in report["sections"]:
            for match in pattern.finditer(text, section["start"], section["end"]):
                if pattern is _SURVEY and _key(match["number"]) != ident[1]:
                    continue
                extra.append(dict(schedule_key=section["schedule_key"], start=match.start(),
                                  end=match.end(), text=match[0]))
        previous = hints.get(row.pk)
        spans = (previous["spans"] if previous else []) + extra
        if not spans:
            continue
        keys = {span["schedule_key"] for span in spans}
        if len(keys) != 1 or (pattern is _SURVEY and keys & conflicts):
            hints.pop(row.pk, None)
            reason = "MULTIPLE_SECTIONS" if len(keys) > 1 else "MULTIPLE_SURVEY"
            pending[row.pk] = dict(entity_id=row.pk, reason=reason, spans=spans)
            continue
        if previous:
            continue
        key = spans[0]["schedule_key"]
        pending.pop(row.pk, None)
        hints[row.pk] = dict(entity_id=row.pk, suggested_section=key, spans=spans,
                             method=method, confidence=getattr(row, "confidence", None))
    report["suggestions"] = list(hints.values())
    report["unresolved"] = list(pending.values())
    report.update(status="REVIEW_REQUIRED", verified_associations=[], requires_review=True,
                  can_persist=False, automatic_alert_allowed=False)
    return report
