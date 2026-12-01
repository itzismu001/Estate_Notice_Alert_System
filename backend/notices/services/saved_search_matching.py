"""Read-only matching adapter for saved property searches."""

from django.db.models import Prefetch

from notices.models import Notice

from searches.models import (
    SavedSearch,
    SavedSearchCriteria,
)

from notices.services.property_search import (
    SearchCriterion,
    match_notice,
    MAX_CRITERIA,
    ALLOWED_MATCH_MODES,
)


def build_saved_search_criteria(saved_search):

    if saved_search.match_mode not in ALLOWED_MATCH_MODES:
        raise ValueError("Invalid saved search match mode.")

    rows = getattr(
        saved_search,
        "matching_criteria",
        None,
    )

    if rows is None:

        rows = list(
            saved_search.criteria.order_by("id")[
                :MAX_CRITERIA + 1
            ]
        )

    if not rows:
        raise ValueError("Saved search has no criteria.")

    if len(rows) > MAX_CRITERIA:
        raise ValueError("Too many saved search criteria.")

    criteria = []

    for row in rows:

        criteria.append(
            SearchCriterion(
                field_type=row.field_type,
                search_value=row.search_value,
                match_type=row.match_type,
            )
        )

    return tuple(criteria)


def match_saved_search_to_notice(
    saved_search,
    notice,
):

    if not saved_search.is_active:
        return None

    if not saved_search.user.is_active:
        return None

    if notice.status != Notice.Status.APPROVED:
        return None

    criteria = build_saved_search_criteria(
        saved_search
    )

    result = match_notice(
        notice,
        criteria,
        match_mode=saved_search.match_mode,
    )

    if result is None:
        return None

    return {
        "saved_search_id": saved_search.pk,
        "user_id": saved_search.user_id,
        "notice_id": notice.pk,
        "match_mode": saved_search.match_mode,
        "matched_count": result["matched_count"],
        "criteria_count": result["criteria_count"],
        "matched_criteria": result["matched_criteria"],
        "requires_property_verification": True,
        "property_identity_verified": False,
        "notification_eligibility_evaluated": False,
        "eligible_for_alert": False,
    }


def evaluate_saved_searches_for_notice(
    *,
    notice_id,
):

    notice = Notice.objects.get(pk=notice_id)

    report = {
        "notice_id": notice.pk,
        "notice_status": notice.status,
        "evaluated_count": 0,
        "matched_count": 0,
        "invalid_count": 0,
        "matches": [],
        "invalid_searches": [],
        "notification_eligibility_evaluated": False,
        "eligible_for_alert": False,
    }

    if notice.status != Notice.Status.APPROVED:
        return report

    # Load notice entities once for all saved searches.

    notice.search_entities = list(
        notice.entities.all()
    )

    searches = (
        SavedSearch.objects.filter(
            is_active=True,
            user__is_active=True,
        )
        .select_related("user")
        .prefetch_related(
            Prefetch(
                "criteria",
                queryset=(
                    SavedSearchCriteria.objects
                    .order_by("id")
                ),
                to_attr="matching_criteria",
            )
        )
        .order_by("id")
    )

    for saved_search in searches.iterator(
        chunk_size=200
    ):

        report["evaluated_count"] += 1

        try:

            result = match_saved_search_to_notice(
                saved_search,
                notice,
            )

        except ValueError:

            report["invalid_count"] += 1

            report["invalid_searches"].append({
                "saved_search_id": saved_search.pk,
                "reason": "INVALID_SEARCH_CONFIGURATION",
            })

            continue

        if result is not None:

            report["matches"].append(result)

    report["matched_count"] = len(
        report["matches"]
    )

    return report
