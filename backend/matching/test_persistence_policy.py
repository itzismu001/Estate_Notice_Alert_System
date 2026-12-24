from types import SimpleNamespace

from django.test import SimpleTestCase

from matching.services.persistence_policy import (
    evaluate_persistence_eligibility,
)


class PersistencePolicyTests(SimpleTestCase):

    def setUp(self):

        self.record = SimpleNamespace(
            pk=1,
            monitoring_status="ACTIVE",
        )

        self.notice = SimpleNamespace(
            pk=204,
            status="APPROVED",
        )

    def schedule(self, decision="STRONG", score=90):

        return {
            "schedule_key": "A",
            "comparison": {
                "decision": decision,
                "matched_identifiers": [
                    {"entity_id": 256}
                ],
            },
            "scoring": {
                "decision": decision,
                "match_score": score,
            },
            "unmapped_entities": [],
        }

    def evaluate(self, schedules, **changes):

        evaluation = {
            "property_id": 1,
            "notice_id": 204,
            "status": "EVALUATED",
            "schedule_count": len(schedules),
            "schedules": schedules,
        }

        evaluation.update(changes)

        result = evaluate_persistence_eligibility(
            registered_property=self.record,
            notice=self.notice,
            evaluation=evaluation,
        )

        self.assertFalse(result["automatic_alert_allowed"])

        return result

    def test_strong_match(self):

        result = self.evaluate([self.schedule()])

        self.assertTrue(result["can_persist"])
        self.assertTrue(result["requires_review"])

    def test_potential_match(self):

        result = self.evaluate([
            self.schedule("POTENTIAL", 40)
        ])

        self.assertEqual(result["status"], "READY")

    def test_conflicting_match(self):

        result = self.evaluate([
            self.schedule("CONFLICT", 39)
        ])

        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["requires_review"])

    def test_no_match(self):

        result = self.evaluate([
            self.schedule("NO_MATCH", 0)
        ])

        self.assertEqual(result["status"], "SKIPPED")

    def test_insufficient_match(self):

        result = self.evaluate([
            self.schedule("INSUFFICIENT", 29)
        ])

        self.assertEqual(result["status"], "SKIPPED")

    def test_ambiguous_match(self):

        result = self.evaluate([
            self.schedule("AMBIGUOUS", 39)
        ])

        self.assertEqual(result["status"], "MANUAL_REVIEW")

    def test_inactive_property(self):

        self.record.monitoring_status = "PAUSED"

        result = self.evaluate([self.schedule()])

        self.assertEqual(result["status"], "BLOCKED")

    def test_archived_property(self):

        self.record.monitoring_status = "ARCHIVED"

        result = self.evaluate([self.schedule()])

        self.assertFalse(result["can_persist"])

    def test_unapproved_notice(self):

        self.notice.status = "NEEDS_REVIEW"

        result = self.evaluate([self.schedule()])

        self.assertEqual(result["status"], "BLOCKED")

    def test_rejected_notice(self):

        self.notice.status = "REJECTED"

        result = self.evaluate([self.schedule()])

        self.assertFalse(result["can_persist"])

    def test_multiple_matching_schedules(self):

        second = self.schedule()
        second["schedule_key"] = "B"

        result = self.evaluate([
            self.schedule(),
            second,
        ])

        self.assertEqual(result["status"], "MANUAL_REVIEW")

    def test_one_relevant_schedule(self):

        second = self.schedule("NO_MATCH", 0)
        second["schedule_key"] = "B"

        result = self.evaluate([
            self.schedule(),
            second,
        ])

        self.assertTrue(result["can_persist"])

    def test_missing_association(self):

        result = self.evaluate(
            [],
            status="ASSOCIATION_REQUIRED",
        )

        self.assertEqual(result["status"], "MANUAL_REVIEW")

    def test_wrong_property(self):

        result = self.evaluate(
            [self.schedule()],
            property_id=999,
        )

        self.assertEqual(result["status"], "BLOCKED")

    def test_wrong_notice(self):

        result = self.evaluate(
            [self.schedule()],
            notice_id=999,
        )

        self.assertEqual(result["status"], "BLOCKED")

    def test_excessive_score(self):

        result = self.evaluate([
            self.schedule(score=101)
        ])

        self.assertFalse(result["can_persist"])

    def test_negative_score(self):

        result = self.evaluate([
            self.schedule(score=-1)
        ])

        self.assertFalse(result["can_persist"])

    def test_missing_identifier_evidence(self):

        schedule = self.schedule()
        schedule["comparison"]["matched_identifiers"] = []

        result = self.evaluate([schedule])

        self.assertEqual(result["status"], "BLOCKED")

    def test_unmapped_evidence(self):

        schedule = self.schedule()
        schedule["unmapped_entities"] = [
            {"entity_id": 999}
        ]

        result = self.evaluate([schedule])

        self.assertEqual(result["status"], "MANUAL_REVIEW")

    def test_inconsistent_scoring(self):

        schedule = self.schedule()
        schedule["scoring"]["decision"] = "NO_MATCH"

        result = self.evaluate([schedule])

        self.assertEqual(result["status"], "BLOCKED")
