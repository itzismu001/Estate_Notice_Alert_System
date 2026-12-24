from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from matching.services.schedule_matching import (
    evaluate_property_schedules,
)


class ScheduleMatchingTests(SimpleTestCase):

    def setUp(self):

        self.property = SimpleNamespace(pk=1)

        self.entities = [
            SimpleNamespace(
                pk=index,
                notice_id=100,
                entity_type=entity_type,
                value=value,
                source_text=value,
                confidence="HIGH",
            )
            for index, entity_type, value in [
                (1, "SURVEY_NUMBER", "24/2"),
                (2, "LOCATION", "Village: Yelahanka"),
                (3, "SURVEY_NUMBER", "55/3"),
                (4, "LOCATION", "Village: Mallathahalli"),
            ]
        ]

        self.notice = SimpleNamespace(
            pk=100,
            status="APPROVED",
            entities=SimpleNamespace(
                all=lambda: self.entities
            ),
        )

        self.links = [
            (1, "A"),
            (2, "A"),
            (3, "B"),
            (4, "B"),
        ]

    def evaluate(self, links):

        return evaluate_property_schedules(
            registered_property=self.property,
            notice=self.notice,
            verified_associations=links,
        )

    def test_missing_association(self):

        result = self.evaluate([])

        self.assertEqual(
            result["status"],
            "ASSOCIATION_REQUIRED",
        )

        self.assertTrue(result["requires_review"])
        self.assertFalse(result["automatic_alert_allowed"])

    def test_partial_association(self):

        result = self.evaluate([(1, "A")])

        self.assertEqual(result["schedules"], [])
        self.assertTrue(result["requires_review"])

    def test_duplicate_assignment(self):

        result = self.evaluate(
            self.links + [(1, "B")]
        )

        self.assertEqual(
            result["status"],
            "ASSOCIATION_REQUIRED",
        )

    def test_unknown_entity(self):

        result = self.evaluate(
            self.links + [(999, "C")]
        )

        self.assertEqual(
            result["status"],
            "ASSOCIATION_REQUIRED",
        )

    def test_empty_notice(self):

        self.entities.clear()

        result = self.evaluate([])

        self.assertEqual(
            result["status"],
            "ASSOCIATION_REQUIRED",
        )

    @patch(
        "matching.services.schedule_matching.calculate_match_score"
    )
    @patch(
        "matching.services.schedule_matching.compare_property_to_candidates"
    )
    def test_independent_schedule_evaluation(
        self,
        compare,
        score,
    ):

        compare.return_value = {
            "decision": "NO_MATCH",
            "requires_review": False,
        }

        score.return_value = {
            "match_score": 0,
            "requires_review": False,
        }

        result = self.evaluate(self.links)

        self.assertEqual(result["status"], "EVALUATED")
        self.assertEqual(result["schedule_count"], 2)
        self.assertEqual(compare.call_count, 2)
        self.assertEqual(score.call_count, 2)

        first = compare.call_args_list[0].args[1]
        second = compare.call_args_list[1].args[1]

        self.assertEqual(
            first["identifiers"][0]["normalized_value"],
            "24/2",
        )

        self.assertEqual(
            first["locations"]["village"][0]["original_value"],
            "Yelahanka",
        )

        self.assertEqual(
            second["identifiers"][0]["normalized_value"],
            "55/3",
        )

        self.assertEqual(
            second["locations"]["village"][0]["original_value"],
            "Mallathahalli",
        )

        self.assertEqual(
            result["schedules"][0]["entity_ids"],
            [1, 2],
        )

        self.assertEqual(
            result["schedules"][1]["entity_ids"],
            [3, 4],
        )

        self.assertFalse(result["automatic_alert_allowed"])
