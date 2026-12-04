from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from notices.models import Notice, NoticeEntity
from searches.models import SavedSearch, SavedSearchCriteria, SavedSearchMatch
from searches.services import match_approved_notice


class SavedSearchMatchingTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="match-owner", password="secret")
        self.other = User.objects.create_user(username="match-other", password="secret")
        self.notice = Notice.objects.create(title="Approved", status=Notice.Status.APPROVED)
        self.entity = NoticeEntity.objects.create(
            notice=self.notice, entity_type=NoticeEntity.EntityType.SURVEY_NUMBER,
            value="Survey 42/7", confidence=Notice.Confidence.HIGH,
        )

    def add_search(self, user, *, active=True, mode=SavedSearch.MatchMode.ALL, value="42/7"):
        search = SavedSearch.objects.create(user=user, name="Survey", is_active=active, match_mode=mode)
        SavedSearchCriteria.objects.create(saved_search=search, field_type=SavedSearchCriteria.FieldType.SURVEY_NUMBER, search_value=value)
        return search

    def test_approved_notice_matches_active_customer_search(self):
        search = self.add_search(self.owner)
        matches = match_approved_notice(self.notice.id)
        self.assertEqual([m.saved_search_id for m in matches], [search.id])

    def test_inactive_search_is_ignored(self):
        self.add_search(self.owner, active=False)
        self.assertEqual(match_approved_notice(self.notice.id), [])

    def test_unapproved_notice_is_ignored(self):
        self.notice.status = Notice.Status.NEEDS_REVIEW
        self.notice.save(update_fields=["status"])
        self.add_search(self.owner)
        self.assertEqual(match_approved_notice(self.notice.id), [])

    def test_duplicate_match_records_are_prevented(self):
        self.add_search(self.owner)
        match_approved_notice(self.notice.id)
        match_approved_notice(self.notice.id)
        self.assertEqual(SavedSearchMatch.objects.count(), 1)

    def test_all_and_any_criteria_modes(self):
        all_search = self.add_search(self.owner, value="42/7")
        SavedSearchCriteria.objects.create(saved_search=all_search, field_type=SavedSearchCriteria.FieldType.OWNER, search_value="No owner")
        any_search = self.add_search(self.other, mode=SavedSearch.MatchMode.ANY)
        matches = match_approved_notice(self.notice.id)
        self.assertEqual({m.saved_search_id for m in matches}, {any_search.id})

    def test_match_api_is_customer_isolated(self):
        self.add_search(self.owner)
        self.add_search(self.other)
        match_approved_notice(self.notice.id)
        client = APIClient()
        client.force_authenticate(self.owner)
        response = client.get("/api/v1/saved-search-matches/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"] if isinstance(response.data, dict) else response.data), 1)

    def test_search_api_requires_authentication(self):
        response = APIClient().get("/api/v1/saved-searches/")
        self.assertIn(response.status_code, (401, 403))

    def test_creating_criteria_backfills_approved_notice_matches(self):
        search = SavedSearch.objects.create(user=self.owner, name="Backfill")
        client = APIClient()
        client.force_authenticate(self.owner)
        response = client.post("/api/v1/saved-search-criteria/", {
            "saved_search": search.id,
            "field_type": "SURVEY_NUMBER",
            "match_type": "CONTAINS",
            "search_value": "42/7",
        }, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(SavedSearchMatch.objects.filter(saved_search=search, notice=self.notice).exists())
