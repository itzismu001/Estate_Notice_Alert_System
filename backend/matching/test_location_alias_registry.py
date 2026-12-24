from types import SimpleNamespace

from django.test import SimpleTestCase

from matching.services.location_alias_registry import (
    get_property_location_aliases,
)

from matching.services.location_matcher import (
    compare_location,
)


class LocationAliasRegistryTests(SimpleTestCase):

    def setUp(self):

        self.record = SimpleNamespace(
            state="Karnataka",
            district="Bengaluru Urban",
            taluk="Bengaluru North",
        )

        self.candidates = {
            "locations": {
                "taluk": [
                    {"original_value": "Bengaluru North"}
                ]
            }
        }

    def aliases(self):

        return get_property_location_aliases(
            self.record,
            self.candidates,
        )

    def test_supported_region(self):

        self.assertEqual(len(self.aliases()), 2)

    def test_kannada_village(self):

        result = compare_location(
            "village",
            "Mallathahalli",
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
            self.aliases(),
        )

        self.assertEqual(result.status, "ALIAS")

    def test_kannada_hobli(self):

        result = compare_location(
            "hobli",
            "Yeshwanthpur",
            "ಯಶವಂತಪುರ",
            self.aliases(),
        )

        self.assertEqual(result.status, "ALIAS")

    def test_reverse_alias(self):

        result = compare_location(
            "village",
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
            "Mallathahalli",
            self.aliases(),
        )

        self.assertEqual(result.status, "ALIAS")

    def test_different_registered_district(self):

        self.record.district = "Mysuru"

        self.assertFalse(self.aliases())

    def test_different_registered_taluk(self):

        self.record.taluk = "Bengaluru South"

        self.assertFalse(self.aliases())

    def test_different_state(self):

        self.record.state = "Kerala"

        self.assertFalse(self.aliases())

    def test_missing_extracted_taluk(self):

        self.candidates["locations"] = {}

        self.assertFalse(self.aliases())

    def test_conflicting_extracted_taluk(self):

        self.candidates["locations"]["taluk"] = [
            {"original_value": "Bengaluru South"}
        ]

        self.assertFalse(self.aliases())

    def test_ambiguous_extracted_taluk(self):

        self.candidates["locations"]["taluk"].append(
            {"original_value": "Bengaluru South"}
        )

        self.assertFalse(self.aliases())

    def test_conflicting_extracted_district(self):

        self.candidates["locations"]["district"] = [
            {"original_value": "Bengaluru Rural"}
        ]

        self.assertFalse(self.aliases())

    def test_unrelated_village(self):

        result = compare_location(
            "village",
            "Mallathahalli",
            "Yelahanka",
            self.aliases(),
        )

        self.assertEqual(result.status, "CONFLICT")

    def test_wrong_field_prevention(self):

        result = compare_location(
            "hobli",
            "Mallathahalli",
            "ಮಲ್ಲತ್ತಹಳ್ಳಿ",
            self.aliases(),
        )

        self.assertEqual(result.status, "CONFLICT")

    def test_case_normalization(self):

        self.record.taluk = "BENGALURU NORTH"

        self.assertEqual(len(self.aliases()), 2)

    def test_missing_registered_district(self):

        self.record.district = ""

        self.assertFalse(self.aliases())
