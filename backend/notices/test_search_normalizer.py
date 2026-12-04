from django.test import SimpleTestCase

from notices.services.search_normalizer import (
    normalize_text,
    normalize_identifier,
    normalize_search_value,
)


class SearchNormalizerTests(SimpleTestCase):

    def test_english_identifier(self):
        self.assertEqual(
            normalize_identifier("123/4"),
            "123/4",
        )

    def test_identifier_whitespace(self):
        self.assertEqual(
            normalize_identifier("123 / 4"),
            "123/4",
        )

    def test_kannada_digits(self):
        self.assertEqual(
            normalize_identifier("೧೨೩/೪"),
            "123/4",
        )

    def test_hindi_digits(self):
        self.assertEqual(
            normalize_identifier("१२३/४"),
            "123/4",
        )

    def test_gujarati_digits(self):
        self.assertEqual(
            normalize_identifier("૧૨૩/૪"),
            "123/4",
        )

    def test_case_insensitive_location(self):
        self.assertEqual(
            normalize_text("Bengaluru Rural"),
            "bengaluru rural",
        )

    def test_multiple_spaces(self):
        self.assertEqual(
            normalize_text("  Bengaluru   Rural  "),
            "bengaluru rural",
        )

    def test_identifier_boundaries_preserved(self):
        self.assertNotEqual(
            normalize_identifier("123/4"),
            normalize_identifier("123/40"),
        )

    def test_leading_zeros_preserved(self):
        self.assertEqual(
            normalize_identifier("001/4"),
            "001/4",
        )

    def test_separator_preserved(self):
        self.assertNotEqual(
            normalize_identifier("123/4"),
            normalize_identifier("123-4"),
        )

    def test_site_label_preserved(self):
        self.assertEqual(
            normalize_identifier("Site No. 25"),
            "site no. 25",
        )

    def test_property_type_normalization(self):
        self.assertEqual(
            normalize_search_value(
                "SURVEY_NUMBER",
                "೧೨೩ / ೪",
            ),
            "123/4",
        )

    def test_location_type_normalization(self):
        self.assertEqual(
            normalize_search_value(
                "LOCATION",
                "Village: Ramanagara",
            ),
            "village: ramanagara",
        )

    def test_invalid_input(self):
        for value in [None, 123, [], True]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_text(value)

    def test_empty_input(self):
        self.assertEqual(normalize_text(""), "")

    def test_kannada_text_preserved(self):
        self.assertEqual(
            normalize_text("ಬೆಂಗಳೂರು"),
            "ಬೆಂಗಳೂರು",
        )

    def test_no_unsafe_ocr_correction(self):
        self.assertNotEqual(
            normalize_identifier("12O/4"),
            normalize_identifier("120/4"),
        )
