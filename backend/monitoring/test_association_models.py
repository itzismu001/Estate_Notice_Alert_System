from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from notices.models import Notice, NoticeEntity

from monitoring.models import (
    NoticeAssociationReview,
    NoticeScheduleAssignment,
    NoticeAssociationHistory,
)


class AssociationModelTests(TestCase):

    def setUp(self):
        self.reviewer = get_user_model().objects.create_user(
            username="association_reviewer",
            is_staff=True,
        )

        self.notice = Notice.objects.create(
            title="Test Public Notice",
            notice_text="Property survey number 24/2.",
            status=Notice.Status.APPROVED,
        )

        self.entity = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type=NoticeEntity.EntityType.SURVEY_NUMBER,
            value="24/2",
            confidence=Notice.Confidence.HIGH,
            source_text="Survey number 24/2",
        )

        self.review = NoticeAssociationReview.objects.create(
            notice=self.notice,
            version=1,
        )

    def create_assignment(self, **overrides):
        values = {
            "review": self.review,
            "entity": self.entity,
            "entity_id_snapshot": self.entity.pk,
            "schedule_key": "A",
            "entity_type_snapshot": self.entity.entity_type,
            "entity_value_snapshot": self.entity.value,
            "confidence_snapshot": self.entity.confidence,
            "source_text_snapshot": self.entity.source_text,
        }

        values.update(overrides)

        assignment = NoticeScheduleAssignment(**values)
        assignment.full_clean()
        assignment.save()

        return assignment

    def approve_review(self):
        self.review.status = "APPROVED"
        self.review.reviewed_by = self.reviewer
        self.review.reviewed_at = timezone.now()
        self.review.evidence_fingerprint = "a" * 64
        self.review.save()

    def test_default_draft_status(self):
        self.assertEqual(self.review.status, "DRAFT")

    def test_duplicate_review_version_blocked(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NoticeAssociationReview.objects.create(
                    notice=self.notice,
                    version=1,
                )

    def test_multiple_review_versions_allowed(self):
        NoticeAssociationReview.objects.create(
            notice=self.notice,
            version=2,
        )

        self.assertEqual(
            self.notice.association_reviews.count(),
            2,
        )

    def test_zero_version_blocked(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NoticeAssociationReview.objects.create(
                    notice=self.notice,
                    version=0,
                )

    def test_only_one_approved_review(self):
        self.approve_review()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NoticeAssociationReview.objects.create(
                    notice=self.notice,
                    version=2,
                    status="APPROVED",
                    reviewed_by=self.reviewer,
                    reviewed_at=timezone.now(),
                    evidence_fingerprint="b" * 64,
                )

    def test_approval_requires_fingerprint(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NoticeAssociationReview.objects.create(
                    notice=self.notice,
                    version=2,
                    status="APPROVED",
                    reviewed_at=timezone.now(),
                    reviewed_by=self.reviewer,
                )

    def test_approval_requires_timestamp(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NoticeAssociationReview.objects.create(
                    notice=self.notice,
                    version=2,
                    status="APPROVED",
                    evidence_fingerprint="a" * 64,
                    reviewed_by=self.reviewer,
                )

    def test_valid_assignment(self):
        assignment = self.create_assignment()

        self.assertEqual(assignment.schedule_key, "A")
        self.assertEqual(
            assignment.entity_value_snapshot,
            "24/2",
        )

    def test_duplicate_entity_assignment_blocked(self):
        assignment = self.create_assignment()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NoticeScheduleAssignment.objects.create(
                    review=self.review,
                    entity=self.entity,
                    entity_id_snapshot=self.entity.pk,
                    schedule_key="B",
                    entity_type_snapshot=assignment.entity_type_snapshot,
                    entity_value_snapshot="24/2",
                    confidence_snapshot="HIGH",
                )

    def test_foreign_notice_entity_rejected(self):
        other_notice = Notice.objects.create(
            title="Another notice",
            notice_text="Survey number 99.",
        )

        other_entity = NoticeEntity.objects.create(
            notice=other_notice,
            entity_type="SURVEY_NUMBER",
            value="99",
        )

        with self.assertRaises(ValidationError):
            self.create_assignment(
                entity=other_entity,
                entity_id_snapshot=other_entity.pk,
            )

    def test_snapshot_id_mismatch_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_assignment(
                entity_id_snapshot=self.entity.pk + 100,
            )

    def test_empty_schedule_key_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_assignment(schedule_key="")

    def test_whitespace_schedule_key_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_assignment(schedule_key="   ")

    def test_entity_deletion_preserves_snapshot(self):
        assignment = self.create_assignment()
        entity_id = self.entity.pk

        self.entity.delete()
        assignment.refresh_from_db()

        self.assertIsNone(assignment.entity_id)
        self.assertEqual(
            assignment.entity_id_snapshot,
            entity_id,
        )
        self.assertEqual(
            assignment.entity_value_snapshot,
            "24/2",
        )

    def test_entity_update_preserves_snapshot(self):
        assignment = self.create_assignment()

        NoticeEntity.objects.filter(
            pk=self.entity.pk
        ).update(value="24/3")

        assignment.refresh_from_db()

        self.assertEqual(
            assignment.entity_value_snapshot,
            "24/2",
        )

    def test_notice_deletion_protected(self):
        with self.assertRaises(ProtectedError):
            self.notice.delete()

    def test_review_deletion_protected(self):
        self.create_assignment()

        with self.assertRaises(ProtectedError):
            self.review.delete()

    def test_history_creation(self):
        history = NoticeAssociationHistory.objects.create(
            review=self.review,
            administrator=self.reviewer,
            action="CREATED",
            previous_status="",
            new_status="DRAFT",
            remarks="Initial schedule assignment",
            snapshot={"version": 1},
        )

        self.assertEqual(history.review_id, self.review.pk)
        self.assertEqual(history.snapshot["version"], 1)

    def test_history_protects_review(self):
        NoticeAssociationHistory.objects.create(
            review=self.review,
            action="CREATED",
            new_status="DRAFT",
        )

        with self.assertRaises(ProtectedError):
            self.review.delete()

    def test_custom_verification_permission_exists(self):
        self.assertTrue(
            Permission.objects.filter(
                content_type__app_label="monitoring",
                codename="verify_notice_associations",
            ).exists()
        )

    def test_staff_not_automatically_authorized(self):
        self.assertFalse(
            self.reviewer.has_perm(
                "monitoring.verify_notice_associations"
            )
        )
