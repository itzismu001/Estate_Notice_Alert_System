from django.test import TestCase

from notices.models import Notice, NoticeEntity

from monitoring import test_association_review

from monitoring.services.association_integrity import (
    check_association_integrity,
    inspect_notice_associations,
)


class AssociationIntegrityTests(TestCase):

    setUp = test_association_review.AssociationReviewTests.setUp
    approve = test_association_review.AssociationReviewTests.approve

    def assert_invalid(self, review, reason):
        review.refresh_from_db()

        result = check_association_integrity(review)

        self.assertFalse(result["valid"])
        self.assertEqual(result["reason"], reason)
        self.assertFalse(result["automatic_alert_allowed"])

    def test_current_association_valid(self):
        review = self.approve()

        result = check_association_integrity(review)

        self.assertTrue(result["valid"])
        self.assertEqual(result["reason"], "CURRENT")

    def test_missing_approval(self):
        result = inspect_notice_associations(
            self.notice.pk
        )

        self.assertFalse(result["valid"])
        self.assertEqual(
            result["reason"],
            "NO_APPROVED_ASSOCIATION",
        )

    def test_entity_value_changed(self):
        review = self.approve()

        NoticeEntity.objects.filter(
            pk=self.survey.pk
        ).update(value="24/3")

        self.assert_invalid(review, "EVIDENCE_CHANGED")

    def test_entity_added(self):
        review = self.approve()

        NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="PLOT_NUMBER",
            value="100",
        )

        self.assert_invalid(review, "EVIDENCE_CHANGED")

    def test_entity_deleted(self):
        review = self.approve()

        self.survey.delete()

        self.assert_invalid(review, "EVIDENCE_CHANGED")

    def test_notice_rejected(self):
        review = self.approve()

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(status=Notice.Status.REJECTED)

        self.assert_invalid(
            review,
            "NOTICE_NOT_APPROVED",
        )

    def test_notice_text_changed(self):
        review = self.approve()

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(notice_text="Corrected notice.")

        self.assert_invalid(review, "EVIDENCE_CHANGED")

    def test_confidence_changed(self):
        review = self.approve()

        NoticeEntity.objects.filter(
            pk=self.survey.pk
        ).update(confidence="LOW")

        self.assert_invalid(review, "EVIDENCE_CHANGED")

    def test_schedule_assignment_changed(self):
        review = self.approve()

        review.assignments.filter(
            entity_id_snapshot=self.survey.pk
        ).update(schedule_key="B")

        self.assert_invalid(
            review,
            "SCHEDULE_ASSIGNMENTS_CHANGED",
        )

    def test_assignment_deleted(self):
        review = self.approve()

        review.assignments.filter(
            entity_id_snapshot=self.survey.pk
        ).delete()

        self.assert_invalid(
            review,
            "INCOMPLETE_ASSIGNMENTS",
        )

    def test_assignment_snapshot_changed(self):
        review = self.approve()

        review.assignments.filter(
            entity_id_snapshot=self.survey.pk
        ).update(entity_value_snapshot="999")

        self.assert_invalid(
            review,
            "ASSIGNMENT_EVIDENCE_CHANGED",
        )

    def test_review_snapshot_changed(self):
        review = self.approve()

        review.evidence_snapshot["title"] = "Changed title"

        review.save(
            update_fields=["evidence_snapshot"]
        )

        self.assert_invalid(review, "SNAPSHOT_CHANGED")

    def test_superseded_review_invalid(self):
        first = self.approve()

        self.approve(
            assignments=[
                (self.survey.pk, "B"),
                (self.location.pk, "B"),
            ]
        )

        self.assert_invalid(
            first,
            "REVIEW_NOT_APPROVED",
        )

    def test_reapproval_after_correction(self):
        first = self.approve()

        NoticeEntity.objects.filter(
            pk=self.survey.pk
        ).update(value="24/3")

        second = self.approve()

        self.assertNotEqual(first.pk, second.pk)

        result = inspect_notice_associations(
            self.notice.pk
        )

        self.assertTrue(result["valid"])
        self.assertEqual(result["review_id"], second.pk)

    def test_integrity_check_does_not_change_history(self):
        review = self.approve()

        history_count = review.history.count()

        check_association_integrity(review)
        check_association_integrity(review)

        self.assertEqual(
            review.history.count(),
            history_count,
        )

    def test_automatic_alert_remains_disabled(self):
        review = self.approve()

        result = check_association_integrity(review)

        self.assertFalse(
            result["automatic_alert_allowed"]
        )
