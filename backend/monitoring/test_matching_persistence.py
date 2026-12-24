from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from monitoring.services.matching_persistence import (
    persist_monitoring_candidate,
)


MODULE = "monitoring.services.matching_persistence"


class MonitoringPersistenceTests(TestCase):

    def setUp(self):
        provenance_patch = patch(
            f"{MODULE}.record_match_provenance"
        )
        self.provenance = provenance_patch.start()
        self.addCleanup(provenance_patch.stop)

        self.property = SimpleNamespace(pk=1)

        self.notice = SimpleNamespace(
            pk=2,
            status="APPROVED",
        )

        self.eligibility = patch(
            f"{MODULE}.is_property_still_eligible",
            return_value=True,
        )

        self.eligible = self.eligibility.start()
        self.addCleanup(self.eligibility.stop)

        self.writer_patch = patch(
            f"{MODULE}.persist_verified_match"
        )

        self.writer = self.writer_patch.start()
        self.addCleanup(self.writer_patch.stop)

        self.writer.return_value = {
            "status": "CREATED",
            "reason": "Pending administrator review",
            "match_id": 50,
            "association_revision": 7,
            "automatic_alert_allowed": False,
        }

    def persist(self):
        return persist_monitoring_candidate(
            property=self.property,
            notice=self.notice,
        )

    def test_reuses_verified_matching_service(self):
        result = self.persist()

        self.writer.assert_called_once_with(
            property_id=1,
            notice_id=2,
        )

        self.assertEqual(result["status"], "CREATED")
        self.assertEqual(result["match_id"], 50)

    def test_caller_supplied_associations_rejected(self):
        with self.assertRaises(TypeError):
            persist_monitoring_candidate(
                property=self.property,
                notice=self.notice,
                verified_associations=[(10, "A")],
            )

        self.writer.assert_not_called()

    def test_missing_verified_associations(self):
        self.writer.return_value = {
            "status": "MANUAL_REVIEW",
            "reason": "Current verified associations required",
            "match_id": None,
            "automatic_alert_allowed": False,
        }

        result = self.persist()

        self.assertEqual(result["status"], "MANUAL_REVIEW")
        self.assertIsNone(result["match_id"])

    def test_pending_notice_blocked(self):
        self.notice.status = "NEEDS_REVIEW"

        self.assertEqual(
            self.persist()["status"],
            "BLOCKED",
        )

        self.writer.assert_not_called()

    def test_rejected_notice_blocked(self):
        self.notice.status = "REJECTED"

        self.assertEqual(
            self.persist()["status"],
            "BLOCKED",
        )

        self.writer.assert_not_called()

    def test_ineligible_property_blocked(self):
        self.eligible.return_value = False

        self.assertEqual(
            self.persist()["status"],
            "BLOCKED",
        )

        self.writer.assert_not_called()

    def test_existing_match_requires_revision_validation(self):
        self.writer.return_value["status"] = "EXISTS"

        result = self.persist()

        self.assertEqual(result["status"], "MANUAL_REVIEW")
        self.assertIsNone(result["match_id"])
        self.assertFalse(result["automatic_alert_allowed"])

    def test_association_revision_preserved(self):
        result = self.persist()

        self.assertEqual(
            result["association_revision"],
            7,
        )

    def test_manual_review_preserved(self):
        self.writer.return_value = {
            "status": "MANUAL_REVIEW",
            "reason": "Ambiguous evidence",
            "match_id": None,
            "automatic_alert_allowed": False,
        }

        self.assertEqual(
            self.persist()["status"],
            "MANUAL_REVIEW",
        )

    def test_skipped_result_preserved(self):
        self.writer.return_value = {
            "status": "SKIPPED",
            "reason": "No eligible property match",
            "match_id": None,
            "automatic_alert_allowed": False,
        }

        self.assertEqual(
            self.persist()["status"],
            "SKIPPED",
        )

    def test_blocked_result_preserved(self):
        self.writer.return_value = {
            "status": "BLOCKED",
            "reason": "Inactive property",
            "match_id": None,
            "automatic_alert_allowed": False,
        }

        self.assertEqual(
            self.persist()["status"],
            "BLOCKED",
        )

    def test_automatic_alert_disabled(self):
        self.writer.return_value[
            "automatic_alert_allowed"
        ] = True

        self.assertFalse(
            self.persist()["automatic_alert_allowed"]
        )

    def test_persistence_failure_propagates(self):
        self.writer.side_effect = RuntimeError(
            "Database failure"
        )

        with self.assertRaises(RuntimeError):
            self.persist()

    def test_unsaved_property_blocked(self):
        self.property.pk = None

        self.assertEqual(
            self.persist()["status"],
            "BLOCKED",
        )

        self.writer.assert_not_called()

    def test_unsaved_notice_blocked(self):
        self.notice.pk = None

        self.assertEqual(
            self.persist()["status"],
            "BLOCKED",
        )

        self.writer.assert_not_called()
