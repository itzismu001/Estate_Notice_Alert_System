"""Regression coverage for verified OCR extraction gaps (no database writes)."""

from unittest import TestCase

from notices.services.field_extractor import extract_notice_fields
from notices.services.kannada_field_extractor import extract_kannada_fields
from notices.services.kannada_identifier_parser import parse_kannada_identifiers


class IdentifierCompletionTests(TestCase):
    def test_english_khatha_spelling(self):
        for label in ("Khata", "Khatha", "Katha"):
            with self.subTest(label=label):
                fields = extract_notice_fields(
                    f"Site No.47, {label} No.18/1/34/47, E Aasthi "
                    "PID No.3818349300, Property No.34"
                )
                self.assertEqual(fields["khata_numbers"], ["18/1/34/47"])

    def test_english_complete_suffix_and_invalid_token(self):
        self.assertEqual(
            extract_notice_fields("Khatha No. 69ACC")["khata_numbers"],
            ["69ACC"],
        )
        for token in ("69%00", "69/","69-","69.50", "69ACC%00", "69ಗ00"):
            with self.subTest(token=token):
                self.assertEqual(
                    extract_notice_fields(f"Khatha No. {token}")["khata_numbers"],
                    [],
                )

    def test_kannada_letter_site_and_directional_boundaries(self):
        text = (
            "ಟರ್ಮಿನಲ್‌ ನಲ್ಲಿರುವ ಸೈಟ್‌ ನಂ. ಡಿ-97, "
            "ಪಿಐಡಿ ನಂ. 11-69-36ರ ಸ್ವತ್ತು. "
            "ಚಕ್ಕುಬಂದಿ- ಪೂರ್ವಕ್ಕೆ: ಸೈಟ್‌ ನಂ. ಸಿ-11| "
            "ಪಶ್ಚಿಮಕ್ಕೆ: ರಸ್ತೆ, ಉತ್ತರಕ್ಕೆ: ಸೈಟ್‌ ನಂ. ಡಿ-96 "
            "ಮತ್ತು ದಕ್ಷಿಣೆ: ಸೈಟ್‌ ನಂ. 0-98."
        )
        parsed = parse_kannada_identifiers(text)
        self.assertEqual(parsed["subject_identifiers"]["site_numbers"], ["D-97"])
        self.assertEqual(parsed["subject_identifiers"]["pid_numbers"], ["11-69-36"])
        self.assertEqual(
            parsed["boundary_identifiers"]["site_numbers"], ["C-11", "D-96", "0-98"]
        )
        evidence = next(
            item for item in parsed["subject_evidence"]
            if item["field"] == "site_numbers"
        )
        self.assertEqual(evidence["value"], "ಡಿ-97")
        self.assertEqual(evidence["normalized_value"], "D-97")
        self.assertFalse(evidence["verified"])
        fields = extract_kannada_fields(text)
        self.assertEqual(fields["site_number"], "D-97")
        self.assertEqual(fields["site_numbers"], ["D-97"])
        self.assertTrue(fields["requires_review"])
        self.assertFalse(fields["verified"])

    def test_literal_latin_site_and_unmapped_prefix(self):
        self.assertEqual(
            parse_kannada_identifiers("ಸೈಟ್ ನಂ. D-97")["subject_identifiers"]["site_numbers"],
            ["D-97"],
        )
        parsed = parse_kannada_identifiers("ಸೈಟ್ ನಂ. ಎ-97")
        self.assertEqual(parsed["subject_identifiers"]["site_numbers"], [])
        self.assertEqual(parsed["invalid_subject_identifiers"][0]["value"], "ಎ-97")

    def test_malformed_site_and_khata_never_truncated(self):
        parsed = parse_kannada_identifiers("ಸೈಟ್ ನಂ. ಡಿ-97%00, ಖಾತಾ ಸಂಖ್ಯೆ: 69%00")
        self.assertEqual(parsed["subject_identifiers"]["site_numbers"], [])
        self.assertEqual(parsed["subject_identifiers"]["khata_numbers"], [])
        self.assertEqual(
            {item["value"] for item in parsed["invalid_subject_identifiers"]},
            {"ಡಿ-97%00", "69%00"},
        )
        self.assertTrue(parsed["requires_review"])

    def test_letter_prefix_does_not_expand_other_kannada_identifiers(self):
        parsed = parse_kannada_identifiers("ಖಾತಾ ಸಂಖ್ಯೆ: D-97, ಸರ್ವೆ ನಂ. D-97")
        self.assertEqual(parsed["subject_identifiers"]["khata_numbers"], [])
        self.assertEqual(parsed["subject_identifiers"]["survey_numbers"], [])
