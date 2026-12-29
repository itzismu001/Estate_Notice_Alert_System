import unittest
from unittest.mock import patch

from notices.services.notice_intent_guard import evaluate_editorial_guard
from notices.services.classification_policy import apply_classification_policy


# Synthetic examples inspired by notice and article categories, not live records.
ARTICLE = "ಕನ್ನಡಪ್ರಭ ವಾರ್ತೆ: ಜಮೀನು ಖರೀದಿ ಮತ್ತು ಮಾರಾಟ ಕುರಿತು ಸರ್ಕಾರದ ಯೋಜನೆ"
PRESS = "ಜಮೀನು ಖರೀದಿ ಬಗ್ಗೆ ಸುದ್ದಿಗಾರರೊಂದಿಗೆ ಮಾತನಾಡಿದರು ಮತ್ತು ಸರ್ಕಾರದ ಯೋಜನೆ ಕುರಿತು ತಿಳಿಸಿದರು"
TRANSIT = "ಸಾರ್ವಜನಿಕ ಸ್ವತ್ತುಗಳ ರಕ್ಷಣೆ ಅಗತ್ಯ. ರೈಲ್ವೆ ಪ್ರಯಾಣಿಕರು ಬೋಗಿಗೆ ಹಾನಿ ಮಾಡಿದರೆ ದಂಡ."
FORMAL = "ಸಾರ್ವಜನಿಕ ಪ್ರಕಟಣೆ ಜಮೀನು ಸರ್ವೆ ಸಂಖ್ಯೆ 22, 23, 24 ಕುರಿತು ಆಕ್ಷೇಪಣೆ ಸಲ್ಲಿಸಿ."
PARCEL = "ಕನ್ನಡಪ್ರಭ ವಾರ್ತೆ: ಜಮೀನು ಸರ್ವೆ ನಂ. ೨೨ ಕುರಿತು ಮಾಹಿತಿ"
AMBIGUOUS = "ಜಮೀನು ಖರೀದಿ ಮತ್ತು ಮಾರಾಟ ನಿಯಮಾನುಸಾರವಾಗಿ ನಡೆಯುತ್ತದೆ."
BASE = {"decision": "REVIEW", "is_notice": False, "confidence": "LOW"}
SECURED_NO = {"is_secured_property_notice": False}
COURT_NO = {"is_property_court_notice": False}


class NoticeIntentGuardTests(unittest.TestCase):
    def test_editorial_attribution(self):
        self.assertTrue(evaluate_editorial_guard(ARTICLE)["reject_editorial"])

    def test_press_statement(self):
        self.assertTrue(evaluate_editorial_guard(PRESS)["reject_editorial"])

    def test_public_transport_article(self):
        self.assertTrue(evaluate_editorial_guard(TRANSIT)["reject_editorial"])

    def test_formal_evidence_wins_even_if_news_cues_present(self):
        self.assertFalse(evaluate_editorial_guard(ARTICLE + " " + FORMAL)["reject_editorial"])

    def test_kannada_parcel_number_protected(self):
        self.assertFalse(evaluate_editorial_guard(PARCEL)["reject_editorial"])

    def test_ambiguous_no_heading_preserved(self):
        self.assertFalse(evaluate_editorial_guard(AMBIGUOUS)["reject_editorial"])

    def test_english_unchanged(self):
        self.assertFalse(evaluate_editorial_guard("Land sale news from our correspondent")["reject_editorial"])

    def test_secondary_disagreement_preserved(self):
        self.assertFalse(evaluate_editorial_guard(ARTICLE, FORMAL)["reject_editorial"])

    def test_secondary_uncertain_preserved(self):
        self.assertFalse(evaluate_editorial_guard(ARTICLE, "")["reject_editorial"])
        self.assertFalse(evaluate_editorial_guard(ARTICLE, AMBIGUOUS)["reject_editorial"])

    def test_both_clear_editorial(self):
        self.assertTrue(evaluate_editorial_guard(ARTICLE, PRESS)["reject_editorial"])

    @patch("notices.services.classification_policy.detect_property_court_notice", return_value=COURT_NO)
    @patch("notices.services.classification_policy.detect_secured_property_notice", return_value=SECURED_NO)
    def test_policy_rejects_article_and_records_reason(self, secured, court):
        result = apply_classification_policy(ARTICLE, BASE)
        self.assertEqual(result["decision"], "REJECT")
        self.assertFalse(result["retain_candidate"])
        self.assertFalse(result["eligible_for_alert"])
        self.assertTrue(result["classification_policy"]["notice_intent_guard"]["reject_editorial"])
        self.assertEqual(BASE["decision"], "REVIEW")

    @patch("notices.services.classification_policy.detect_property_court_notice", return_value=COURT_NO)
    @patch("notices.services.classification_policy.detect_secured_property_notice", return_value=SECURED_NO)
    def test_policy_preserves_a_formal_notice(self, secured, court):
        result = apply_classification_policy(FORMAL, {"decision": "ACCEPT", "is_notice": True})
        self.assertEqual(result["decision"], "ACCEPT")
        self.assertTrue(result["requires_review"])
        self.assertFalse(result["eligible_for_alert"])

    @patch("notices.services.classification_policy.detect_property_court_notice", return_value=COURT_NO)
    @patch("notices.services.classification_policy.detect_secured_property_notice")
    def test_special_legal_recovery_takes_precedence(self, secured, court):
        secured.return_value = {
            "is_secured_property_notice": True,
            "notice_category": "SECURED_PROPERTY_NOTICE",
        }
        result = apply_classification_policy(ARTICLE, {"decision": "REJECT"})
        self.assertEqual(result["decision"], "REVIEW")
        self.assertTrue(result["retain_candidate"])
        self.assertTrue(result["classification_policy"]["recovered_candidate"])
        self.assertFalse(result["eligible_for_alert"])

    @patch("notices.services.classification_policy.detect_property_court_notice")
    @patch("notices.services.classification_policy.detect_secured_property_notice", return_value=SECURED_NO)
    def test_court_recovery_takes_precedence(self, secured, court):
        court.return_value = {
            "is_property_court_notice": True,
            "notice_category": "PROPERTY_COURT_NOTICE",
        }
        result = apply_classification_policy(ARTICLE, {"decision": "REJECT"})
        self.assertEqual(result["decision"], "REVIEW")
        self.assertTrue(result["retain_candidate"])
        self.assertFalse(result["eligible_for_alert"])


if __name__ == "__main__":
    unittest.main()
