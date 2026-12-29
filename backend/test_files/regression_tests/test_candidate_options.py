"""Synthetic, source-independent regression tests for candidate selection."""
import unittest

from notices.services.candidate_options import candidate_options


NUMBERS = ["22", "23", "24", "25", "26", "73", "75"]


def result_for(kind):
    survey = kind == "survey"
    numbers = NUMBERS[:] if survey else ["512"]
    field = "survey_numbers" if survey else "site_numbers"
    group = {
        "village": "Channapura", "survey_numbers": numbers[:],
        "source_evidence": ["Survey numbers in Channapura: " + ", ".join(numbers)],
        "verified": False, "requires_review": True,
        "approved_for_search": False, "eligible_for_alert": False,
    }
    return {
        "retain_candidate": True, "decision": "ACCEPT",
        "verified": False, "requires_review": True, "eligible_for_alert": False,
        "raw_text": "Synthetic public notice.",
        "fields": {field: numbers[:], "blocked_identifier_fields": [field] if survey else []},
        "ocr_validation": {"validations": {field: {
            "status": "MULTIPLE_CANDIDATES" if survey else "CONSISTENT_UNVERIFIED",
            "source_a_candidates": numbers[:], "source_b_candidates": numbers[:],
            "all_candidates": numbers[:], "selected_value": None if survey else "512",
            "verified": False, "requires_review": True, "invalid_candidates": [],
            "source_a_invalid_evidence": [], "source_b_invalid_evidence": [],
        }}},
        "location_validation": {
            "secondary_available": True,
            "primary_result": {"survey_location_groups": [group]} if survey else {},
            "secondary_result": {},
            "validations": {"village": {
                "status": "CONSISTENT_UNVERIFIED",
                "original_source_a_candidates": ["Channapura"],
                "original_source_b_candidates": ["Channapura"],
            }},
        },
        "primary_result": {"fields": {
            "subject_text": "Subject site 512.",
            "non_subject_identifiers": {"flat_numbers": ["0-2"]},
        }},
        "party_validation": {}, "measurement_validation": {}, "deadline_validation": {},
    }


def entity(kind, value, confidence="LOW"):
    return {"id": 1, "entity_type": kind, "value": value, "confidence": confidence}


class CandidateOptionsTests(unittest.TestCase):
    def test_group_is_individually_selectable(self):
        options = candidate_options(result_for("survey"), [])
        self.assertEqual([row["value"] for row in options], NUMBERS)
        self.assertTrue(all(row["allow_add"] for row in options))

    def test_disagreement_is_blocked(self):
        result = result_for("survey")
        result["ocr_validation"]["validations"]["survey_numbers"]["source_b_candidates"] = ["22"]
        self.assertEqual(candidate_options(result, []), [])

    def test_multiple_groups_are_blocked(self):
        result = result_for("survey")
        groups = result["location_validation"]["primary_result"]["survey_location_groups"]
        groups.append(dict(groups[0], village="Other"))
        self.assertEqual(candidate_options(result, []), [])

    def test_village_disagreement_is_blocked(self):
        result = result_for("survey")
        result["location_validation"]["validations"]["village"]["original_source_b_candidates"] = ["Other"]
        self.assertEqual(candidate_options(result, []), [])

    def test_review_only_is_blocked(self):
        result = result_for("site")
        result["decision"] = "REVIEW"
        self.assertEqual(candidate_options(result, []), [])

    def test_group_does_not_duplicate(self):
        self.assertEqual(
            [row["value"] for row in candidate_options(result_for("survey"), [entity("SURVEY_NUMBER", "22")])],
            NUMBERS[1:],
        )

    def test_unrelated_existing_survey_is_blocked(self):
        self.assertEqual(candidate_options(result_for("survey"), [entity("SURVEY_NUMBER", "999")]), [])

    def test_site_requires_explicit_replacement(self):
        options = candidate_options(result_for("site"), [entity("PROPERTY_NUMBER", "Flat No. 0-2")])
        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]["value"], "Site No. 512")
        self.assertEqual(options[0]["replacement_ids"], [1])
        self.assertFalse(options[0]["allow_add"])

    def test_existing_site_does_not_duplicate(self):
        self.assertEqual(candidate_options(result_for("site"), [entity("PROPERTY_NUMBER", "Site No. 512")]), [])

    def test_unrelated_or_high_confidence_property_is_blocked(self):
        for row in [entity("PROPERTY_NUMBER", "Other"), entity("PROPERTY_NUMBER", "Flat No. 0-2", "HIGH")]:
            self.assertEqual(candidate_options(result_for("site"), [row]), [])

    def test_site_can_be_added_without_existing_entity(self):
        self.assertTrue(candidate_options(result_for("site"), [])[0]["allow_add"])

    def test_invalid_identifier_is_blocked(self):
        result = result_for("site")
        result["ocr_validation"]["validations"]["site_numbers"]["source_a_invalid_evidence"] = ["invalid"]
        self.assertEqual(candidate_options(result, []), [])
