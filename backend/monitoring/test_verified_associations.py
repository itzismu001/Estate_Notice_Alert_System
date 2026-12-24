from django.test import TestCase

from notices.models import Notice, NoticeEntity

from monitoring import test_association_review

from monitoring.services.verified_associations import (
    get_verified_associations,
)


class VerifiedAssociationTests(TestCase):

    setUp = test_association_review.AssociationReviewTests.setUp
    approve = test_association_review.AssociationReviewTests.approve

    def retrieve(self):
        return get_verified_associations(
            self.notice.pk
        )

    def assert_blocked(self, reason):
        result = self.retrieve()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], reason)
        self.assertEqual(
            result["verified_associations"], []
        )
        self.assertFalse(
            result["automatic_alert_allowed"]
        )

    def test_missing_approval_blocked(self):
        self.assert_blocked(
            "NO_APPROVED_ASSOCIATION"
        )

    def test_current_associations_retrieved(self):
        review = self.approve()

        result = self.retrieve()

        self.assertEqual(result["status"], "READY")
        self.assertEqual(
            result["review_id"], review.pk
        )
        self.assertEqual(
            len(result["verified_associations"]), 2
        )

    def test_matching_contract_format(self):
        self.approve(
            assignments=[
                (self.survey.pk, "A"),
                (self.location.pk, "A"),
            ]
        )

        result = self.retrieve()

        self.assertEqual(
            set(result["verified_associations"]),
            {
                (self.survey.pk, "A"),
                (self.location.pk, "A"),
            }
        )

    def test_multiple_schedules_preserved(self):
        self.approve(
            assignments=[
                (self.survey.pk, "A"),
                (self.location.pk, "B"),
            ]
        )

        result = self.retrieve()

        self.assertEqual(
            set(result["verified_associations"]),
            {
                (self.survey.pk, "A"),
                (self.location.pk, "B"),
            }
        )

    def test_stale_evidence_blocked(self):
        self.approve()

        NoticeEntity.objects.filter(
            pk=self.survey.pk
        ).update(value="24/3")

        self.assert_blocked("EVIDENCE_CHANGED")

    def test_rejected_notice_blocked(self):
        self.approve()

        Notice.objects.filter(
            pk=self.notice.pk
        ).update(status=Notice.Status.REJECTED)

        self.assert_blocked("NOTICE_NOT_APPROVED")

    def test_modified_assignment_blocked(self):
        review = self.approve()

        review.assignments.filter(
            entity_id_snapshot=self.survey.pk
        ).update(schedule_key="CHANGED")

        self.assert_blocked(
            "SCHEDULE_ASSIGNMENTS_CHANGED"
        )

    def test_latest_approval_retrieved(self):
        first = self.approve()

        second = self.approve(
            assignments=[
                (self.survey.pk, "B"),
                (self.location.pk, "B"),
            ]
        )

        result = self.retrieve()

        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(
            result["review_id"], second.pk
        )

    def test_review_metadata_preserved(self):
        review = self.approve()

        result = self.retrieve()

        self.assertEqual(
            result["review_version"],
            review.version,
        )

        self.assertEqual(
            result["evidence_fingerprint"],
            review.evidence_fingerprint,
        )

    def test_retrieval_is_idempotent(self):
        self.approve()

        first = self.retrieve()
        second = self.retrieve()

        self.assertEqual(first, second)

    def test_retrieval_does_not_change_history(self):
        review = self.approve()

        count = review.history.count()

        self.retrieve()
        self.retrieve()

        self.assertEqual(
            review.history.count(), count
        )

    def test_automatic_alert_disabled(self):
        self.approve()

        result = self.retrieve()

        self.assertFalse(
            result["automatic_alert_allowed"]
        )
