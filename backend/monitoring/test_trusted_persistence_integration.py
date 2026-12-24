from unittest.mock import patch

from django.test import TestCase

from matching import test_verified_associations as fixtures

from matching.models import (
    PropertyMatch,
    PropertyMatchEvidence,
)

from matching.services.verified_associations import (
    review_snapshot,
)

from monitoring.services.matching_persistence import (
    persist_monitoring_candidate,
)


class TrustedPersistenceIntegrationTests(TestCase):

    setUp = fixtures.VerifiedAssociationTests.setUp
    submit = fixtures.VerifiedAssociationTests.submit

    def persist(self):
        self.prop.refresh_from_db()
        self.notice.refresh_from_db()

        result = persist_monitoring_candidate(
            property=self.prop,
            notice=self.notice,
        )

        self.assertFalse(
            result["automatic_alert_allowed"]
        )

        return result

    def assert_no_match(self, expected_status):
        result = self.persist()

        self.assertEqual(
            result["status"],
            expected_status,
        )

        self.assertIsNone(result["match_id"])

        self.assertFalse(
            PropertyMatch.objects.exists()
        )

        self.assertFalse(
            PropertyMatchEvidence.objects.exists()
        )

    def test_verified_association_creates_match(self):
        review = self.submit()

        result = self.persist()

        self.assertEqual(result["status"], "CREATED")

        self.assertEqual(
            result["association_revision"],
            review.pk,
        )

        match = PropertyMatch.objects.get(
            pk=result["match_id"]
        )

        self.assertEqual(
            match.property_id,
            self.prop.pk,
        )

        self.assertEqual(
            match.notice_id,
            self.notice.pk,
        )

        self.assertEqual(
            match.review_status,
            "PENDING_REVIEW",
        )

        self.assertEqual(
            match.match_level,
            "STRONG",
        )

        self.assertEqual(match.match_score, 70)

    def test_missing_association_blocks_matching(self):
        self.assert_no_match("MANUAL_REVIEW")

    def test_revoked_association_blocks_matching(self):
        review = self.submit()

        self.submit(
            decision="REVOKED",
            assignments=[],
            expected_revision=review.pk,
        )

        self.assert_no_match("MANUAL_REVIEW")

    def test_changed_entity_blocks_matching(self):
        self.submit()

        self.notice.entities.update(
            source_text="Modified evidence"
        )

        self.assert_no_match("MANUAL_REVIEW")

    def test_deleted_entity_blocks_matching(self):
        self.submit()

        self.rows[0].delete()

        self.assert_no_match("MANUAL_REVIEW")

    def test_changed_notice_text_blocks_matching(self):
        self.submit()

        self.notice.notice_text = "Changed notice"

        self.notice.save()

        self.assert_no_match("MANUAL_REVIEW")

    def test_paused_property_blocks_matching(self):
        self.submit()

        self.prop.monitoring_status = "PAUSED"

        self.prop.save()

        self.assert_no_match("BLOCKED")

    def test_inactive_company_blocks_matching(self):
        self.submit()

        self.company.status = "INACTIVE"

        self.company.save()

        self.assert_no_match("BLOCKED")

    def test_pending_notice_blocks_matching(self):
        self.notice.status = "NEEDS_REVIEW"

        self.notice.save()

        self.assert_no_match("BLOCKED")

    def test_rejected_notice_blocks_matching(self):
        self.submit()

        self.notice.status = "REJECTED"

        self.notice.save()

        self.assert_no_match("BLOCKED")

    def test_repeated_execution_does_not_duplicate(self):
        self.submit()

        first = self.persist()

        self.assertEqual(first["status"], "CREATED")

        second = self.persist()

        self.assertEqual(
            second["status"],
            "MANUAL_REVIEW",
        )

        self.assertEqual(
            PropertyMatch.objects.count(),
            1,
        )

    def test_existing_match_preserves_evidence(self):
        self.submit()

        first = self.persist()

        match = PropertyMatch.objects.get(
            pk=first["match_id"]
        )

        original_evidence = list(
            match.evidence.order_by("pk").values()
        )

        result = self.persist()

        self.assertEqual(
            result["status"],
            "MANUAL_REVIEW",
        )

        self.assertEqual(
            list(match.evidence.order_by("pk").values()),
            original_evidence,
        )

    def test_multilingual_evidence_is_persisted(self):
        self.submit()

        result = self.persist()

        match = PropertyMatch.objects.get(
            pk=result["match_id"]
        )

        survey = match.evidence.get(
            field_name="SURVEY"
        )

        self.assertEqual(
            survey.property_identifier_id,
            self.identifier.pk,
        )

        self.assertEqual(
            survey.notice_entity_id,
            self.rows[0].pk,
        )

        self.assertEqual(
            survey.normalized_extracted_value,
            "24/2",
        )

        self.assertEqual(
            survey.source_text,
            "೨೪/೨",
        )

        village = match.evidence.get(
            field_name="village"
        )

        self.assertEqual(
            village.comparison_status,
            "ALIAS",
        )

    def test_automatic_alerts_remain_disabled(self):
        self.submit()

        result = self.persist()

        self.assertEqual(result["status"], "CREATED")

        self.assertFalse(
            result["automatic_alert_allowed"]
        )

    def test_evidence_failure_rolls_back_match(self):
        self.submit()

        with patch.object(
            PropertyMatchEvidence.objects,
            "bulk_create",
            side_effect=RuntimeError(
                "Simulated evidence failure"
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Simulated evidence failure",
            ):
                self.persist()

        self.assertFalse(
            PropertyMatch.objects.exists()
        )

        self.assertFalse(
            PropertyMatchEvidence.objects.exists()
        )

    def test_reapproval_after_evidence_change(self):
        self.submit()

        self.notice.entities.update(
            source_text="Rechecked newspaper evidence"
        )

        self.assert_no_match("MANUAL_REVIEW")

        self.snapshot = review_snapshot(
            notice_id=self.notice.pk,
            reviewer=self.user,
        )

        review = self.submit()

        result = self.persist()

        self.assertEqual(result["status"], "CREATED")

        self.assertEqual(
            result["association_revision"],
            review.pk,
        )

    def test_monitoring_provenance_saved(self):
        from monitoring.models import MonitoringMatchProvenance

        review = self.submit()

        result = self.persist()

        provenance = MonitoringMatchProvenance.objects.get(
            match_id=result["match_id"]
        )

        self.assertEqual(
            provenance.association_review_id,
            review.pk,
        )

        self.assertEqual(
            provenance.evidence_digest,
            review.evidence_digest,
        )

        self.assertEqual(
            provenance.assignments_snapshot,
            review.assignments,
        )

        self.assertEqual(
            provenance.property_snapshot["property_id"],
            self.prop.pk,
        )
