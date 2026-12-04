from dataclasses import dataclass

from django.db.models import Prefetch

from notices.services.search_candidate_filter import (
    find_candidate_notice_ids,
)


from notices.models import Notice, NoticeEntity

from notices.services.search_normalizer import (
    normalize_search_value,
    IDENTIFIER_TYPES,
)


ALLOWED_FIELDS = frozenset({
    "PROPERTY_NUMBER",
    "SURVEY_NUMBER",
    "SUBDIVISION_NUMBER",
    "TP_NUMBER",
    "PLOT_NUMBER",
    "PROPERTY_ADDRESS",
    "LOCATION",
    "OWNER",
    "LEGAL_HEIR",
    "ADVOCATE",
})

ALLOWED_MATCH_TYPES = frozenset({
    "EXACT",
    "CONTAINS",
    "PARTIAL",
})

ALLOWED_MATCH_MODES = frozenset({
    "ALL",
    "ANY",
})

MAX_CRITERIA = 20
MAX_SEARCH_LENGTH = 500


@dataclass(frozen=True)
class SearchCriterion:

    field_type: str
    search_value: str
    match_type: str = "EXACT"

    def __post_init__(self):

        if self.field_type not in ALLOWED_FIELDS:
            raise ValueError("Unsupported search field.")

        if self.match_type not in ALLOWED_MATCH_TYPES:
            raise ValueError("Unsupported match type.")

        if not isinstance(self.search_value, str):
            raise ValueError("Search value must be a string.")

        if len(self.search_value) > MAX_SEARCH_LENGTH:
            raise ValueError("Search value is too long.")

        normalized = normalize_search_value(
            self.field_type,
            self.search_value,
        )

        if not normalized:
            raise ValueError("Search value cannot be empty.")


def match_entity_value(
    *,
    field_type,
    stored_value,
    search_value,
    match_type="EXACT",
):
    """
    Compare normalized values without modifying
    original extracted property information.
    """

    criterion = SearchCriterion(
        field_type=field_type,
        search_value=search_value,
        match_type=match_type,
    )

    stored = normalize_search_value(
        criterion.field_type,
        stored_value,
    )

    query = normalize_search_value(
        criterion.field_type,
        criterion.search_value,
    )

    if not stored:
        return False

    if match_type == "EXACT" and field_type in {
        "PROPERTY_NUMBER",
        "SURVEY_NUMBER",
        "SUBDIVISION_NUMBER",
        "PLOT_NUMBER",
        "TP_NUMBER",
    }:

        from notices.services.identifier_normalizer import (
            match_field_identifier,
        )

        return match_field_identifier(
            field_type=field_type,
            stored_value=stored_value,
            search_value=search_value,
        )

    if match_type == "EXACT":
        return stored == query

    if match_type == "CONTAINS":
        return query in stored

    if match_type == "PARTIAL":
        return stored.startswith(query)

    return False


def match_notice(
    notice,
    criteria,
    *,
    match_mode="ALL",
):
    """
    Match one approved notice against search criteria.

    Returns matching entity evidence and match counts.
    """

    criteria = tuple(criteria)

    if match_mode not in ALLOWED_MATCH_MODES:
        raise ValueError("Unsupported match mode.")

    if not criteria:
        raise ValueError("At least one criterion is required.")

    if len(criteria) > MAX_CRITERIA:
        raise ValueError("Too many search criteria.")

    if not all(
        isinstance(item, SearchCriterion)
        for item in criteria
    ):
        raise ValueError("Invalid search criterion.")

    if notice.status != Notice.Status.APPROVED:
        return None

    entities = getattr(
        notice,
        "search_entities",
        None,
    )

    if entities is None:
        entities = list(notice.entities.all())

    matched_criteria = []

    for index, criterion in enumerate(criteria):

        matches = []

        for entity in entities:

            if entity.entity_type != criterion.field_type:
                continue

            if match_entity_value(
                field_type=criterion.field_type,
                stored_value=entity.value,
                search_value=criterion.search_value,
                match_type=criterion.match_type,
            ):
                matches.append({
                    "entity_id": entity.id,
                    "entity_type": entity.entity_type,
                    "value": entity.value,
                    "confidence": entity.confidence,
                    "match_type": criterion.match_type,
                })

        if matches:
            matched_criteria.append({
                "criterion_index": index,
                "field_type": criterion.field_type,
                "search_value": criterion.search_value,
                "match_type": criterion.match_type,
                "entities": matches,
            })

    matched_count = len(matched_criteria)

    if match_mode == "ALL":
        matched = matched_count == len(criteria)
    else:
        matched = matched_count > 0

    if not matched:
        return None

    return {
        "notice_id": notice.id,
        "matched_count": matched_count,
        "criteria_count": len(criteria),
        "matched_criteria": matched_criteria,
        "requires_property_verification": True,
    }


def search_notices(
    criteria,
    *,
    match_mode="ALL",
    notice_type=None,
):
    """
    Search approved property notices.

    This initial implementation performs normalized
    comparisons in Python after database filtering.
    """

    criteria = tuple(criteria)

    if match_mode not in ALLOWED_MATCH_MODES:
        raise ValueError("Unsupported match mode.")

    if not criteria:
        raise ValueError("At least one criterion is required.")

    if len(criteria) > MAX_CRITERIA:
        raise ValueError("Too many search criteria.")

    if not all(
        isinstance(item, SearchCriterion)
        for item in criteria
    ):
        raise ValueError("Invalid search criterion.")

    field_types = {
        criterion.field_type
        for criterion in criteria
    }

    candidate_ids = find_candidate_notice_ids(
        criteria,
        match_mode=match_mode,
        notice_type=notice_type,
    )

    if not candidate_ids:
        return []

    queryset = Notice.objects.filter(
        status=Notice.Status.APPROVED,
    )

    if len(candidate_ids) <= 5000:

        queryset = queryset.filter(
            pk__in=candidate_ids
        )

    else:

        # Avoid excessively large SQL IN clauses.
        # Final Python matching remains authoritative.

        queryset = queryset.filter(
            entities__entity_type__in=field_types
        ).distinct()

    if notice_type:
        queryset = queryset.filter(
            notice_type__iexact=notice_type
        )

    queryset = queryset.prefetch_related(
        Prefetch(
            "entities",
            queryset=NoticeEntity.objects.filter(
                entity_type__in=field_types
            ),
            to_attr="search_entities",
        )
    ).order_by("-created_at", "-id")

    results = []

    for notice in queryset.iterator(chunk_size=200):

        match = match_notice(
            notice,
            criteria,
            match_mode=match_mode,
        )

        if match is not None:
            results.append({
                "notice_id": notice.id,
                "title": notice.title,
                "notice_type": notice.notice_type,
                "status": notice.status,
                "confidence": notice.confidence,
                "created_at": notice.created_at,
                **match,
            })

    results.sort(
        key=lambda item: item["matched_count"],
        reverse=True,
    )

    return results
