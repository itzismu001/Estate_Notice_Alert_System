import unittest

from notices.services.kannada_field_extractor import extract_kannada_fields
from notices.services.kannada_identifier_parser import parse_kannada_identifiers
from notices.services.ocr_validator import validate_extracted_fields


class KannadaNoticeSubjectScopeTests(unittest.TestCase):
    def test_grouped_whole_survey_numbers(self):
        text = (
            "ಹಾಸನ ಜಿಲ್ಲೆ, ಬೇಲೂರು ತಾಲ್ಲೂಕು. "
            "ಹಾದು ಹೋಗುವ ಪ್ರದೇಶಗಳು/ ಸರ್ವೆ ನಂ.ಗಳು: ಚನ್ನಾಪುರ: 22,\n"
            "23, 24, 25, 26, 73, 75. ಅಂದಾಜು ವೆಚ್ಚ: ರೂ. 1322.41 ಲಕ್ಷಗಳು. "
            "30 ದಿನಗಳೊಳಗಾಗಿ"
        )
        fields = extract_kannada_fields(text)
        expected = ["22", "23", "24", "25", "26", "73", "75"]
        self.assertEqual(fields["survey_numbers"], expected)
        self.assertEqual(fields["identifier_candidates"]["survey_numbers"], expected)
        self.assertIsNone(fields["survey_number"])
        self.assertEqual(fields["response_deadline"], "30")
        self.assertTrue(fields["requires_review"])
        self.assertFalse(fields["verified"])
        self.assertEqual(
            {entry["survey_group"] for entry in fields["identifier_evidence"]},
            {"ಚನ್ನಾಪುರ"},
        )

    def test_schedule_excludes_party_flat_and_keeps_boundaries(self):
        text = (
            "ಫ್ಲಾಟ್‌ ನಂ. 0-2, ಇಲ್ಲಿ ವಾಸವಾಗಿದ್ದು. "
            "ಅನುಸೂಚಿ ಸ್ವತ್ತು ಎಂದು ತಿಳಿಸಲಾಗಿದೆ.\n"
            "ಅನುಸೂಚಿ ಸ್ವತ್ತು\n"
            "ಸೆಕ್ಟರ್‌ 2 ರಲ್ಲಿರುವ ನಿವೇಶ ಸಂಖ್ಯೆ 512. "
            "ಒಟ್ಟು 221.85 ಚದರ ಮೀಟರ್‌ ಆಗಿದ್ದು, ಇದರ "
            "ಚಕ್ಕುಬಂದಿ: ಪೂರ್ವಕ್ಕೆ ನಿವೇತ ಸಂಖ್ಯೆ 513, ಪಶ್ಚಿಮಕ್ಕೆ "
            "ನಿವೇಶ ಸಂಖ್ಯೆ 511, ಉತ್ತರಕ್ಕೆ ನಿವೇಶ ಸಂಖ್ಯೆ 594."
        )
        fields = extract_kannada_fields(text)
        self.assertEqual(fields["site_numbers"], ["512"])
        self.assertEqual(fields["site_number"], "512")
        self.assertEqual(fields["flat_numbers"], [])
        self.assertIsNone(fields["flat_number"])
        self.assertEqual(fields["boundary_identifiers"]["site_numbers"], ["513", "511", "594"])
        self.assertEqual(fields["non_subject_identifiers"]["flat_numbers"], ["0-2"])
        self.assertEqual(fields["property_area"], "221.85")
        self.assertEqual(fields["property_area_unit"], "square_metres")
        self.assertFalse(fields["verified"])

    def test_inline_schedule_reference_does_not_remove_subject(self):
        parsed = parse_kannada_identifiers(
            "ಸರ್ವೆ ನಂ. 108/4 ಅನುಸೂಚಿ ಸ್ವತ್ತು ಎಂದು ತಿಳಿಸಲಾಗಿದೆ."
        )
        self.assertEqual(parsed["subject_identifiers"]["survey_numbers"], ["108/4"])

    def test_old_slash_list_is_preserved(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ. 108/4, 108/2 ಮತ್ತು 108/3.")
        self.assertEqual(fields["survey_numbers"], ["108/4", "108/2", "108/3"])

    def test_singular_label_does_not_expand_plain_numbers(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ. 22, 30 ದಿನಗಳು.")
        self.assertEqual(fields["survey_numbers"], ["22"])

    def test_plural_list_stops_at_decimal(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ.ಗಳು: 22, 23, 1322.41 ರೂ.")
        self.assertEqual(fields["survey_numbers"], ["22", "23"])

    def test_plural_list_stops_at_unlabelled_duration(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ.ಗಳು: 22, 23, 30 ದಿನಗಳು.")
        self.assertEqual(fields["survey_numbers"], ["22", "23"])

    def test_kannada_numerals_are_normalized(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ.ಗಳು: ೨೨, ೨೩ ಮತ್ತು ೨೪.")
        self.assertEqual(fields["survey_numbers"], ["22", "23", "24"])

    def test_incomplete_identifier_remains_invalid(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ. 108/")
        self.assertEqual(fields["survey_numbers"], [])
        self.assertTrue(fields["invalid_subject_identifiers"])

    def test_grouped_list_does_not_bypass_ocr_review(self):
        fields = extract_kannada_fields("ಸರ್ವೆ ನಂ.ಗಳು: ಚನ್ನಾಪುರ: 22, 23, 24.")
        result = validate_extracted_fields(fields, fields)
        self.assertIn("survey_numbers", result["multiple_candidate_fields"])
        self.assertIsNone(result["validations"]["survey_numbers"]["selected_value"])
        self.assertFalse(result["verified"])
        self.assertTrue(result["requires_review"])

    def test_single_source_site_does_not_bypass_ocr_review(self):
        fields = extract_kannada_fields("ನಿವೇಶ ಸಂಖ್ಯೆ 512")
        result = validate_extracted_fields(fields, {})
        self.assertIn("site_numbers", result["single_source_fields"])
        self.assertFalse(result["verified"])

    def test_subject_typo_is_not_expanded_to_boundary_only_variant(self):
        fields = extract_kannada_fields("ನಿವೇತ ಸಂಖ್ಯೆ 513")
        self.assertEqual(fields["site_numbers"], [])

    def test_multiple_schedule_headings_require_review(self):
        fields = extract_kannada_fields("ಅನುಸೂಚಿ ಸ್ವತ್ತು\nನಿವೇಶ ಸಂಖ್ಯೆ 512\nಅನುಸೂಚಿ ಸ್ವತ್ತು\nನಿವೇಶ ಸಂಖ್ಯೆ 514")
        self.assertIn(
            "Multiple schedule headings require property association verification",
            fields["review_reasons"],
        )
        self.assertFalse(fields["verified"])


if __name__ == "__main__":
    unittest.main()
