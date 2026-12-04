from django.db import transaction
from django.utils import timezone

from notices.models import Notice
from notices.services.property_match_verification import (
    ensure_pending_verification_history,
    invalidate_changed_match_evidence,
    invalidate_removed_match,
)
from notices.services.saved_search_matching import (
    evaluate_saved_searches_for_notice,
)
from notifications.services import queue_approved_notice_notifications
from searches.models import SavedSearch, SavedSearchMatch


@transaction.atomic
def match_approved_notice(notice_id):
    """Persist canonical property-search matches for an approved notice."""
    notice = Notice.objects.select_for_update().get(pk=notice_id)
    if notice.status != Notice.Status.APPROVED:
        return []

    report = evaluate_saved_searches_for_notice(notice_id=notice.pk)
    matched_ids = set()
    persisted = []

    for evidence in report["matches"]:
        search_id = evidence["saved_search_id"]
        matched_ids.add(search_id)
        match, created = SavedSearchMatch.objects.get_or_create(
            saved_search_id=search_id,
            notice=notice,
            defaults={"matched_criteria": evidence["matched_criteria"]},
        )
        if not created:
            invalidate_changed_match_evidence(
                match,
                evidence["matched_criteria"],
            )
            ensure_pending_verification_history(match)
        if created:
            ensure_pending_verification_history(match)
            persisted.append(match)

    stale_matches = SavedSearchMatch.objects.filter(notice=notice)
    if matched_ids:
        stale_matches = stale_matches.exclude(saved_search_id__in=matched_ids)
    stale_ids = list(stale_matches.filter(is_current=True).values_list("id", flat=True))
    for stale_id in stale_ids:
        stale = SavedSearchMatch.objects.select_related("saved_search").get(pk=stale_id)
        invalidate_removed_match(stale)
    return persisted


@transaction.atomic
def refresh_saved_search(search_id):
    """Re-evaluate approved notices after search criteria or state changes."""
    search = SavedSearch.objects.get(pk=search_id)
    if not search.is_active:
        stale_notice_ids = SavedSearchMatch.objects.filter(
            saved_search=search,
        ).values_list("notice_id", flat=True).distinct()
        for notice_id in stale_notice_ids:
            Notice.objects.select_for_update().get(pk=notice_id)
            matches = SavedSearchMatch.objects.select_for_update().filter(
                saved_search=search,
                notice_id=notice_id,
                is_current=True,
            )
            for match in matches.select_related("saved_search"):
                invalidate_removed_match(match)
        return 0

    count = 0
    notice_ids = Notice.objects.filter(
        status=Notice.Status.APPROVED,
    ).values_list("id", flat=True)
    for notice_id in notice_ids.iterator():
        match_approved_notice(notice_id)
        if SavedSearchMatch.objects.filter(
            saved_search=search,
            notice_id=notice_id,
            is_current=True,
        ).exists():
            count += 1
            queue_approved_notice_notifications(notice_id)
    return count
