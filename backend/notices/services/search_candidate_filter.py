"""Lightweight candidate selection before full notice matching."""

from collections import defaultdict

from notices.models import Notice, NoticeEntity

from notices.services.search_keys import (
    build_exact_search_key,
)

from notices.services.search_normalizer import (
    normalize_search_value,
)


def prepare_criteria(criteria):

    prepared = defaultdict(list)

    for index, criterion in enumerate(criteria):

        if criterion.match_type == "EXACT":

            key = build_exact_search_key(
                criterion.field_type,
                criterion.search_value,
            )

        else:

            key = normalize_search_value(
                criterion.field_type,
                criterion.search_value,
            )

        prepared[criterion.field_type].append((
            index,
            criterion.match_type,
            key,
        ))

    return prepared


def find_candidate_notice_ids(
    criteria,
    *,
    match_mode="ALL",
    notice_type=None,
):

    criteria = tuple(criteria)

    if not criteria:
        raise ValueError("Search criteria are required.")

    if match_mode not in ("ALL", "ANY"):
        raise ValueError("Unsupported match mode.")

    prepared = prepare_criteria(criteria)

    queryset = NoticeEntity.objects.filter(
        notice__status=Notice.Status.APPROVED,
        entity_type__in=prepared.keys(),
    )

    if notice_type:

        queryset = queryset.filter(
            notice__notice_type__iexact=notice_type
        )

    rows = queryset.order_by().values_list(
        "notice_id",
        "entity_type",
        "value",
    )

    matched_masks = {}

    required_mask = (1 << len(criteria)) - 1

    for notice_id, field_type, value in rows.iterator(
        chunk_size=2000
    ):

        mask = matched_masks.get(notice_id, 0)

        if mask == required_mask:
            continue

        if match_mode == "ANY" and mask:
            continue

        field_criteria = prepared[field_type]

        exact_key = None
        normalized = None

        if any(
            mode == "EXACT"
            for _, mode, _ in field_criteria
        ):

            exact_key = build_exact_search_key(
                field_type,
                value,
            )

        if any(
            mode != "EXACT"
            for _, mode, _ in field_criteria
        ):

            normalized = normalize_search_value(
                field_type,
                value,
            )

        for index, mode, query in field_criteria:

            bit = 1 << index

            if mask & bit:
                continue

            if query is None:
                continue

            matched = False

            if mode == "EXACT":

                matched = (
                    exact_key is not None
                    and exact_key == query
                )

            elif mode == "CONTAINS":

                matched = bool(
                    normalized and query in normalized
                )

            elif mode == "PARTIAL":

                matched = bool(
                    normalized
                    and normalized.startswith(query)
                )

            if matched:

                mask |= bit

        if mask:

            matched_masks[notice_id] = mask

    if match_mode == "ALL":

        return {
            notice_id
            for notice_id, mask in matched_masks.items()
            if mask == required_mask
        }

    return set(matched_masks)
