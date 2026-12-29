"""Internal writer. Only trusted, reviewed schedule assignments may enter here."""
from django.db import transaction

from companies.models import Company
from notices.models import Notice, NoticeEntity
from properties.models import Property, PropertyIdentifier
from matching.models import PropertyMatch, PropertyMatchEvidence
from matching.services.location_matcher import normalize_location_value
from matching.services.notice_entity_adapter import convert_identifier, convert_location
from matching.services.persistence_policy import evaluate_persistence_eligibility
from matching.services.property_normalizer import normalize_registered_identifier
from matching.services.schedule_matching import evaluate_property_schedules


def _result(status, reason, match=None):
    return dict(status=status, reason=reason, match_id=match.pk if match else None,
                automatic_alert_allowed=False)


def _evidence(schedule, identifiers, entities):
    comparison = schedule["comparison"]
    selected = {pk: entities[pk] for pk in schedule["entity_ids"]}
    section = schedule["schedule_key"]

    def row(field, status, registered, extracted, left, right, entity=None, identifier=None):
        return PropertyMatchEvidence(
            field_name=field, comparison_status=status,
            registered_value=registered or "", extracted_value=extracted or "",
            normalized_registered_value=left or "", normalized_extracted_value=right or "",
            notice_entity=entity, property_identifier=identifier,
            source_text=entity.source_text if entity else "",
            explanation=f"Schedule {section} | {status} | "
                        f"Confidence {entity.confidence if entity else 'unavailable'}",
        )

    for item in comparison["matched_identifiers"]:
        entity = selected[item["entity_id"]]
        identifier = identifiers[item["property_identifier_id"]]
        raw = identifier.value
        if identifier.hissa_number:
            raw += "/" + identifier.hissa_number
        yield row(item["field"], "EXACT" if raw == entity.value else "NORMALIZED",
                  raw, entity.value, item["registered"], item["normalized_extracted"],
                  entity, identifier)

    for item in comparison["conflicting_identifiers"]:
        entity = selected[item["entity_id"]]
        converted = convert_identifier(entity)
        for identifier in identifiers.values():
            if identifier.identifier_type == item["field"]:
                left = normalize_registered_identifier(identifier)["normalized_value"]
                if left in item["registered"]:
                    raw = identifier.value
                    if identifier.hissa_number:
                        raw += "/" + identifier.hissa_number
                    yield row(item["field"], "CONFLICT", raw, entity.value,
                              left, converted["normalized_value"], entity, identifier)

    address = comparison.get("reviewed_address_context")
    if address:
        entity = selected[address["entity_id"]]
        yield PropertyMatchEvidence(
            field_name="PROPERTY_ADDRESS",
            comparison_status="PARTIAL",
            registered_value=address["registered"],
            extracted_value=entity.value,
            normalized_registered_value=address["normalized_registered"],
            normalized_extracted_value=address["normalized_extracted"],
            notice_entity=entity,
            source_text=entity.source_text,
            explanation=(
                f"Schedule {section} | Reviewed address-name correspondence "
                f"({address['registered_field']}) | Confidence {entity.confidence} "
                "| Context only; manager verification required"
            ),
        )

    locations = {}
    for entity in selected.values():
        location = convert_location(entity)
        if location:
            locations.setdefault(location["field"], []).append((entity, location))
    for item in comparison["location_evidence"]:
        field = item["field"]
        left = normalize_location_value(item["registered"])
        right = normalize_location_value(item["extracted"])
        sources = locations.get(field, [])
        if right and not sources:
            raise ValueError("Missing source for extracted location")
        if not sources:
            yield row(field, "MISSING", item["registered"], "", left, "")
        for entity, location in sources:
            if location["normalized_value"] != right:
                raise ValueError("Ambiguous location evidence")
            yield row(field, item["status"], item["registered"], location["original_value"],
                      left, right, entity)


@transaction.atomic
def persist_property_match(*, property_id, notice_id, verified_associations):
    """Use local database IDs only. Never accept scores or client-supplied groups."""
    prop = Property.objects.select_for_update().get(pk=property_id)
    company = Company.objects.select_for_update().get(pk=prop.company_id)
    notice = Notice.objects.select_for_update().get(pk=notice_id)
    if company.status != "ACTIVE" or prop.monitoring_status != "ACTIVE":
        return _result("BLOCKED", "Inactive company or property")
    if notice.status != "APPROVED":
        return _result("BLOCKED", "Notice requires approval")
    existing = PropertyMatch.objects.select_for_update().filter(
        property=prop, notice=notice).first()
    if existing:
        return _result("EXISTS", "Original match and review preserved", existing)

    identifiers = {i.pk: i for i in PropertyIdentifier.objects.select_for_update()
                   .filter(property=prop).order_by("pk")}
    if not identifiers or not (prop.village.strip() or prop.locality.strip()):
        return _result("BLOCKED", "Incomplete registration")
    entities = {e.pk: e for e in NoticeEntity.objects.select_for_update()
                .filter(notice=notice).order_by("pk")}
    owner_ids = {
        pk for pk, e in entities.items()
        if e.entity_type == "OWNER"
    }

    if owner_ids:

        from .verified_associations import get_verified_associations

        current = get_verified_associations(
            notice_id=notice.pk
        )

        if (
            not current
            or not isinstance(verified_associations, (list, tuple))
            or list(verified_associations) != current
        ):
            return _result(
                "MANUAL_REVIEW",
                "Current owner context review required",
            )

        verified_associations = current

    evaluation = evaluate_property_schedules(
        registered_property=prop, notice=notice,
        verified_associations=verified_associations,
    )
    if owner_ids:

        for item in evaluation["schedules"]:

            item["unmapped_entities"] = [
                e for e in item["unmapped_entities"]
                if e["entity_id"] not in owner_ids
                or e["entity_type"] != "OWNER"
            ]

    policy = evaluate_persistence_eligibility(
        registered_property=prop, notice=notice, evaluation=evaluation,
    )
    if not policy["can_persist"]:
        return _result(policy["status"], policy["reason"])
    schedule = policy["schedule"]
    comparison, score = schedule["comparison"], schedule["scoring"]
    evidence = list(_evidence(schedule, identifiers, entities))
    if not any(e.property_identifier_id and e.comparison_status in ("EXACT", "NORMALIZED")
               for e in evidence):
        raise ValueError("Missing linked identifier evidence")
    conflicts = set(comparison["conflicting_locations"])
    conflicts.update(i["field"] for i in comparison["conflicting_identifiers"])
    if owner_ids:

        from .owner_review import owner_review, name_key

        report = owner_review(prop, notice)

        for item in report["owners"]:

            if item["entity_id"] not in schedule["entity_ids"]:
                continue

            status = item["status"]
            raw = item["extracted"]
            role = item["matched_name_fields"]

            registered = (
                report["registered"][role[0]]
                if len(role) == 1
                else (
                    "Current: " + (prop.current_owner or "")
                    + " | Previous: " + (prop.previous_owner or "")
                )
            )

            evidence.append(
                PropertyMatchEvidence(
                    field_name="OWNER",
                    notice_entity=entities[item["entity_id"]],
                    registered_value=registered,
                    extracted_value=raw,
                    normalized_registered_value=name_key(registered),
                    normalized_extracted_value=name_key(raw),
                    comparison_status="PARTIAL",
                    source_text=item["source_text"],
                    explanation=(
                        f"Schedule {schedule['schedule_key']} | "
                        f"{status} | {item['confidence']} | "
                        "Name only. Review role and identity."
                    ),
                )
            )

            if status == "NAME_NOT_MATCHED":
                conflicts.add("OWNER")

            score["review_reasons"].append(
                "Owner review required: " + status
            )

    match, created = PropertyMatch.objects.get_or_create(
        property=prop, notice=notice,
        defaults=dict(
            review_status="PENDING_REVIEW", match_level=comparison["decision"],
            match_score=score["match_score"],
            matched_fields=sorted(set(comparison["matched_identifier_types"])
                                  | set(comparison["matched_locations"])),
            conflicting_fields=sorted(conflicts),
            missing_fields=comparison["missing_locations"],
            algorithm_version=score["algorithm_version"],
            match_summary=" | ".join([f"Schedule {schedule['schedule_key']}",
                                      score["priority"], *score["review_reasons"]]),
        ),
    )
    if not created:
        return _result("EXISTS", "Original match and review preserved", match)
    for item in evidence:
        item.match = match
    PropertyMatchEvidence.objects.bulk_create(evidence)
    return _result("CREATED", "Pending administrator review", match)
