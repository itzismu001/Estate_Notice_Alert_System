from copy import deepcopy

from django.test import SimpleTestCase

from notices.services.notification_match_policy import (
    evaluate_notification_match,
)


class NotificationMatchPolicyTests(SimpleTestCase):

    def setUp(self):

        self.match = {
            "match_mode": "ALL",
            "criteria_count": 2,
            "matched_count": 2,
            "property_identity_verified": False,
            "requires_property_verification": True,
            "matched_criteria": [
                {
                    "criterion_index": 0,
                    "field_type": "PROPERTY_NUMBER",
                    "match_type": "EXACT",
                    "search_value": "Site 125",
                    "entities": [
                        {
                            "entity_id": 1,
                            "entity_type": "PROPERTY_NUMBER",
                            "value": "Site No. ೧೨೫",
                        }
                    ],
                },
                {
                    "criterion_index": 1,
                    "field_type": "LOCATION",
                    "match_type": "EXACT",
                    "search_value": "Village: Ramanagara",
                    "entities": [
                        {
                            "entity_id": 2,
                            "entity_type": "LOCATION",
                            "value": "Village: Ramanagara",
                        }
                    ],
                },
            ],
        }

    def evaluate(self):

        return evaluate_notification_match(
            self.match
        )

    def test_exact_identifier_and_location(self):

        result = self.evaluate()

        self.assertTrue(
            result["eligible_for_notification_review"]
        )

        self.assertFalse(result["eligible_for_alert"])

    def test_verified_canonical_evidence_is_alert_eligible(self):
        self.match["property_identity_verified"] = True
        self.match["verification_evidence"] = deepcopy(
            self.match["matched_criteria"]
        )

        result = self.evaluate()

        self.assertTrue(result["eligible_for_notification_review"])
        self.assertTrue(result["property_identity_verified"])
        self.assertTrue(result["eligible_for_alert"])

    def test_verified_evidence_must_match_current_match(self):
        self.match["property_identity_verified"] = True
        self.match["verification_evidence"] = deepcopy(
            self.match["matched_criteria"]
        )
        self.match["verification_evidence"][0]["search_value"] = "999/1"

        result = self.evaluate()

        self.assertFalse(result["eligible_for_alert"])
        self.assertEqual(result["reason"], "VERIFICATION_EVIDENCE_MISMATCH")

    def test_any_mode_blocked(self):

        self.match["match_mode"] = "ANY"

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_partial_identifier_blocked(self):

        self.match["matched_criteria"][0][
            "match_type"
        ] = "PARTIAL"

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_contains_location_blocked(self):

        self.match["matched_criteria"][1][
            "match_type"
        ] = "CONTAINS"

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_site_khata_conflict(self):

        self.match["matched_criteria"][0][
            "entities"
        ][0]["value"] = "Khata No. 125"

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_location_conflict(self):

        self.match["matched_criteria"][1][
            "entities"
        ][0]["value"] = "Village: Mysuru"

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_incomplete_match(self):

        self.match["matched_count"] = 1

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_missing_evidence(self):

        self.match["matched_criteria"][0][
            "entities"
        ] = []

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_duplicate_criterion_index(self):

        self.match["matched_criteria"][1][
            "criterion_index"
        ] = 0

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_owner_only_blocked(self):

        criterion = self.match["matched_criteria"][0]

        criterion["field_type"] = "OWNER"
        criterion["search_value"] = "Test Owner"

        criterion["entities"][0].update({
            "entity_type": "OWNER",
            "value": "Test Owner",
        })

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )

    def test_invalid_match(self):

        for value in (None, [], "", 123):

            with self.subTest(value=value):

                result = evaluate_notification_match(
                    value
                )

                self.assertFalse(
                    result["eligible_for_alert"]
                )

    def test_no_input_mutation(self):

        before = deepcopy(self.match)

        self.evaluate()

        self.assertEqual(self.match, before)

    def test_no_ownership_verification(self):

        result = self.evaluate()

        self.assertFalse(
            result["property_identity_verified"]
        )

        self.assertTrue(
            result["requires_property_verification"]
        )

    def test_identifier_without_location(self):

        self.match["matched_criteria"] = (
            self.match["matched_criteria"][:1]
        )

        self.match["matched_count"] = 1
        self.match["criteria_count"] = 1

        self.assertFalse(
            self.evaluate()["eligible_for_notification_review"]
        )
