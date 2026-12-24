"""Name evidence for review only. Never infer identity or title."""
import unicodedata


def name_key(value):
    return " ".join(unicodedata.normalize("NFC", value or "").casefold().split())


def owner_review(property_record, notice):
    registered = {"current": property_record.current_owner,
                  "previous": property_record.previous_owner}
    owners = []
    for entity in notice.entities.all():
        if entity.entity_type != "OWNER":
            continue
        if not entity.pk or entity.notice_id != notice.pk:
            raise ValueError("Invalid owner source")
        key = name_key(entity.value)
        roles = [role for role, name in registered.items() if key and key == name_key(name)]
        if not key or not any(c.isalpha() for c in key):
            status = "UNREADABLE"
            roles = []
        elif not any(name_key(n) for n in registered.values()):
            status = "NO_REGISTERED_NAME"
        elif not roles:
            status = "NAME_NOT_MATCHED"
        elif len(roles) > 1:
            status = "BOTH_NAME_FIELDS"
        else:
            status = roles[0].upper() + "_NAME_MATCH"
        owners.append(dict(entity_id=entity.pk, extracted=entity.value, status=status,
                           confidence=entity.confidence, matched_name_fields=roles,
                           source_text=entity.source_text))
    reasons = []
    if len(owners) > 1:
        reasons.append("MULTIPLE_OWNER_ENTITIES")
    if any(row["confidence"] != "HIGH" for row in owners):
        reasons.append("LOW_OR_UNKNOWN_CONFIDENCE")
    if any(row["status"] not in ("CURRENT_NAME_MATCH", "PREVIOUS_NAME_MATCH") for row in owners):
        reasons.append("CHECK_NAME_AND_ROLE")
    return dict(property_code=property_record.property_code, notice_id=notice.pk,
                approval_status=notice.status, registered=registered, owners=owners,
                owner_review_required=bool(owners), reasons=reasons,
                score_adjustment=0, automatic_alert_allowed=False, can_persist=False)
