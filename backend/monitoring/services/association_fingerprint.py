import hashlib
import json

from notices.models import Notice, NoticeEntity


FINGERPRINT_SCHEMA_VERSION = 1


def build_notice_evidence_snapshot(notice_id):
    notice = Notice.objects.get(pk=notice_id)

    entities = list(
        NoticeEntity.objects.filter(
            notice_id=notice.pk
        )
        .order_by("pk")
        .values(
            "id",
            "entity_type",
            "value",
            "confidence",
            "source_text",
        )
    )

    return {
        "schema_version": FINGERPRINT_SCHEMA_VERSION,
        "notice_id": notice.pk,
        "title": notice.title,
        "notice_text": notice.notice_text,
        "status": notice.status,
        "entities": entities,
    }


def calculate_evidence_fingerprint(snapshot):
    serialized = json.dumps(
        snapshot,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def get_notice_evidence_fingerprint(notice_id):
    snapshot = build_notice_evidence_snapshot(
        notice_id
    )

    return calculate_evidence_fingerprint(
        snapshot
    )


def is_evidence_fingerprint_current(
    notice_id,
    stored_fingerprint,
):
    if not stored_fingerprint:
        return False

    try:
        current_fingerprint = (
            get_notice_evidence_fingerprint(notice_id)
        )
    except Notice.DoesNotExist:
        return False

    return current_fingerprint == stored_fingerprint
