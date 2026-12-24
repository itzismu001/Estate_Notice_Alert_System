from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from monitoring.services.matching_persistence import (
    persist_monitoring_candidate,
)


MODULE = "monitoring.services.matching_persistence"


class MonitoringPersistenceTests(SimpleTestCase):

    def setUp(self):
        self.property = SimpleNamespace(pk=1)

        self.notice = SimpleNamespace(
            pk=2,
            status="APPROVED",
        )

        self.associations = [
            (10, "A"),
            (11, "A"),
        ]

        self.eligibility = patch(
            f"{MODULE}.is_property_still_eligible",
            return_value=True,
        )

        self.eligible = self.eligibility.start()
        self.addCleanup(self.eligibility.stop)

        self.writer_patch = patch(
            f"{MODULE}.persist_property_match"
        )

        self.writer = self.writer_patch.start()
        self.addCleanup(self.writer_patch.stop)

        self.writer.return_value = {
            "status": "CREATED",
            "reason": "Pending administrator review",
            "match_id": 50,
            "automatic_alert_allowed": False,
        }

    def persist(self):
        return persist_monitoring_candidate(
            property=self.property,
            notice=self.notice,
            verified_associations=self.associations,
        )

    def test_reuses_matching_persistence_service(self):
        result = self.persist()

        self.writer.assert_called_once_with(
            property_id=1,
            notice_id=2,
            verified_associations=self.associations,
        )

        self.assertEqual(result["status"], "CREATED")
        self.assertEqual(result["match_id"], 50)

    def test_missing_associations(self):
        self.associations = []

        result = self.persist()

        self.assertEqual(result["status"], "MANUAL_REVIEW")
        self.writer.assert_not_called()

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

    def test_existing_match_preserved(self):
        self.writer.return_value["status"] = "EXISTS"

        self.assertEqual(
            self.persist()["status"],
            "EXISTS",
        )

    def test_manual_review_preserved(self):
        self.writer.return_value["status"] = "MANUAL_REVIEW"
        self.writer.return_value["match_id"] = None

        self.assertEqual(
            self.persist()["status"],
            "MANUAL_REVIEW",
        )

    def test_skipped_result_preserved(self):
        self.writer.return_value["status"] = "SKIPPED"
        self.writer.return_value["match_id"] = None

        self.assertEqual(
            self.persist()["status"],
            "SKIPPED",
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
