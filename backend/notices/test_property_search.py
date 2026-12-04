from django.test import TestCase, SimpleTestCase

from notices.models import Notice, NoticeEntity

from notices.services.property_search import (
    SearchCriterion,
    match_entity_value,
    match_notice,
    search_notices,
)


class PropertyValueMatchingTests(SimpleTestCase):

    def test_exact_identifier(self):
        self.assertTrue(match_entity_value(
            field_type="SURVEY_NUMBER",
            stored_value="123/4",
            search_value="123/4",
        ))

    def test_identifier_false_positive(self):
        self.assertFalse(match_entity_value(
            field_type="SURVEY_NUMBER",
            stored_value="123/40",
            search_value="123/4",
        ))

    def test_kannada_identifier(self):
        self.assertTrue(match_entity_value(
            field_type="SURVEY_NUMBER",
            stored_value="123/4",
            search_value="೧೨೩/೪",
        ))

    def test_whitespace_normalization(self):
        self.assertTrue(match_entity_value(
            field_type="SURVEY_NUMBER",
            stored_value="123 / 4",
            search_value="123/4",
        ))

    def test_contains_location(self):
        self.assertTrue(match_entity_value(
            field_type="LOCATION",
            stored_value="Village: Ramanagara",
            search_value="ramanagara",
            match_type="CONTAINS",
        ))

    def test_partial_identifier(self):
        self.assertTrue(match_entity_value(
            field_type="SURVEY_NUMBER",
            stored_value="123/40",
            search_value="123/4",
            match_type="PARTIAL",
        ))

    def test_exact_location(self):
        self.assertFalse(match_entity_value(
            field_type="LOCATION",
            stored_value="District: Bengaluru Rural",
            search_value="District: Bengaluru",
        ))

    def test_invalid_field(self):
        with self.assertRaises(ValueError):
            SearchCriterion("INVALID", "123")

    def test_invalid_match_type(self):
        with self.assertRaises(ValueError):
            SearchCriterion(
                "SURVEY_NUMBER", "123", "INVALID"
            )

    def test_empty_search(self):
        with self.assertRaises(ValueError):
            SearchCriterion("SURVEY_NUMBER", "   ")

    def test_excessive_search_length(self):
        with self.assertRaises(ValueError):
            SearchCriterion("OWNER", "a" * 501)


class PropertySearchDatabaseTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        def create_notice(title, status, survey, village):

            notice = Notice.objects.create(
                title=title,
                notice_type="PUBLIC_NOTICE",
                status=status,
            )

            NoticeEntity.objects.create(
                notice=notice,
                entity_type="SURVEY_NUMBER",
                value=survey,
                confidence="LOW",
                source_text=f"Survey No. {survey}",
            )

            NoticeEntity.objects.create(
                notice=notice,
                entity_type="LOCATION",
                value=f"Village: {village}",
                confidence="LOW",
                source_text=f"Village: {village}",
            )

            return notice

        cls.approved = create_notice(
            "Approved matching notice",
            "APPROVED",
            "123/4",
            "Ramanagara",
        )

        cls.other_survey = create_notice(
            "Different survey",
            "APPROVED",
            "123/40",
            "Ramanagara",
        )

        cls.other_location = create_notice(
            "Different location",
            "APPROVED",
            "123/4",
            "Devanahalli",
        )

        cls.unreviewed = create_notice(
            "Unreviewed notice",
            "NEEDS_REVIEW",
            "123/4",
            "Ramanagara",
        )

        cls.rejected = create_notice(
            "Rejected notice",
            "REJECTED",
            "123/4",
            "Ramanagara",
        )

    def test_exact_search(self):

        results = search_notices([
            SearchCriterion("SURVEY_NUMBER", "123/4")
        ])

        self.assertEqual(
            {item["notice_id"] for item in results},
            {self.approved.id, self.other_location.id},
        )

    def test_all_criteria(self):

        results = search_notices([
            SearchCriterion("SURVEY_NUMBER", "123/4"),
            SearchCriterion(
                "LOCATION", "Village: Ramanagara"
            ),
        ])

        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["notice_id"],
            self.approved.id,
        )

    def test_any_criteria(self):

        results = search_notices(
            [
                SearchCriterion("SURVEY_NUMBER", "123/4"),
                SearchCriterion(
                    "LOCATION", "Village: Ramanagara"
                ),
            ],
            match_mode="ANY",
        )

        self.assertEqual(len(results), 3)

    def test_unreviewed_notice_excluded(self):

        result = match_notice(
            self.unreviewed,
            [SearchCriterion("SURVEY_NUMBER", "123/4")],
        )

        self.assertIsNone(result)

    def test_rejected_notice_excluded(self):

        result = match_notice(
            self.rejected,
            [SearchCriterion("SURVEY_NUMBER", "123/4")],
        )

        self.assertIsNone(result)

    def test_empty_criteria_rejected(self):

        with self.assertRaises(ValueError):
            search_notices([])

    def test_invalid_mode_rejected(self):

        with self.assertRaises(ValueError):
            search_notices(
                [SearchCriterion("SURVEY_NUMBER", "123/4")],
                match_mode="INVALID",
            )

    def test_no_results(self):

        results = search_notices([
            SearchCriterion("SURVEY_NUMBER", "999/99")
        ])

        self.assertEqual(results, [])

    def test_matching_evidence(self):

        result = match_notice(
            self.approved,
            [SearchCriterion("SURVEY_NUMBER", "123/4")],
        )

        self.assertEqual(result["matched_count"], 1)

        self.assertEqual(
            result["matched_criteria"][0]["entities"][0]["value"],
            "123/4",
        )

    def test_property_verification_required(self):

        result = match_notice(
            self.approved,
            [SearchCriterion("SURVEY_NUMBER", "123/4")],
        )

        self.assertTrue(
            result["requires_property_verification"]
        )

    def test_notice_category_filter(self):

        results = search_notices(
            [SearchCriterion("SURVEY_NUMBER", "123/4")],
            notice_type="NON_EXISTENT_CATEGORY",
        )

        self.assertEqual(results, [])

    def test_relevance_order(self):

        results = search_notices(
            [
                SearchCriterion("SURVEY_NUMBER", "123/4"),
                SearchCriterion(
                    "LOCATION", "Village: Ramanagara"
                ),
            ],
            match_mode="ANY",
        )

        self.assertEqual(
            results[0]["notice_id"],
            self.approved.id,
        )

        self.assertEqual(results[0]["matched_count"], 2)

    def test_duplicate_results_prevented(self):

        NoticeEntity.objects.create(
            notice=self.approved,
            entity_type="SURVEY_NUMBER",
            value="123/4",
        )

        results = search_notices([
            SearchCriterion("SURVEY_NUMBER", "123/4")
        ])

        ids = [item["notice_id"] for item in results]

        self.assertEqual(len(ids), len(set(ids)))

    def test_too_many_criteria(self):

        criteria = [
            SearchCriterion("SURVEY_NUMBER", str(i))
            for i in range(21)
        ]

        with self.assertRaises(ValueError):
            search_notices(criteria)
