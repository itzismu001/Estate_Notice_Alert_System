import json
from types import SimpleNamespace as Obj
from unittest import TestCase

from matching.services.association_suggestions import suggest_notice_associations


class AssociationSuggestionTests(TestCase):
    def run_case(self, text, *values):
        rows = [Obj(pk=i, notice_id=204, entity_type=k, value=v, confidence="LOW")
                for i, (k, v) in enumerate(values, 1)]
        result = suggest_notice_associations(
            Obj(pk=204, notice_text=text, entities=Obj(all=lambda: rows)))
        json.dumps(result)
        self.assertEqual(result["verified_associations"], [])
        self.assertTrue(result["requires_review"])
        self.assertFalse(result["automatic_alert_allowed"])
        self.assertFalse(result["can_persist"])
        for hint in result["suggestions"]:
            for span in hint["spans"]:
                self.assertEqual(text[span["start"]:span["end"]], span["text"])
        return result

    def test_two_schedules(self):
        r = self.run_case("Schedule A: Survey No. 24/2, Yelahanka\nSchedule B: Survey No. 55/3, Mallathahalli",
                          ("SURVEY_NUMBER", "24/2"), ("LOCATION", "Village: Mallathahalli"))
        self.assertEqual([h["suggested_section"] for h in r["suggestions"]],
                         ["SCHEDULE_1", "SCHEDULE_2"])

    def test_kannada(self):
        r = self.run_case("ಸ್ವತ್ತಿನ ವಿವರ\nಸರ್ವೆ ಸಂಖ್ಯೆ ೨೪ / ೨, ನಿವೇಶನ ಸಂಖ್ಯೆ ೩",
                          ("SURVEY_NUMBER", "24/2"), ("PROPERTY_NUMBER", "Site No. 3"))
        self.assertEqual(len(r["suggestions"]), 2)

    def test_damaged_ocr_and_translation(self):
        r = self.run_case("ಸ್ಥತ್ತಿನ ವಿವರ (ಪಹಣಿಯ ವಿವರ)\nಬೆಂಗಳೂರು ಉತ್ತರ ತಾಲ್ಲೂಕು, ಯಶವಂತಪುರ\n"
                          "ಮಲ್ಲತ್ತಹಳ್ಳಿ ಗ್ರಾಮ, ಸರ್ವೆ oe 24/2, ನಿವೇಶನ ಸಂಖ್ಯೆ 3, ಚಕ್ಕುಬಂದಿ: ನಿವೇಶನ ಸಂಖ್ಯೆ 2",
                          ("SURVEY_NUMBER", "24/2"), ("PROPERTY_NUMBER", "Site No. 3"),
                          ("LOCATION", "Village: ಮಲ್ಲತ್ತಹಳ್ಳಿ"), ("LOCATION", "Hobli: ಯಶವಂತಪುರ"),
                          ("LOCATION", "Taluk: Bengaluru North"), ("PROPERTY_NUMBER", "Site No. 2"))
        self.assertEqual([h["entity_id"] for h in r["suggestions"]], [2, 3, 4])
        self.assertEqual([h["entity_id"] for h in r["unresolved"]], [1, 5, 6])

    def test_no_marker(self):
        r = self.run_case("Survey No. 24/2", ("SURVEY_NUMBER", "24/2"))
        self.assertIn("NO_EXPLICIT_SCHEDULE", r["issues"])
        self.assertFalse(r["suggestions"])

    def test_boundary_and_office(self):
        for marker in ("East by:", "Bounded by", "Adjacent", "Advocate", "ಕಛೇರಿ", "ದಕ್ಷಿಣಕ್ಕೆ"):
            r = self.run_case("Schedule A: Site No. 3 " + marker + " Site No. 2",
                              ("PROPERTY_NUMBER", "Site No. 2"))
            self.assertFalse(r["suggestions"])

    def test_identifier_boundaries(self):
        for other in ("24/20", "124/2", "24/2A", "24/2/1", "24/2-3", "024/2"):
            r = self.run_case("Schedule A: Survey No. " + other, ("SURVEY_NUMBER", "24/2"))
            self.assertFalse(r["suggestions"])

    def test_type_safety(self):
        r = self.run_case("Schedule A: Plot No. 3", ("PROPERTY_NUMBER", "Site No. 3"))
        self.assertFalse(r["suggestions"])

    def test_duplicate_across_sections(self):
        r = self.run_case("Schedule A: Site No. 3\nSchedule B: Site No. 3",
                          ("PROPERTY_NUMBER", "Site No. 3"))
        self.assertFalse(r["suggestions"])
        self.assertEqual(r["unresolved"][0]["reason"], "MULTIPLE_SECTIONS")

    def test_repeated_in_same_section(self):
        r = self.run_case("Schedule A: Site No. 3, Site No. 3", ("PROPERTY_NUMBER", "Site No. 3"))
        self.assertEqual(len(r["suggestions"][0]["spans"]), 2)

    def test_multiple_sites(self):
        r = self.run_case("Schedule A: Site No. 3, Site No. 5", ("PROPERTY_NUMBER", "Site No. 3"))
        self.assertIn("SCHEDULE_1:MULTIPLE_SITE", r["issues"])

    def test_foreign(self):
        with self.assertRaises(ValueError):
            suggest_notice_associations(Obj(pk=204, notice_text="",
                                            entities=Obj(all=lambda: [Obj(pk=1, notice_id=1)])))

    def test_no_entities(self):
        self.assertIn("NO_ENTITIES", self.run_case("")["issues"])

    def test_owner(self):
        r = self.run_case("Schedule A: Site No. 3", ("OWNER", "Test"))
        self.assertEqual(r["unresolved"][0]["reason"], "UNSUPPORTED_ENTITY")

    def test_location_substring(self):
        r = self.run_case("Schedule A: Site No. 3, Eastfield", ("LOCATION", "Village: East"))
        self.assertFalse(r["suggestions"])
