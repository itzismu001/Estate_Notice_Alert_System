from django.contrib.auth.models import User
from django.test import TestCase

from notices.models import Notice, NoticeEntity

from searches.models import (
    SavedSearch,
    SavedSearchCriteria,
)

from notifications.models import NotificationLog

from notices.services.saved_search_matching import (
    build_saved_search_criteria,
    match_saved_search_to_notice,
    evaluate_saved_searches_for_notice,
)


class SavedSearchMatchingTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.user = User.objects.create_user(
            username="saved_search_customer"
        )

        cls.notice = Notice.objects.create(
            title="Test property notice",
            status=Notice.Status.APPROVED,
        )

        NoticeEntity.objects.bulk_create([
            NoticeEntity(
                notice=cls.notice,
                entity_type="PROPERTY_NUMBER",
                value="Site No. ೧೨೫",
            ),
            NoticeEntity(
                notice=cls.notice,
                entity_type="SURVEY_NUMBER",
                value="123/4",
            ),
            NoticeEntity(
                notice=cls.notice,
                entity_type="LOCATION",
                value="Village: Ramanagara",
            ),
            NoticeEntity(
                notice=cls.notice,
                entity_type="OWNER",
                value="Test Owner",
            ),
        ])

    def create_search(
        self,
        criteria,
        mode="ALL",
        active=True,
        user=None,
    ):

        saved = SavedSearch.objects.create(
            user=user or self.user,
            name="Test saved search",
            match_mode=mode,
            is_active=active,
        )

        SavedSearchCriteria.objects.bulk_create([
            SavedSearchCriteria(
                saved_search=saved,
                field_type=field,
                search_value=value,
                match_type=match_type,
            )
            for field, value, match_type in criteria
        ])

        return saved

    def site_search(self, **kwargs):

        return self.create_search([
            ("PROPERTY_NUMBER", "Site 125", "EXACT")
        ], **kwargs)

    def evaluate(self, saved):

        return match_saved_search_to_notice(
            saved,
            self.notice,
        )

    def report(self):

        return evaluate_saved_searches_for_notice(
            notice_id=self.notice.pk
        )

    def test_exact_site_match(self):

        result = self.evaluate(self.site_search())

        self.assertIsNotNone(result)

        self.assertEqual(result["matched_count"], 1)

    def test_khata_not_site(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Khata 125", "EXACT")
        ])

        self.assertIsNone(self.evaluate(saved))

    def test_leading_zero_preserved(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Site 00125", "EXACT")
        ])

        self.assertIsNone(self.evaluate(saved))

    def test_survey_prefix_normalization(self):

        saved = self.create_search([
            ("SURVEY_NUMBER", "Survey No. 123/4", "EXACT")
        ])

        self.assertIsNotNone(self.evaluate(saved))

    def test_contains_location(self):

        saved = self.create_search([
            ("LOCATION", "Ramanagara", "CONTAINS")
        ])

        self.assertIsNotNone(self.evaluate(saved))

    def test_partial_owner(self):

        saved = self.create_search([
            ("OWNER", "Test", "PARTIAL")
        ])

        self.assertIsNotNone(self.evaluate(saved))

    def test_all_criteria_match(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Site 125", "EXACT"),
            ("LOCATION", "Ramanagara", "CONTAINS"),
        ])

        result = self.evaluate(saved)

        self.assertEqual(result["matched_count"], 2)

    def test_all_requires_every_criterion(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Site 125", "EXACT"),
            ("LOCATION", "Mysuru", "CONTAINS"),
        ])

        self.assertIsNone(self.evaluate(saved))

    def test_any_requires_one_match(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Site 125", "EXACT"),
            ("LOCATION", "Mysuru", "CONTAINS"),
        ], mode="ANY")

        result = self.evaluate(saved)

        self.assertEqual(result["matched_count"], 1)
        self.assertEqual(result["criteria_count"], 2)

    def test_any_without_matches(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Site 999", "EXACT"),
            ("LOCATION", "Mysuru", "CONTAINS"),
        ], mode="ANY")

        self.assertIsNone(self.evaluate(saved))

    def test_inactive_search(self):

        saved = self.site_search(active=False)

        self.assertIsNone(self.evaluate(saved))
        self.assertEqual(
            self.report()["evaluated_count"], 0
        )

    def test_inactive_user(self):

        user = User.objects.create_user(
            username="inactive_customer",
            is_active=False,
        )

        saved = self.site_search(user=user)

        self.assertIsNone(self.evaluate(saved))
        self.assertEqual(
            self.report()["evaluated_count"], 0
        )

    def test_pending_notice(self):

        self.notice.status = Notice.Status.NEEDS_REVIEW
        self.notice.save(update_fields=["status"])

        saved = self.site_search()

        self.assertIsNone(self.evaluate(saved))
        self.assertEqual(
            self.report()["evaluated_count"], 0
        )

    def test_rejected_notice(self):

        self.notice.status = Notice.Status.REJECTED
        self.notice.save(update_fields=["status"])

        saved = self.site_search()

        self.assertIsNone(self.evaluate(saved))
        self.assertEqual(
            self.report()["evaluated_count"], 0
        )

    def test_empty_criteria(self):

        saved = self.create_search([])

        with self.assertRaises(ValueError):
            build_saved_search_criteria(saved)

    def test_invalid_field(self):

        saved = self.create_search([
            ("INVALID_FIELD", "125", "EXACT")
        ])

        with self.assertRaises(ValueError):
            self.evaluate(saved)

    def test_invalid_match_mode(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", "Site 125", "EXACT")
        ], mode="INVALID")

        with self.assertRaises(ValueError):
            self.evaluate(saved)

    def test_excessive_criteria(self):

        saved = self.create_search([
            ("PROPERTY_NUMBER", f"Site {i}", "EXACT")
            for i in range(21)
        ])

        with self.assertRaises(ValueError):
            self.evaluate(saved)

    def test_invalid_search_does_not_block_others(self):

        self.create_search([])
        self.site_search()

        report = self.report()

        self.assertEqual(report["evaluated_count"], 2)
        self.assertEqual(report["invalid_count"], 1)
        self.assertEqual(report["matched_count"], 1)

    def test_matching_evidence_preserved(self):

        result = self.evaluate(self.site_search())

        entity = result["matched_criteria"][0]["entities"][0]

        self.assertEqual(
            entity["value"],
            "Site No. ೧೨೫",
        )

        self.assertIn("entity_id", entity)

    def test_safety_flags(self):

        result = self.evaluate(self.site_search())

        self.assertTrue(
            result["requires_property_verification"]
        )

        self.assertFalse(
            result["property_identity_verified"]
        )

        self.assertFalse(
            result["notification_eligibility_evaluated"]
        )

        self.assertFalse(
            result["eligible_for_alert"]
        )

    def test_repeat_evaluation_read_only(self):

        self.site_search()

        before = NotificationLog.objects.count()

        first = self.report()
        second = self.report()

        self.assertEqual(first, second)

        self.assertEqual(
            NotificationLog.objects.count(),
            before,
        )

    def test_multiple_saved_searches(self):

        first = self.site_search()
        second = self.site_search()

        report = self.report()

        self.assertEqual(report["matched_count"], 2)

        self.assertEqual(
            {
                match["saved_search_id"]
                for match in report["matches"]
            },
            {first.pk, second.pk},
        )
