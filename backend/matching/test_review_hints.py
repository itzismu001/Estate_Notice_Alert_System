from unittest import TestCase
from types import SimpleNamespace as Obj
from matching.services.review_hints import suggest_review_hints


class ReviewHintTests(TestCase):
    def preview(self, body, kind="SURVEY_NUMBER", value="24/2", prefix="Schedule A: "):
        text = prefix + body
        row = Obj(pk=1, notice_id=204, entity_type=kind, value=value, confidence="LOW")
        result = suggest_review_hints(Obj(pk=204, notice_text=text, entities=Obj(all=lambda: [row])))
        self.assertFalse(result["can_persist"])
        self.assertFalse(result["automatic_alert_allowed"])
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["verified_associations"], [])
        for hint in result["suggestions"]:
            self.assertEqual(hint["confidence"], "LOW")
            for span in hint["spans"]:
                self.assertEqual(text[span["start"]:span["end"]], span["text"])
        return result

    def test_ocr(self):
        r = self.preview("ಸರ್ವೆ oe 24/2,")
        self.assertEqual(r["suggestions"][0]["method"], "OCR_LABEL_CANDIDATE")

    def test_digits(self):
        self.assertTrue(self.preview("ಸರ್ವೆ oe ೨೪ / ೨")["suggestions"])

    def test_taluk(self):
        r = self.preview("ಬೆಂಗಳೂರು ಉತ್ತರ ತಾಲ್ಲೂಕು", "LOCATION", "Taluk: Bengaluru North")
        self.assertEqual(r["suggestions"][0]["method"], "KANNADA_TALUK_CANDIDATE")

    def test_other_location(self):
        for value in ("Village: Bengaluru North", "Taluk: Bengaluru South"):
            self.assertFalse(self.preview("ಬೆಂಗಳೂರು ಉತ್ತರ ತಾಲ್ಲೂಕು", "LOCATION", value)["suggestions"])

    def test_boundary(self):
        self.assertFalse(self.preview("Site No. 3 ಚಕ್ಕುಬಂದಿ: ಸರ್ವೆ oe 24/2")["suggestions"])

    def test_other_number(self):
        for value in ("24/20", "24/2A", "24/2 / 3", "24/2-3", "124/2", "024/2", "24/Z"):
            self.assertFalse(self.preview("ಸರ್ವೆ oe " + value)["suggestions"])

    def test_no_heading(self):
        self.assertFalse(self.preview("ಸರ್ವೆ oe 24/2", prefix="")["suggestions"])

    def test_wrong_label(self):
        self.assertFalse(self.preview("Assessment oe 24/2")["suggestions"])

    def test_multiple_sections(self):
        r = self.preview("Survey No. 24/2\nSchedule B: ಸರ್ವೆ oe 24/2")
        self.assertEqual(r["unresolved"][0]["reason"], "MULTIPLE_SECTIONS")

    def test_multiple_numbers(self):
        r = self.preview("Survey No. 33/1, ಸರ್ವೆ oe 24/2")
        self.assertEqual(r["unresolved"][0]["reason"], "MULTIPLE_SURVEY")

    def test_literals(self):
        r = self.preview("Survey No. 24/2")
        self.assertEqual(r["suggestions"][0]["method"], "LITERAL_OR_NORMALIZED")

    def test_ambiguous_taluk(self):
        r = self.preview("Bengaluru North\nSchedule B: ಬೆಂಗಳೂರು ಉತ್ತರ ತಾಲ್ಲೂಕು",
                         "LOCATION", "Taluk: Bengaluru North")
        self.assertEqual(r["unresolved"][0]["reason"], "MULTIPLE_SECTIONS")
