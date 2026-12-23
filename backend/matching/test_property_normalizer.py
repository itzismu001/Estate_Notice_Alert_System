from types import SimpleNamespace

from django.test import SimpleTestCase

from matching.services.property_normalizer import (
    normalize_digits,
    normalize_identifier,
    normalize_location,
    build_survey_identifier,
    identifiers_match,
    typed_identifiers_match,
    normalize_registered_identifier,
)


class PropertyNormalizerTests(SimpleTestCase):

    def test_english_digits(self):
        self.assertEqual(normalize_digits("24/2"), "24/2")

    def test_kannada_digits(self):
        self.assertEqual(normalize_digits("೨೪/೨"), "24/2")

    def test_hindi_digits(self):
        self.assertEqual(normalize_digits("२४/२"), "24/2")

    def test_gujarati_digits(self):
        self.assertEqual(normalize_digits("૨૪/૨"), "24/2")

    def test_mixed_digits(self):
        self.assertEqual(normalize_digits("೨4/२"), "24/2")

    def test_separator_spacing(self):
        self.assertEqual(
            normalize_identifier(" 24 / 2 "),
            "24/2",
        )

    def test_hyphen_spacing(self):
        self.assertEqual(
            normalize_identifier("70 - 12 - 45"),
            "70-12-45",
        )

    def test_leading_zeros_preserved(self):
        self.assertEqual(
            normalize_identifier("0024/02"),
            "0024/02",
        )

    def test_empty_identifier(self):
        self.assertEqual(normalize_identifier(""), "")

    def test_none_identifier(self):
        self.assertEqual(normalize_identifier(None), "")

    def test_invalid_identifier(self):
        self.assertEqual(normalize_identifier([]), "")

    def test_boolean_rejected(self):
        self.assertEqual(normalize_identifier(True), "")

    def test_survey_hissa_combination(self):
        self.assertEqual(
            build_survey_identifier("24", "2"),
            "24/2",
        )

    def test_kannada_survey_hissa(self):
        self.assertEqual(
            build_survey_identifier("೨೪", "೨"),
            "24/2",
        )

    def test_existing_subdivision(self):
        self.assertEqual(
            build_survey_identifier("24/2", "2"),
            "24/2",
        )

    def test_conflicting_subdivision(self):
        self.assertEqual(
            build_survey_identifier("24/2", "3"),
            "",
        )

    def test_missing_survey(self):
        self.assertEqual(
            build_survey_identifier("", "2"),
            "",
        )

    def test_survey_without_hissa(self):
        self.assertEqual(
            build_survey_identifier("24"),
            "24",
        )

    def test_exact_match(self):
        self.assertTrue(identifiers_match("24/2", "24/2"))

    def test_multilingual_match(self):
        self.assertTrue(identifiers_match("24/2", "೨೪/೨"))

    def test_different_hissa_rejected(self):
        self.assertFalse(identifiers_match("24/2", "24/3"))

    def test_partial_identifier_rejected(self):
        self.assertFalse(identifiers_match("24/2", "24/20"))

    def test_wrong_survey_rejected(self):
        self.assertFalse(identifiers_match("24/2", "124/2"))

    def test_missing_hissa_not_exact(self):
        self.assertFalse(identifiers_match("24/2", "24"))

    def test_empty_values_never_match(self):
        self.assertFalse(identifiers_match("", ""))

    def test_site_survey_conflict(self):
        self.assertFalse(
            typed_identifiers_match(
                "SITE", "3", "SURVEY", "3"
            )
        )

    def test_site_match(self):
        self.assertTrue(
            typed_identifiers_match(
                "SITE", "3", "SITE", "೩"
            )
        )

    def test_unknown_identifier_type(self):
        self.assertFalse(
            typed_identifiers_match(
                "OTHER", "3", "OTHER", "3"
            )
        )

    def test_location_spacing(self):
        self.assertEqual(
            normalize_location(" Bengaluru   North "),
            "bengaluru north",
        )

    def test_kannada_location_preserved(self):
        self.assertEqual(
            normalize_location("ಮಲ್ಲತ್ತಹಳ್ಳಿ"),
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
        )

    def test_registered_identifier(self):
        identifier = SimpleNamespace(
            identifier_type="SURVEY",
            value="24",
            hissa_number="2",
        )

        result = normalize_registered_identifier(identifier)

        self.assertEqual(
            result["normalized_value"],
            "24/2",
        )

    def test_no_unsafe_ocr_correction(self):
        self.assertFalse(
            identifiers_match("24/2", "24/Z")
        )
