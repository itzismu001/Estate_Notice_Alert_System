from types import SimpleNamespace

from django.test import SimpleTestCase

from matching.services.location_matcher import (
    compare_location,
    compare_property_locations,
    build_location_aliases,
)


class LocationMatcherTests(SimpleTestCase):

    def setUp(self):

        self.record = SimpleNamespace(
            state="Karnataka",
            district="Bengaluru Urban",
            taluk="Bengaluru North",
            hobli="Yeshwanthpur",
            village="Mallathahalli",
            locality="",
        )

        self.aliases = build_location_aliases([
            ("village", "Mallathahalli", "ಮಲ್ಲತ್ತಹಳ್ಳಿ"),
            ("hobli", "Yeshwanthpur", "ಯಶವಂತಪುರ"),
            ("taluk", "Bengaluru North", "Bangalore North"),
        ])

    def test_exact_location(self):
        result = compare_location(
            "village", "Kodathi", "Kodathi"
        )
        self.assertEqual(result.status, "EXACT")

    def test_case_insensitive(self):
        result = compare_location(
            "village", "Kodathi", "KODATHI"
        )
        self.assertEqual(result.status, "EXACT")

    def test_whitespace(self):
        result = compare_location(
            "taluk", "Bengaluru North", " Bengaluru   North "
        )
        self.assertEqual(result.status, "EXACT")

    def test_kannada_exact(self):
        result = compare_location(
            "village", "ಮಲ್ಲತ್ತಹಳ್ಳಿ", "ಮಲ್ಲತ್ತಹಳ್ಳಿ"
        )
        self.assertEqual(result.status, "EXACT")

    def test_kannada_alias(self):
        result = compare_location(
            "village",
            "Mallathahalli",
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
            self.aliases,
        )
        self.assertEqual(result.status, "ALIAS")

    def test_reverse_alias(self):
        result = compare_location(
            "village",
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
            "Mallathahalli",
            self.aliases,
        )
        self.assertEqual(result.status, "ALIAS")

    def test_hobli_alias(self):
        result = compare_location(
            "hobli",
            "Yeshwanthpur",
            "ಯಶವಂತಪುರ",
            self.aliases,
        )
        self.assertEqual(result.status, "ALIAS")

    def test_unapproved_alias(self):
        result = compare_location(
            "village",
            "Mallathahalli",
            "Mallathalli",
        )
        self.assertEqual(result.status, "CONFLICT")

    def test_different_village(self):
        result = compare_location(
            "village", "Kodathi", "Whitefield"
        )
        self.assertEqual(result.status, "CONFLICT")

    def test_different_taluk(self):
        result = compare_location(
            "taluk", "Bengaluru North", "Bengaluru South"
        )
        self.assertEqual(result.status, "CONFLICT")

    def test_missing_extracted(self):
        result = compare_location(
            "village", "Kodathi", ""
        )
        self.assertEqual(result.status, "MISSING")

    def test_missing_registered(self):
        result = compare_location(
            "village", "", "Kodathi"
        )
        self.assertEqual(result.status, "MISSING")

    def test_both_empty(self):
        result = compare_location("village", "", "")
        self.assertEqual(result.status, "MISSING")

    def test_none_value(self):
        result = compare_location("village", None, None)
        self.assertEqual(result.status, "MISSING")

    def test_wrong_alias_field(self):
        result = compare_location(
            "district",
            "Mallathahalli",
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
            self.aliases,
        )
        self.assertEqual(result.status, "CONFLICT")

    def test_unsupported_field(self):
        with self.assertRaises(ValueError):
            compare_location("owner", "A", "A")

    def test_empty_alias(self):
        with self.assertRaises(ValueError):
            build_location_aliases([
                ("village", "", "Kodathi")
            ])

    def test_supported_location(self):
        result = compare_property_locations(
            self.record,
            {
                "village": "Mallathahalli",
                "taluk": "Bengaluru North",
            },
        )
        self.assertEqual(
            result["decision"], "LOCATION_SUPPORTED"
        )

    def test_multilingual_supported_location(self):
        result = compare_property_locations(
            self.record,
            {
                "village": "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
                "hobli": "ಯಶವಂತಪುರ",
                "taluk": "Bangalore North",
            },
            self.aliases,
        )
        self.assertEqual(
            result["decision"], "LOCATION_SUPPORTED"
        )

    def test_village_only(self):
        result = compare_property_locations(
            self.record,
            {"village": "Mallathahalli"},
        )
        self.assertEqual(
            result["decision"], "PARTIAL_LOCATION"
        )

    def test_district_only(self):
        result = compare_property_locations(
            self.record,
            {"district": "Bengaluru Urban"},
        )
        self.assertEqual(
            result["decision"], "PARTIAL_LOCATION"
        )

    def test_no_location(self):
        result = compare_property_locations(
            self.record,
            {},
        )
        self.assertEqual(
            result["decision"], "INSUFFICIENT_INFORMATION"
        )

    def test_conflict_overrides_match(self):
        result = compare_property_locations(
            self.record,
            {
                "village": "Mallathahalli",
                "taluk": "Bengaluru North",
                "district": "Mysuru",
            },
        )
        self.assertEqual(
            result["decision"], "CONFLICT_REVIEW"
        )

    def test_evidence_preserved(self):
        result = compare_property_locations(
            self.record,
            {"village": "ಮಲ್ಲತ್ತಹಳ್ಳಿ"},
            self.aliases,
        )
        self.assertEqual(len(result["evidence"]), 6)
        self.assertIn("village", result["matched_fields"])
