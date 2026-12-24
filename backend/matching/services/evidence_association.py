"""Keep evidence from separate property schedules isolated."""


class AssociationRequired(ValueError):
    pass


def group_property_evidence(
    notice_id,
    entities,
    associations,
):
    """
    Group entities using explicitly verified schedule assignments.

    associations contains (entity_id, schedule_key) pairs.
    """

    groups = {}
    rows = {}
    seen = set()

    if not notice_id:
        raise AssociationRequired("Unsaved notice")

    for entity in entities:

        if (
            not entity.pk
            or entity.notice_id != notice_id
            or entity.pk in rows
        ):
            raise AssociationRequired(
                "Invalid or unrelated entity"
            )

        rows[entity.pk] = entity

    for entity_id, section in associations:

        if entity_id not in rows:
            raise AssociationRequired(
                "Unknown entity"
            )

        if entity_id in seen:
            raise AssociationRequired(
                "Multiple schedule assignments"
            )

        if (
            not isinstance(section, str)
            or not section.strip()
        ):
            raise AssociationRequired(
                "Missing schedule identifier"
            )

        seen.add(entity_id)

        groups.setdefault(
            section.strip(), []
        ).append(rows[entity_id])

    if not rows or seen != rows.keys():
        raise AssociationRequired(
            "Incomplete property evidence association"
        )

    return groups
