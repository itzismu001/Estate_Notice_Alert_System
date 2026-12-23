from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from notices.models import Notice

from monitoring.services.matching_evaluation import (
    evaluate_property_notice,
)


class MatchingEvaluationTests(SimpleTestCase):

    def setUp(self):
        self.property = Mock(pk=10)
        self.notice = Mock(
            pk=20,
            status=Notice.Status.APPROVED,
        )

    @patch("monitoring.services.matching_evaluation.calculate_match_score")
    @patch("monitoring.services.matching_evaluation.compare_property_to_candidates")
    @patch("monitoring.services.matching_evaluation.convert_notice_entities")
    def test_reuses_matching_services(
        self, adapter, comparator, scorer
    ):
        adapter.return_value = {
            "identifiers": [],
            "locations": [],
        }

        comparator.return_value = {
            "decision": "STRONG",
        }

        scorer.return_value = {
            "match_score": 85,
            "priority": "HIGH_PRIORITY_REVIEW",
        }

        result = evaluate_property_notice(
            self.property, self.notice
        )

        adapter.assert_called_once_with(self.notice)

        comparator.assert_called_once_with(
            self.property,
            adapter.return_value,
        )

        scorer.assert_called_once_with(
            comparator.return_value
        )

        self.assertEqual(result["decision"], "STRONG")
        self.assertEqual(result["match_score"], 85)
        self.assertEqual(result["property_id"], 10)
        self.assertEqual(result["notice_id"], 20)
        self.assertFalse(result["automatic_alert_allowed"])

        self.assertEqual(
            result["comparison"],
            comparator.return_value,
        )

        self.assertEqual(
            result["scoring"],
            scorer.return_value,
        )

    @patch("monitoring.services.matching_evaluation.convert_notice_entities")
    def test_rejected_notice_excluded(self, adapter):

        self.notice.status = Notice.Status.REJECTED

        with self.assertRaises(ValueError):
            evaluate_property_notice(
                self.property, self.notice
            )

        adapter.assert_not_called()

    @patch("monitoring.services.matching_evaluation.convert_notice_entities")
    def test_algorithm_failure_propagates(self, adapter):

        adapter.side_effect = RuntimeError(
            "Matching service failure"
        )

        with self.assertRaises(RuntimeError):
            evaluate_property_notice(
                self.property, self.notice
            )

    @patch("monitoring.services.matching_evaluation.calculate_match_score")
    @patch("monitoring.services.matching_evaluation.compare_property_to_candidates")
    @patch("monitoring.services.matching_evaluation.convert_notice_entities")
    def test_automatic_alert_always_disabled(
        self, adapter, comparator, scorer
    ):
        adapter.return_value = {}

        comparator.return_value = {
            "decision": "STRONG",
            "automatic_alert_allowed": True,
        }

        scorer.return_value = {
            "match_score": 100,
            "priority": "HIGH_PRIORITY_REVIEW",
            "automatic_alert_allowed": True,
        }

        result = evaluate_property_notice(
            self.property, self.notice
        )

        self.assertFalse(
            result["automatic_alert_allowed"]
        )
