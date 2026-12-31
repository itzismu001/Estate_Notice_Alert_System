"""Pure tests of the advisory rules, without OCR engines or database writes."""

from unittest import TestCase
from unittest.mock import patch

from notices.services.ocr_recommendation import MAX_PAGE_TEXT, recommend_secondary_ocr


class OCRRecommendationTests(TestCase):
    def assess(self, page_text="Khata No. 69ACC", confidence="HIGH", identifiers=None):
        if identifiers is None:
            identifiers = [{"value": "Khata No. 69ACC", "confidence": confidence}]
        return recommend_secondary_ocr(page_text=page_text, identifiers=identifiers)

    def test_low_medium_or_unknown_confidence_recommends(self):
        for confidence in ("LOW", "MEDIUM", "", None, "UNKNOWN"):
            with self.subTest(confidence=confidence):
                result = self.assess(confidence=confidence)
                self.assertTrue(result["recommended"])
                self.assertEqual(result["uncertain_identifier_count"], 1)
                self.assertIn("UNCERTAIN_IDENTIFIER_CONFIDENCE", result["reason_codes"])

    def test_no_stored_identifiers_recommends(self):
        result = self.assess(identifiers=[])
        self.assertIn("NO_STORED_IDENTIFIERS", result["reason_codes"])

    def test_empty_stored_value_not_treated_as_good(self):
        result = self.assess(identifiers=[{"value": " ", "confidence": "HIGH"}])
        self.assertIn("EMPTY_STORED_IDENTIFIER", result["reason_codes"])
        self.assertEqual(result["stored_identifier_count"], 0)

    def test_malformed_kannada_primary_reading_even_after_manual_correction(self):
        result = self.assess(page_text="ಖಾತಾ ಸಂಖ್ಯೆ: 69%00, PID No. 2721170033")
        self.assertTrue(result["recommended"])
        self.assertIn("INVALID_SUBJECT_IDENTIFIER", result["reason_codes"])

    def test_mixed_script_corruption(self):
        result = self.assess(page_text="ಖಾತಾ ಸಂಖ್ಯೆ: 69ಸ00")
        self.assertIn("INVALID_SUBJECT_IDENTIFIER", result["reason_codes"])

    def test_valid_alphanumeric_suffix_is_not_itself_an_error(self):
        result = self.assess(page_text="ಖಾತಾ ಸಂಖ್ಯೆ: 69ACC")
        self.assertFalse(result["recommended"])
        self.assertEqual(result["reason_codes"], [])

    def test_missing_text_recommends(self):
        for value in ("", None, "   "):
            self.assertIn("PAGE_TEXT_UNAVAILABLE", self.assess(page_text=value)["reason_codes"])

    @patch("notices.services.ocr_recommendation.parse_kannada_identifiers")
    def test_oversized_page_is_not_parsed(self, parser):
        result = self.assess(page_text="ಖ" * (MAX_PAGE_TEXT + 1))
        self.assertIn("PAGE_TEXT_LIMIT", result["reason_codes"])
        parser.assert_not_called()

    def test_no_trigger_is_not_verification_or_alert_authorization(self):
        result = self.assess()
        self.assertFalse(result["recommended"])
        self.assertFalse(result["verified"])
        self.assertTrue(result["read_only"])
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automatic_alert_allowed"])

    def test_boundary_damage_is_advisory_only(self):
        result = self.assess(page_text="ಖಾತಾ ಸಂಖ್ಯೆ: 69ACC\nಚಕ್ಕುಬಂದಿ: ಖಾತಾ ಸಂಖ್ಯೆ: 69%00")
        self.assertIn("INVALID_BOUNDARY_IDENTIFIER", result["reason_codes"])
        self.assertFalse(result["automatic_alert_allowed"])
