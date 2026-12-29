import unittest

from notices.services.location_extractor import extract_property_locations
from notices.services.location_ocr_validator import validate_property_locations
from notices.services.property_location_associator import associate_property_locations


WORKS = (
    "ಕರ್ನಾಟಕ ವಿದ್ಯುತ್ ಪ್ರಸರಣ. "
    "ಕಾಮಗಾರಿಯ ಹೆಸರು : ಹಾಸನ ಜಿಲ್ಲೆ, ಬೇಲೂರು ತಾಲ್ಲೂಕು, "
    "ಹನಿಕೆ (ಚನ್ನಾಪುರ) ಗ್ರಾಮದಲ್ಲಿ ವಿದ್ಯುತ್ ಉಪಕೇಂದ್ರ. "
    "ಹಾದು ಹೋಗುವ ಪ್ರದೇಶಗಳು/ ಸರ್ವೆ ನಂ.ಗಳು: ಚನ್ನಾಪುರ: "
    "22, 23, 24, 25, 26, 73, 75. "
    "ಅಂದಾಜು ವೆಚ್ಚ: ರೂ. 1322.41 ಲಕ್ಷಗಳು. "
    "ಹಾಸನ-573201."
)
SCHEDULE = (
    "ಫ್ಲಾಟ್ ನಂ. 0-2, ಎಇಸಿಎಸ್ ಲೇಔಟ್, ಬೆಂಗಳೂರು - 560094 "
    "ಇಲ್ಲಿ ವಾಸವಾಗಿದ್ದು ಅನುಸೂಚಿ ಸ್ವತ್ತು ಎಂದು ತಿಳಿಸಲಾಗಿದೆ.\n"
    "ಅನುಸೂಚಿ ಸ್ವತ್ತು\n"
    "ಬೆಂಗಳೂರು ದಕ್ಷಿಣ ತಾಲ್ಲೂಕು, ಬೆಂಗಳೂರಿನ ಹೊಸೂರು ಸರ್ಜಾಪುರ ರಸ್ತೆ "
    "(ಹೆಚ್‌ಎಸ್‌ಆರ್‌) ಲೇಔಟ್‌, ಸೆಕ್ಟರ್‌ 2 "
    "ರಲ್ಲಿರುವ ನಿವೇಶ ಸಂಖ್ಯೆ 512. 221.85 ಚದರ ಮೀಟರ್. "
    "ಚಕ್ಕುಬಂದಿ: ಪೂರ್ವಕ್ಕೆ ನಿವೇಶ ಸಂಖ್ಯೆ 513. "
    "ವಕೀಲರು ಜಯಮಹಲ್ ಬಡಾವಣೆ ಬೆಂಗಳೂರು - 560946."
)


class KannadaPropertyLocationScopeTests(unittest.TestCase):
    def test_public_works_group(self):
        result = validate_property_locations(WORKS)
        primary = result["primary_result"]
        locations = primary["property_location_candidates"]
        self.assertEqual(primary["association_method"], "EXPLICIT_KANNADA_WORKS_SECTION")
        self.assertEqual(locations["district"], ["Hassan"])
        self.assertEqual(locations["taluk"], ["Belur"])
        self.assertEqual(locations["village"], ["Channapura"])
        self.assertEqual(locations["pin_code"], [])
        group = primary["survey_location_groups"][0]
        self.assertEqual(group["survey_numbers"], ["22", "23", "24", "25", "26", "73", "75"])
        self.assertEqual(group["original_village_label"], "ಚನ್ನಾಪುರ")
        self.assertFalse(group["verified"])
        self.assertFalse(group["approved_for_search"])
        self.assertFalse(group["eligible_for_alert"])
        self.assertTrue(group["requires_review"])

    def test_standalone_schedule_excludes_addresses(self):
        primary = validate_property_locations(SCHEDULE)["primary_result"]
        locations = primary["property_location_candidates"]
        self.assertEqual(locations["taluk"], ["Bengaluru South"])
        self.assertEqual(locations["layout"], ["HSR"])
        self.assertEqual(locations["pin_code"], [])
        self.assertEqual(primary["address_components"]["sector"], ["2"])
        self.assertIn("ಹೊಸೂರು ಸರ್ಜಾಪುರ ರಸ್ತೆ", primary["property_address_candidates"][0])
        self.assertNotIn("ಎಇಸಿಎಸ್", str(primary["property_address_candidates"]))

    def test_parenthesized_village_and_layout(self):
        result = extract_property_locations(
            "ಹನಿಕೆ (ಚನ್ನಾಪುರ) ಗ್ರಾಮದಲ್ಲಿ, (ಹೆಚ್ಎಸ್ಆರ್) ಲೇಔಟ್"
        )["location_candidates"]
        self.assertEqual(result["village"], ["ಚನ್ನಾಪುರ"])
        self.assertEqual(result["layout"], ["ಹೆಚ್ಎಸ್ಆರ್"])

    def test_parenthesized_panchayat_not_village(self):
        result = extract_property_locations("(ಸೋಲಿಕೆರೆ) ಗ್ರಾಮ ಪಂಚಾಯತ್")
        self.assertEqual(result["location_candidates"]["village"], [])

    def test_grouped_villages_remain_separate(self):
        text = (
            "ಯೋಜನೆಯ ಹೆಸರು: ಹಾಸನ ಜಿಲ್ಲೆ, ಬೇಲೂರು ತಾಲ್ಲೂಕು. "
            "ಸರ್ವೆ ನಂ.ಗಳು: ಚನ್ನಾಪುರ: 22, 23. "
            "ಸರ್ವೆ ನಂ.ಗಳು: ಹನಿಕೆ: 22, 24. ಅಂದಾಜು ವೆಚ್ಚ: 50 ಲಕ್ಷ."
        )
        result = associate_property_locations(text)
        groups = {
            group["village"]: group["survey_numbers"]
            for group in result["survey_location_groups"]
        }
        self.assertEqual(groups, {"Channapura": ["22", "23"], "ಹನಿಕೆ": ["22", "24"]})
        self.assertIn("village", result["ambiguous_location_fields"])

    def test_works_heading_alone_does_not_create_explicit_section(self):
        result = associate_property_locations(
            "ಯೋಜನೆಯ ಹೆಸರು: ಹಾಸನ ಜಿಲ್ಲೆ, ಬೇಲೂರು ತಾಲ್ಲೂಕು. ರಸ್ತೆ ದುರಸ್ತಿ."
        )
        self.assertEqual(result["association_method"], "NO_PROPERTY_CONTEXT")
        self.assertEqual(result["survey_location_groups"], [])

    def test_several_works_sections_keep_group_context(self):
        text = (
            "ಯೋಜನೆಯ ಹೆಸರು: ಹಾಸನ ಜಿಲ್ಲೆ, ಬೇಲೂರು ತಾಲ್ಲೂಕು. "
            "ಸರ್ವೆ ನಂ.ಗಳು: ಚನ್ನಾಪುರ: 22, 23. ಅಂದಾಜು ವೆಚ್ಚ: 10 ಲಕ್ಷ. "
            "ಯೋಜನೆಯ ಹೆಸರು: ತುಮಕೂರು ಜಿಲ್ಲೆ, ಗುಬ್ಬಿ ತಾಲ್ಲೂಕು. "
            "ಸರ್ವೆ ನಂ.ಗಳು: ಹೊಸಹಳ್ಳಿ: 24, 25. ಅಂದಾಜು ವೆಚ್ಚ: 20 ಲಕ್ಷ."
        )
        groups = associate_property_locations(text)["survey_location_groups"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["district_candidates"], ["Hassan"])
        self.assertEqual(groups[1]["district_candidates"], ["ತುಮಕೂರು"])

    def test_missing_secondary_not_approved(self):
        result = validate_property_locations(WORKS)
        self.assertEqual(result["validations"]["village"]["status"], "SECONDARY_NOT_AVAILABLE")
        self.assertEqual(result["agreed_location_candidates"], {})
        self.assertFalse(result["verified"])
        self.assertFalse(result["approved_for_search"])
        self.assertFalse(result["eligible_for_alert"])

    def test_conflicting_villages_not_consolidated(self):
        other = WORKS.replace("ಚನ್ನಾಪುರ", "ಹೊಸಹಳ್ಳಿ")
        result = validate_property_locations(WORKS, other)
        self.assertIn("village", result["conflicting_fields"])
        self.assertNotIn("village", result["agreed_location_candidates"])
        self.assertFalse(result["approved_for_search"])

    def test_ocr_agreement_still_requires_review(self):
        result = validate_property_locations(WORKS, WORKS)
        self.assertEqual(result["agreed_location_candidates"]["village"], "Channapura")
        self.assertTrue(result["requires_review"])
        self.assertFalse(result["verified"])
        self.assertFalse(result["approved_for_search"])
        self.assertFalse(result["eligible_for_alert"])

    def test_bilingual_sector_comparison(self):
        primary = "Schedule property situated at HSR Layout, Sector 2."
        secondary = "Schedule property situated at HSR Layout, ಸೆಕ್ಟರ್ ೨."
        result = validate_property_locations(primary, secondary)
        self.assertEqual(result["agreed_location_candidates"]["sector"], "2")
        self.assertFalse(result["approved_for_search"])

    def test_sector_not_truncated(self):
        result = validate_property_locations("Schedule property situated at HSR Layout, Sector 12A.")
        self.assertEqual(result["primary_result"]["address_components"]["sector"], [])

    def test_legacy_english_schedule_still_extracted(self):
        result = validate_property_locations(
            "Schedule property situated at Banashankari 6th Stage, 4th Block, Bangalore."
        )
        self.assertIn("Banashankari", result["primary_result"]["property_address_candidates"][0])
        self.assertEqual(result["primary_result"]["address_components"]["stage"], ["6th Stage"])

    def test_running_prose_schedule_reference_is_not_a_heading(self):
        result = associate_property_locations(
            "ಅನುಸೂಚಿ ಸ್ವತ್ತು ಎಂದು ಹೇಳಲಾಗಿದೆ. ಸರ್ವೆ ನಂ. 108/4, ಹಾಸನ ಜಿಲ್ಲೆ."
        )
        self.assertEqual(result["association_method"], "IDENTIFIER_PROXIMITY")


if __name__ == "__main__":
    unittest.main()
