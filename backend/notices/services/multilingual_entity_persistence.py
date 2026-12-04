"""Map multilingual extraction results to unverified entity candidates."""

from notices.models import Notice, NoticeEntity

from notices.services.party_address_persistence import (
    build_party_address_entities,
)

from notices.services.evidence_persistence import (
    validate_evidence_payload,
)


IDENTIFIER_MAPPING = {
    "survey_numbers": (
        NoticeEntity.EntityType.SURVEY_NUMBER, ""
    ),
    "subdivision_numbers": (
        NoticeEntity.EntityType.SUBDIVISION_NUMBER, ""
    ),
    "plot_numbers": (
        NoticeEntity.EntityType.PLOT_NUMBER, ""
    ),
    "tp_numbers": (
        NoticeEntity.EntityType.TP_NUMBER, ""
    ),
    "property_numbers": (
        NoticeEntity.EntityType.PROPERTY_NUMBER, ""
    ),
    "site_numbers": (
        NoticeEntity.EntityType.PROPERTY_NUMBER, "Site No. "
    ),
    "khata_numbers": (
        NoticeEntity.EntityType.PROPERTY_NUMBER, "Khata No. "
    ),
    "pid_numbers": (
        NoticeEntity.EntityType.PROPERTY_NUMBER, "PID No. "
    ),
    "municipal_numbers": (
        NoticeEntity.EntityType.PROPERTY_NUMBER, "Municipal No. "
    ),
    "flat_numbers": (
        NoticeEntity.EntityType.PROPERTY_NUMBER, "Flat No. "
    ),
    "hissa_numbers": (
        NoticeEntity.EntityType.OTHER, "Hissa No. "
    ),
    "khasra_numbers": (
        NoticeEntity.EntityType.OTHER, "Khasra No. "
    ),
    "document_numbers": (
        NoticeEntity.EntityType.OTHER, "Document No. "
    ),
}


def normalize_values(values):

    if values is None:
        return []

    if isinstance(values, (str, int, float)):
        values = [values]

    if not isinstance(values, (list, tuple)):
        return []

    result = []
    seen = set()

    for value in values:

        if not isinstance(value, (str, int, float)):
            continue

        if isinstance(value, bool):
            continue

        value = str(value).strip()

        if not value:
            continue

        key = value.casefold()

        if key not in seen:
            seen.add(key)
            result.append(value)

    return result


def build_multilingual_entities(result):

    validate_evidence_payload(result)

    fields = result.get("fields") or {}

    if not isinstance(fields, dict):
        raise ValueError("Invalid structured fields")

    entities = []
    seen = set()

    def add_entity(entity_type, value, source_text=""):

        value = str(value).strip()

        if not value:
            return

        key = (
            entity_type,
            value.casefold(),
        )

        if key in seen:
            return

        seen.add(key)

        entities.append({
            "entity_type": entity_type,
            "value": value,
            "confidence": Notice.Confidence.LOW,
            "source_text": source_text,
        })

    # Identifier conflict information belongs to
    # the final structured fields.

    blocked = fields.get("blocked_identifier_fields")

    # Fail closed if conflict information is missing
    # or has an unexpected format.

    if not isinstance(blocked, list):
        return entities

    if any(
        not isinstance(field, str)
        for field in blocked
    ):
        return entities

    blocked_fields = {
        field.strip().casefold()
        for field in blocked
    }

    known_fields = set(IDENTIFIER_MAPPING)

    known_fields.update(
        field[:-1]
        for field in IDENTIFIER_MAPPING
    )

    # Recognize validation fields that are not currently
    # mapped as property identifier entities.

    known_fields.update({
        "property_area",
        "response_deadline",
        "assessment_number",
        "assessment_numbers",
        "registration_number",
        "registration_numbers",
    })

    # Unknown conflict labels still require inspection.

    if blocked_fields - known_fields:
        return entities

    for field_name, mapping in IDENTIFIER_MAPPING.items():

        scalar_name = field_name[:-1]

        # Block both scalar and plural representations
        # of the same conflicting identifier.

        if (
            field_name in blocked_fields
            or scalar_name in blocked_fields
        ):
            continue

        entity_type, prefix = mapping

        values = normalize_values(
            fields.get(field_name)
        )

        if not values:
            values = normalize_values(
                fields.get(scalar_name)
            )

        for value in values:

            add_entity(
                entity_type,
                prefix + value,
                result["raw_text"],
            )

    # Map validated location candidates.

    location_validation = result.get(
        "location_validation"
    ) or {}

    validations = location_validation.get(
        "validations"
    ) or {}

    conflicting_fields = location_validation.get(
        "conflicting_fields"
    )

    if (
        isinstance(validations, dict)
        and isinstance(conflicting_fields, list)
    ):

        for field_name in [
            "village",
            "hobli",
            "taluk",
            "district",
        ]:

            if field_name in conflicting_fields:
                continue

            validation = validations.get(
                field_name
            ) or {}

            status = validation.get("status")

            if status not in (
                "CONSISTENT_UNVERIFIED",
                "SECONDARY_NOT_AVAILABLE",
            ):
                continue

            candidates = normalize_values(
                validation.get(
                    "original_source_a_candidates"
                )
            )

            # Do not select an ambiguous location.

            if len(candidates) != 1:
                continue

            add_entity(
                NoticeEntity.EntityType.LOCATION,
                f"{field_name.title()}: {candidates[0]}",
                result["raw_text"],
            )

    # Map objection deadline candidates.

    deadline_validation = result.get(
        "deadline_validation"
    )

    if (
        isinstance(deadline_validation, dict)
        and "response_deadline" not in blocked_fields
    ):

        status = deadline_validation.get("status")

        primary = deadline_validation.get("primary")

        if (
            status in (
                "SECONDARY_NOT_AVAILABLE",
                "CONSISTENT_UNVERIFIED",
            )
            and isinstance(primary, dict)
        ):

            candidates = primary.get(
                "deadline_candidates"
            )

            if (
                isinstance(candidates, list)
                and len(candidates) == 1
                and primary.get("candidate_count") == 1
            ):

                candidate = candidates[0]

                if isinstance(candidate, dict):

                    value = candidate.get(
                        "deadline_value"
                    )

                    unit = candidate.get(
                        "deadline_unit"
                    )

                    role = candidate.get(
                        "deadline_role"
                    )

                    evidence = candidate.get(
                        "source_text"
                    )

                    unit_mapping = {
                        "DAYS": "day",
                        "WEEKS": "week",
                        "MONTHS": "month",
                        "YEARS": "year",
                    }

                    if (
                        role == "OBJECTION_DEADLINE"
                        and type(value) is int
                        and value > 0
                        and isinstance(unit, str)
                        and unit in unit_mapping
                        and isinstance(evidence, str)
                        and evidence.strip()
                        and candidate.get("verified") is False
                        and candidate.get("requires_review") is True
                        and candidate.get("eligible_for_alert") is False
                    ):

                        label = unit_mapping[unit]

                        if value != 1:
                            label += "s"

                        add_entity(
                            NoticeEntity.EntityType.OBJECTION_DEADLINE,
                            f"{value} {label}",
                            evidence,
                        )

    # Map conservative party and address candidates.

    for candidate in build_party_address_entities(result):

        add_entity(
            candidate["entity_type"],
            candidate["value"],
            candidate["source_text"],
        )

    return entities


def save_multilingual_notice_entities(notice, result):
    """Persist unverified entities without modifying reviewed notices."""

    from django.db import transaction

    if notice.pk is None:
        raise ValueError(
            "Notice must be saved before entity persistence"
        )

    candidates = build_multilingual_entities(result)

    with transaction.atomic():

        locked_notice = (
            Notice.objects
            .select_for_update()
            .get(pk=notice.pk)
        )

        # Reuse the existing review protection.

        from documents.services.database_saver import (
            is_reviewed_notice,
        )

        if is_reviewed_notice(locked_notice):
            return 0

        existing = {
            (
                entity_type,
                value.strip().casefold(),
            )
            for entity_type, value in
            NoticeEntity.objects.filter(
                notice=locked_notice
            ).values_list(
                "entity_type",
                "value",
            )
        }

        new_entities = []

        for candidate in candidates:

            key = (
                candidate["entity_type"],
                candidate["value"].strip().casefold(),
            )

            if key in existing:
                continue

            existing.add(key)

            new_entities.append(
                NoticeEntity(
                    notice=locked_notice,
                    entity_type=candidate["entity_type"],
                    value=candidate["value"],
                    confidence=Notice.Confidence.LOW,
                    source_text=candidate["source_text"],
                )
            )

        if new_entities:

            NoticeEntity.objects.bulk_create(
                new_entities
            )

        return len(new_entities)
