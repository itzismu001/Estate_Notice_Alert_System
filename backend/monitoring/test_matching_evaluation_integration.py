from django.test import TestCase
from monitoring import test_matching_contract

from monitoring.services.matching_evaluation import (
    evaluate_property_notice,
)

from matching.models import (
    PropertyMatch,
    PropertyMatchEvidence,
)

from notices.models import Notice


class MatchingEvaluationIntegrationTests(TestCase):

    setUp = test_matching_contract.MatchingContractTests.setUp
    add_entity = test_matching_contract.MatchingContractTests.add_entity
    add_matching_locations = test_matching_contract.MatchingContractTests.add_matching_locations


    def test_evaluation_with_real_database_records(self):

        self.add_entity("SURVEY_NUMBER", "24/2")
        self.add_matching_locations()

        result = evaluate_property_notice(
            self.property,
            self.notice,
        )

        self.assertEqual(
            result["property_id"],
            self.property.id,
        )

        self.assertEqual(
            result["notice_id"],
            self.notice.id,
        )

        self.assertEqual(
            result["decision"], "STRONG"
        )

        self.assertGreaterEqual(
            result["match_score"], 70
        )

        self.assertFalse(
            result["automatic_alert_allowed"]
        )

    def test_multilingual_database_evaluation(self):

        self.add_entity(
            "SURVEY_NUMBER", "೨೪/೨"
        )

        self.add_matching_locations()

        result = evaluate_property_notice(
            self.property,
            self.notice,
        )

        self.assertEqual(
            result["decision"], "STRONG"
        )

    def test_evaluation_does_not_persist_matches(self):

        self.add_entity("SURVEY_NUMBER", "24/2")
        self.add_matching_locations()

        before_matches = PropertyMatch.objects.count()

        before_evidence = (
            PropertyMatchEvidence.objects.count()
        )

        evaluate_property_notice(
            self.property,
            self.notice,
        )

        self.assertEqual(
            PropertyMatch.objects.count(),
            before_matches,
        )

        self.assertEqual(
            PropertyMatchEvidence.objects.count(),
            before_evidence,
        )

    def test_repeated_evaluation_is_consistent(self):

        self.add_entity("SURVEY_NUMBER", "24/2")
        self.add_matching_locations()

        first = evaluate_property_notice(
            self.property,
            self.notice,
        )

        second = evaluate_property_notice(
            self.property,
            self.notice,
        )

        self.assertEqual(first, second)

    def test_rejected_database_notice(self):

        self.notice.status = Notice.Status.REJECTED
        self.notice.save()

        with self.assertRaises(ValueError):

            evaluate_property_notice(
                self.property,
                self.notice,
            )

    def test_pending_review_notice_can_be_evaluated(self):

        self.notice.status = Notice.Status.NEEDS_REVIEW
        self.notice.save()

        self.add_entity("SURVEY_NUMBER", "24/2")
        self.add_matching_locations()

        result = evaluate_property_notice(
            self.property,
            self.notice,
        )

        self.assertEqual(
            result["decision"], "STRONG"
        )

        self.assertFalse(
            result["automatic_alert_allowed"]
        )
