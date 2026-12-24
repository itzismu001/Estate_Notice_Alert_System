from types import SimpleNamespace as Obj
from unittest import TestCase
from matching.services.owner_review import owner_review


class OwnerReviewTests(TestCase):
    def compare(self, *names):
        prop = Obj(property_code="P", current_owner="Skyline Developers Pvt Ltd",
                   previous_owner="Ramesh Kumar")
        rows = [Obj(entity_type="OWNER", pk=i, notice_id=1, value=name, confidence="LOW",
                    source_text="Source " + name) for i, name in enumerate(names, 1)]
        notice = Obj(pk=1, status="NEEDS_REVIEW", entities=Obj(all=lambda: rows))
        report = owner_review(prop, notice)
        self.assertFalse(report["automatic_alert_allowed"])
        self.assertFalse(report["can_persist"])
        self.assertEqual(report["score_adjustment"], 0)
        return report

    def test_kannada(self):
        name = "ಅರ್. ಶೋಭಾರಾಣಿ ಆರ್."
        report = self.compare(name)
        self.assertIn("CHECK_NAME_AND_ROLE", report["reasons"])
        self.assertEqual(report["owners"][0]["source_text"], "Source " + name)
        self.assertEqual(report["owners"][0]["status"], "NAME_NOT_MATCHED")

    def test_current(self):
        report = self.compare(" SKYLINE Developers  Pvt Ltd ")
        self.assertEqual(report["owners"][0]["status"], "CURRENT_NAME_MATCH")
        self.assertIn("LOW_OR_UNKNOWN_CONFIDENCE", report["reasons"])

    def test_previous(self):
        self.assertEqual(self.compare("Ramesh Kumar")["owners"][0]["status"], "PREVIOUS_NAME_MATCH")

    def test_multiple(self):
        report = self.compare("Ramesh Kumar", "Ramesh")
        self.assertEqual(len(report["owners"]), 2)
        self.assertEqual(report["owners"][1]["status"], "NAME_NOT_MATCHED")
        self.assertIn("MULTIPLE_OWNER_ENTITIES", report["reasons"])

    def test_blank(self):
        self.assertEqual(self.compare(" ")["owners"][0]["status"], "UNREADABLE")

    def test_missing(self):
        self.assertFalse(self.compare()["owner_review_required"])
