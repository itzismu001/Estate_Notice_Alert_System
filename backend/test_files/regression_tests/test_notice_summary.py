import unittest
from copy import deepcopy

from notices.services.notice_summary import build_notice_summary


def accepted(text, fields=None, location=None):
    return {
        "raw_text": text,
        "decision": "ACCEPT",
        "retain_candidate": True,
        "detection": {"decision": "ACCEPT"},
        "primary_result": {"fields": fields or {}},
        "fields": fields or {},
        "location_validation": location or {},
    }


def candidate(value, status="SECONDARY_NOT_AVAILABLE"):
    return {"status": status, "original_source_a_candidates": [value]}


def group(village, numbers):
    return {
        "village": village,
        "survey_numbers": numbers,
        "verified": False,
        "requires_review": True,
        "approved_for_search": False,
        "eligible_for_alert": False,
    }


WORKS = (
    "ಕರ್ನಾಟಕ ವಿದ್ಯುತ್ ಪ್ರಸರಣ ನಿಗಮ ನಿಯಮಿತ. ಯೋಜನೆ ರೂಪಿಸಿದೆ. "
    "ಪ್ರಸರಣ ಮಾರ್ಗ ನಿರ್ಮಿಸುವ ಕಾಮಗಾರಿ. ಸರ್ವೆ ನಂ.ಗಳು: ಚನ್ನಾಪುರ: 22, 23, 24. "
    "ಆಕ್ಷೇಪಣೆಗಳು ಇದ್ದಲ್ಲಿ ಅದನ್ನು ಈ ಪ್ರಕಟಣೆಯ ದಿನಾಂಕದಿಂದ 30 ದಿನಗಳೊಳಗಾಗಿ ಸಲ್ಲಿಸಿ."
)
GPA = (
    "ಜಿಪಿಎ ಹಿಂಪಡೆದು ರದ್ದುಗೊಳಿಸಿರುತ್ತಾರೆ. "
    "ವ್ಯವಹಾರ ಮಾಡಿಕೊಳ್ಳದಂತೆ ಎಚ್ಚರಿಕೆ ನೀಡಲಾಗಿದೆ.\n"
    "ಅನುಸೂಚಿ ಸ್ವತ್ತು\nನಿವೇಶ ಸಂಖ್ಯೆ 512, 221.85 ಚದರ ಮೀಟರ್."
)


class NoticeSummaryTests(unittest.TestCase):
    def test_works_candidates_and_objection_period(self):
        loc = {
            "validations": {
                "district": candidate("Hassan"),
                "taluk": candidate("Belur"),
                "village": candidate("Channapura"),
            },
            "primary_result": {
                "survey_location_groups": [group("Channapura", ["22", "23", "24"])]
            },
        }
        summary = build_notice_summary(accepted(WORKS, location=loc), WORKS)
        self.assertIn("electricity transmission project", summary)
        self.assertIn("KPTCL", summary)
        self.assertIn("District: Hassan", summary)
        self.assertIn("Taluk: Belur", summary)
        self.assertIn("Channapura): 22, 23, 24", summary)
        self.assertIn("30 days", summary)
        self.assertIn("OCR-derived draft", summary)

    def test_gpa_subject_not_party_or_boundary(self):
        fields = {
            "subject_text": "ನಿವೇಶ ಸಂಖ್ಯೆ 512",
            "site_numbers": ["512"],
            "property_area": "221.85",
            "property_area_unit": "square_metres",
            "non_subject_identifiers": {"flat_numbers": ["0-2"]},
            "boundary_identifiers": {"site_numbers": ["513", "511", "594"]},
        }
        loc = {"validations": {
            "taluk": candidate("Bengaluru South"),
            "layout": candidate("HSR"),
            "sector": candidate("2"),
        }}
        summary = build_notice_summary(accepted(GPA, fields, loc), GPA)
        self.assertIn("power of attorney has been revoked", summary)
        self.assertIn("candidate: 512", summary)
        self.assertIn("221.85 square metres", summary)
        self.assertIn("Sector: 2", summary)
        for value in ("0-2", "513", "511", "594"):
            self.assertNotIn(value, summary)

    def test_review_candidate_does_not_generate_summary(self):
        result = accepted(WORKS)
        result["decision"] = "REVIEW"
        result["detection"]["decision"] = "REVIEW"
        self.assertEqual(build_notice_summary(result, WORKS), "")

    def test_reject_does_not_generate_summary(self):
        result = accepted(WORKS)
        result["retain_candidate"] = False
        result["decision"] = "REJECT"
        self.assertEqual(build_notice_summary(result, WORKS), "")

    def test_different_raw_text_not_summarized(self):
        self.assertEqual(build_notice_summary(accepted(WORKS), GPA), "")

    def test_location_conflict_omitted(self):
        result = accepted(WORKS, location={"validations": {
            "village": candidate("Channapura", "CONFLICT"),
        }})
        self.assertNotIn("Channapura", build_notice_summary(result, WORKS))

    def test_survey_conflict_omitted(self):
        result = accepted(WORKS, location={"primary_result": {
            "survey_location_groups": [group("Channapura", ["22", "23"])]
        }})
        result["ocr_validation"] = {"conflicting_fields": ["survey_numbers"]}
        self.assertNotIn("survey group", build_notice_summary(result, WORKS))

    def test_group_assignment_conflict_omitted(self):
        result = accepted(WORKS, location={
            "primary_result": {"survey_location_groups": [group("Channapura", ["22", "23"])]},
            "secondary_result": {"survey_location_groups": [group("OtherVillage", ["22", "23"])]},
        })
        self.assertNotIn("survey group", build_notice_summary(result, WORKS))

    def test_invalid_site_and_blocked_area_not_displayed(self):
        fields = {
            "subject_text": "ನಿವೇಶ ಸಂಖ್ಯೆ 512",
            "site_numbers": ["512"],
            "invalid_subject_identifiers": [{"field": "site_numbers", "value": "512/"}],
            "property_area": "221.85",
            "property_area_unit": "square_metres",
            "blocked_identifier_fields": ["property_area"],
        }
        summary = build_notice_summary(accepted(GPA, fields), GPA)
        self.assertNotIn("candidate: 512", summary)
        self.assertNotIn("221.85", summary)

    def test_no_inference_of_deadline_from_arbitrary_days(self):
        text = "Public notice: the project took 30 days."
        self.assertEqual(build_notice_summary(accepted(text), text), "")

    def test_known_deadline_conflict_omitted(self):
        result = accepted(WORKS)
        result["deadline_validation"] = {"status": "CONFLICT"}
        self.assertNotIn("30 days", build_notice_summary(result, WORKS))

    def test_ambiguous_location_not_displayed(self):
        loc = {"validations": {"district": {
            "status": "SECONDARY_NOT_AVAILABLE",
            "original_source_a_candidates": ["Hassan", "Mandya"],
        }}}
        summary = build_notice_summary(accepted(WORKS, location=loc), WORKS)
        self.assertNotIn("District:", summary)

    def test_unscoped_legacy_fields_not_promoted(self):
        result = accepted("Public notice", {"site_numbers": ["512"]})
        self.assertEqual(build_notice_summary(result, "Public notice"), "")

    def test_summary_generation_does_not_mutate_evidence(self):
        result = accepted(WORKS, location={"primary_result": {
            "survey_location_groups": [group("Channapura", ["22", "23"])]
        }})
        before = deepcopy(result)
        build_notice_summary(result, WORKS)
        self.assertEqual(result, before)

    def test_unknown_no_evidence_empty(self):
        self.assertEqual(build_notice_summary(accepted("Public notice"), "Public notice"), "")

    def test_group_must_be_unverified_and_review_required(self):
        bad = group("Channapura", ["22", "23"])
        bad["approved_for_search"] = True
        result = accepted(WORKS, location={"primary_result": {
            "survey_location_groups": [bad]
        }})
        self.assertNotIn("survey group", build_notice_summary(result, WORKS))


if __name__ == "__main__":
    unittest.main()
