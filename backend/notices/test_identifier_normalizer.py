from django.test import SimpleTestCase

from notices.services.identifier_normalizer import (
    parse_identifier,
    match_typed_identifier,
)


class IdentifierNormalizerTests(SimpleTestCase):

    def test_site_prefix(self):
        self.assertEqual(
            parse_identifier("Site No. 125"),
            ("SITE", "125"),
        )

    def test_khata_prefix(self):
        self.assertEqual(
            parse_identifier("Khata No. 125"),
            ("KHATA", "125"),
        )

    def test_pid_prefix(self):
        self.assertEqual(
            parse_identifier("PID No. 45-67-89"),
            ("PID", "45-67-89"),
        )

    def test_survey_prefix(self):
        self.assertEqual(
            parse_identifier("Survey No. 123/4"),
            ("SURVEY", "123/4"),
        )

    def test_kannada_digits(self):
        self.assertTrue(
            match_typed_identifier(
                "Site No. ೧೨೫",
                "Site No. 125",
            )
        )

    def test_hindi_digits(self):
        self.assertTrue(
            match_typed_identifier(
                "Site No. १२५",
                "Site No. 125",
            )
        )

    def test_gujarati_digits(self):
        self.assertTrue(
            match_typed_identifier(
                "Site No. ૧૨૫",
                "Site No. 125",
            )
        )

    def test_explicit_site_type(self):
        self.assertTrue(
            match_typed_identifier(
                "Site No. 125",
                "125",
                identifier_type="SITE",
            )
        )

    def test_different_types_blocked(self):
        self.assertFalse(
            match_typed_identifier(
                "Khata No. 125",
                "Site No. 125",
            )
        )

    def test_wrong_selected_type(self):
        self.assertFalse(
            match_typed_identifier(
                "Khata No. 125",
                "125",
                identifier_type="SITE",
            )
        )

    def test_number_boundary(self):
        self.assertFalse(
            match_typed_identifier(
                "Site No. 1250",
                "Site No. 125",
            )
        )

    def test_subdivision_boundary(self):
        self.assertFalse(
            match_typed_identifier(
                "Survey No. 123/40",
                "Survey No. 123/4",
            )
        )

    def test_leading_zeros_preserved(self):
        self.assertFalse(
            match_typed_identifier(
                "Site No. 00125",
                "Site No. 125",
            )
        )

    def test_separator_preserved(self):
        self.assertFalse(
            match_typed_identifier(
                "Survey No. 123-4",
                "Survey No. 123/4",
            )
        )

    def test_separator_whitespace(self):
        self.assertTrue(
            match_typed_identifier(
                "Survey No. 123 / 4",
                "Survey No. 123/4",
            )
        )

    def test_case_insensitive(self):
        self.assertTrue(
            match_typed_identifier(
                "SITE NO. 125",
                "site no. 125",
            )
        )

    def test_untyped_identifier(self):
        self.assertTrue(
            match_typed_identifier("123/4", "123/4")
        )

    def test_ambiguous_untyped_search(self):
        self.assertFalse(
            match_typed_identifier(
                "Site No. 125",
                "125",
            )
        )

    def test_empty_identifier(self):
        self.assertFalse(
            match_typed_identifier("", "")
        )

    def test_missing_number(self):
        self.assertFalse(
            match_typed_identifier(
                "Site No.",
                "Site No.",
            )
        )

    def test_invalid_type(self):
        with self.assertRaises(ValueError):
            match_typed_identifier(
                "Site No. 125",
                "125",
                identifier_type="INVALID",
            )

    def test_conflicting_selected_type(self):
        self.assertFalse(
            match_typed_identifier(
                "Site No. 125",
                "Khata No. 125",
                identifier_type="SITE",
            )
        )

    def test_no_automatic_ocr_correction(self):
        self.assertFalse(
            match_typed_identifier(
                "Site No. 12O",
                "Site No. 120",
            )
        )
