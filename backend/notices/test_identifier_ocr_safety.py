import unittest

from notices.services.kannada_field_extractor import extract_kannada_fields
from notices.services.kannada_identifier_parser import parse_kannada_identifiers
from notices.services.ocr_validator import validate_extracted_fields


class IdentifierOCRSafetyTests(unittest.TestCase):
    def test_digit_led_alphanumeric_khata_is_preserved(self):
        for value in ("69ACC", "69A1", "69/2A", "69A/2B", "69"):
            with self.subTest(value=value):
                fields = extract_kannada_fields(f"ಖಾತಾ ಸಂಖ್ಯೆ: {value}, PID No. 2721170033")
                self.assertEqual(fields["khata_numbers"], [value])
                self.assertEqual(fields["khata_number"], value)
                self.assertTrue(fields["requires_review"])
                self.assertFalse(fields["verified"])

    def test_kannada_numerals_and_alphanumeric_suffix(self):
        fields = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ: ೬೯ACC")
        self.assertEqual(fields["khata_numbers"], ["69ACC"])

    def test_adjacent_kannada_prose_is_not_part_of_number(self):
        fields = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ: 69ರ ಸ್ವತ್ತು")
        self.assertEqual(fields["khata_numbers"], ["69"])

    def test_corrupt_khata_preserves_invalid_token_not_prefix(self):
        for value in ("69%00", "69@00", "69#00", "69?00", "69//2"):
            with self.subTest(value=value):
                fields = extract_kannada_fields(f"ಖಾತಾ ಸಂಖ್ಯೆ: {value}, PID No. 2721170033")
                self.assertEqual(fields["khata_numbers"], [])
                self.assertIsNone(fields["khata_number"])
                self.assertEqual(fields["identifier_candidates"]["khata_numbers"], [])
                self.assertEqual(fields["pid_numbers"], ["2721170033"])
                evidence = fields["invalid_subject_identifiers"]
                self.assertEqual(len(evidence), 1)
                self.assertEqual(evidence[0]["value"], value)
                self.assertFalse(evidence[0]["valid_format"])
                self.assertFalse(evidence[0]["verified"])

    def test_repeated_corrupt_khata_keeps_both_evidence_records(self):
        fields = extract_kannada_fields(
            "ಖಾತಾ ಸಂಖ್ಯೆ: 69%00, PID No. 2721170033 "
            "ಬಿ.ಬಿ.ಎಂ.ಪಿ. ಖಾತಾ ಸಂಖ್ಯೆ:69%00"
        )
        self.assertEqual(fields["khata_numbers"], [])
        self.assertEqual(
            [item["value"] for item in fields["invalid_subject_identifiers"]],
            ["69%00", "69%00"],
        )

    def test_decimal_does_not_become_integer_identifier(self):
        parsed = parse_kannada_identifiers("ಖಾತಾ ಸಂಖ್ಯೆ: 69.00")
        self.assertEqual(parsed["subject_identifiers"]["khata_numbers"], [])
        self.assertEqual(
            parsed["invalid_subject_identifiers"][0]["reason"],
            "DECIMAL_NOT_IDENTIFIER",
        )

    def test_incomplete_slash_stays_invalid(self):
        parsed = parse_kannada_identifiers("ಸರ್ವೆ ನಂ. 90/ ರಲ್ಲಿರುವ")
        self.assertEqual(parsed["subject_identifiers"]["survey_numbers"], [])
        self.assertEqual(
            parsed["invalid_subject_identifiers"][0]["reason"],
            "INCOMPLETE_IDENTIFIER",
        )
        self.assertEqual(parsed["invalid_subject_identifiers"][0]["value"], "90/")

    def test_survey_list_and_punctuation(self):
        parsed = parse_kannada_identifiers(
            "ಸರ್ವೆ ನಂ. 108/4, 108/2 ಮತ್ತು 108/3."
        )
        self.assertEqual(
            parsed["subject_identifiers"]["survey_numbers"],
            ["108/4", "108/2", "108/3"],
        )

    def test_existing_pid_separators(self):
        fields = extract_kannada_fields("ಪಿ.ಐ.ಡಿ. ಸಂಖ್ಯೆ 96-49-54/9")
        self.assertEqual(fields["pid_numbers"], ["96-49-54/9"])

    def test_agreement_on_corrupted_ocr_does_not_validate_number(self):
        fields = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ:69%00")
        result = validate_extracted_fields(fields, fields)
        khata = result["validations"]["khata_numbers"]
        self.assertEqual(khata["status"], "INVALID_IDENTIFIER")
        self.assertIsNone(khata["selected_value"])
        self.assertEqual(khata["invalid_candidates"], ["69%00"])
        self.assertTrue(result["has_invalid_identifiers"])
        self.assertTrue(result["requires_review"])

    def test_alternate_clean_reading_still_needs_human_review(self):
        corrupt = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ:69%00")
        for other in ("69", "69ACC"):
            with self.subTest(other=other):
                alternate = extract_kannada_fields(f"ಖಾತಾ ಸಂಖ್ಯೆ:{other}")
                result = validate_extracted_fields(corrupt, alternate)
                khata = result["validations"]["khata_numbers"]
                self.assertEqual(khata["status"], "INVALID_IDENTIFIER")
                self.assertIsNone(khata["selected_value"])
                self.assertTrue(khata["requires_review"])

    def test_correct_agreement_is_not_human_verification(self):
        correct = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ:69ACC")
        result = validate_extracted_fields(correct, correct)
        khata = result["validations"]["khata_numbers"]
        self.assertEqual(khata["status"], "CONSISTENT_UNVERIFIED")
        self.assertEqual(khata["selected_value"], "69ACC")
        self.assertFalse(khata["verified"])
        self.assertTrue(result["requires_review"])

    def test_mixed_script_ocr_tokens_are_not_shortened(self):
        for value in ("69ಗ00", "69ಸ00", "69ೈ00", "69ಗ೦೦"):
            with self.subTest(value=value):
                fields = extract_kannada_fields(f"ಖಾತಾ ಸಂಖ್ಯೆ:{value}")
                self.assertEqual(fields["khata_numbers"], [])
                self.assertIsNone(fields["khata_number"])
                evidence = fields["invalid_subject_identifiers"]
                self.assertEqual(len(evidence), 1)
                self.assertEqual(evidence[0]["value"], value.replace("೦", "0"))
                self.assertEqual(evidence[0]["reason"], "INVALID_IDENTIFIER_FORMAT")
                self.assertFalse(evidence[0]["verified"])

    def test_kannada_grammatical_suffix_remains_a_boundary(self):
        for suffix in ("ರ ಸ್ವತ್ತು", "ರಲ್ಲಿ 2 ನಿವೇಶನಗಳು"):
            with self.subTest(suffix=suffix):
                fields = extract_kannada_fields(f"ಖಾತಾ ಸಂಖ್ಯೆ:69{suffix}")
                self.assertEqual(fields["khata_numbers"], ["69"])
                self.assertEqual(fields["invalid_subject_identifiers"], [])

    def test_ambiguous_leading_slash_is_invalid_evidence(self):
        for value in ("/69ೈ00", "/69800"):
            with self.subTest(value=value):
                fields = extract_kannada_fields(f"ಖಾತಾ ಸಂಖ್ಯೆ{value}")
                self.assertEqual(fields["khata_numbers"], [])
                self.assertEqual(
                    fields["invalid_subject_identifiers"][0]["value"], value
                )

    def test_plausible_numeric_and_corrupt_readings_do_not_validate(self):
        fields = extract_kannada_fields(
            "ಖಾತಾ ಸಂಖ್ಯೆ: 69800, PID No. 2721170033 "
            "ಖಾತಾ ಸಂಖ್ಯೆ/69ೈ00"
        )
        result = validate_extracted_fields(fields, fields)
        khata = result["validations"]["khata_numbers"]
        self.assertEqual(khata["status"], "INVALID_IDENTIFIER")
        self.assertIsNone(khata["selected_value"])
        self.assertEqual(khata["invalid_candidates"], ["/69ೈ00"])
        self.assertTrue(khata["requires_review"])

    def test_different_plausible_numeric_reads_remain_in_conflict(self):
        fields_a = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ:69800")
        fields_b = extract_kannada_fields("ಖಾತಾ ಸಂಖ್ಯೆ:69000")
        khata = validate_extracted_fields(fields_a, fields_b)["validations"][
            "khata_numbers"
        ]
        self.assertEqual(khata["status"], "CONFLICT")
        self.assertIsNone(khata["selected_value"])
        self.assertTrue(khata["requires_review"])
