from django.db import transaction
from django.utils import timezone

from notices.models import Notice, NoticeEntity
from searches.models import SavedSearch, SavedSearchCriteria, SavedSearchMatch


ENTITY_TYPE_BY_CRITERIA = {
    SavedSearchCriteria.FieldType.PROPERTY_NUMBER: NoticeEntity.EntityType.PROPERTY_NUMBER,
    SavedSearchCriteria.FieldType.SURVEY_NUMBER: NoticeEntity.EntityType.SURVEY_NUMBER,
    SavedSearchCriteria.FieldType.SUBDIVISION_NUMBER: NoticeEntity.EntityType.SUBDIVISION_NUMBER,
    SavedSearchCriteria.FieldType.TP_NUMBER: NoticeEntity.EntityType.TP_NUMBER,
    SavedSearchCriteria.FieldType.PLOT_NUMBER: NoticeEntity.EntityType.PLOT_NUMBER,
    SavedSearchCriteria.FieldType.PROPERTY_ADDRESS: NoticeEntity.EntityType.PROPERTY_ADDRESS,
    SavedSearchCriteria.FieldType.LOCATION: NoticeEntity.EntityType.LOCATION,
    SavedSearchCriteria.FieldType.OWNER: NoticeEntity.EntityType.OWNER,
    SavedSearchCriteria.FieldType.LEGAL_HEIR: NoticeEntity.EntityType.LEGAL_HEIR,
    SavedSearchCriteria.FieldType.ADVOCATE: NoticeEntity.EntityType.ADVOCATE,
}


def _criterion_matches(criteria, entities):
    expected_type = ENTITY_TYPE_BY_CRITERIA.get(criteria.field_type)
    needle = criteria.search_value.strip().casefold()
    if not needle:
        return False
    for entity in entities:
        if entity.entity_type != expected_type:
            continue
        value = entity.value.strip().casefold()
        if criteria.match_type == SavedSearchCriteria.MatchType.EXACT and value == needle:
            return True
        if criteria.match_type in (SavedSearchCriteria.MatchType.CONTAINS, SavedSearchCriteria.MatchType.PARTIAL) and needle in value:
            return True
    return False


@transaction.atomic
def match_approved_notice(notice_id):
    """Persist active customer searches matching an approved notice's extracted entities."""
    notice = Notice.objects.select_for_update().get(pk=notice_id)
    if notice.status != Notice.Status.APPROVED:
        return []
    entities = list(notice.entities.all())
    created = []
    eligible_search_ids = set()
    searches = SavedSearch.objects.filter(is_active=True).prefetch_related("criteria").order_by("id")
    for saved_search in searches:
        criteria = list(saved_search.criteria.all())
        if not criteria:
            continue
        matched = [c for c in criteria if _criterion_matches(c, entities)]
        eligible = bool(matched) if saved_search.match_mode == SavedSearch.MatchMode.ANY else len(matched) == len(criteria)
        if not eligible:
            continue
        eligible_search_ids.add(saved_search.id)
        match, was_created = SavedSearchMatch.objects.get_or_create(
            saved_search=saved_search,
            notice=notice,
            defaults={"matched_criteria": [c.id for c in matched]},
        )
        if was_created:
            created.append(match)
        else:
            match.matched_criteria = [c.id for c in matched]
            match.matched_at = timezone.now()
            match.save(update_fields=["matched_criteria", "matched_at"])
    stale_matches = SavedSearchMatch.objects.filter(notice=notice)
    if eligible_search_ids:
        stale_matches = stale_matches.exclude(saved_search_id__in=eligible_search_ids)
    stale_matches.delete()
    return created


def refresh_saved_search(search_id):
    """Re-evaluate approved notices after a customer changes criteria or reactivates a search."""
    search = SavedSearch.objects.get(pk=search_id)
    if not search.is_active:
        SavedSearchMatch.objects.filter(saved_search=search).delete()
        return 0
    from notifications.services import queue_approved_notice_notifications
    count = 0
    notice_ids = Notice.objects.filter(status=Notice.Status.APPROVED).values_list("id", flat=True)
    for notice_id in notice_ids.iterator():
        match_approved_notice(notice_id)
        if SavedSearchMatch.objects.filter(saved_search=search, notice_id=notice_id).exists():
            count += 1
            queue_approved_notice_notifications(notice_id)
    return count
