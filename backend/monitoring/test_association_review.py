from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import (
    PermissionDenied,
    ValidationError,
)
from django.test import TestCase

from notices.models import Notice, NoticeEntity

from monitoring.models import NoticeAssociationReview

from monitoring.services.association_review import (
    approve_notice_associations,
)

from monitoring.services.association_fingerprint import (
    get_notice_evidence_fingerprint,
)


class AssociationReviewTests(TestCase):

    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="authorized_reviewer",
            is_staff=True,
        )

        permission = Permission.objects.get(
            content_type__app_label="monitoring",
            codename="verify_notice_associations",
        )

        self.admin.user_permissions.add(permission)

        self.notice = Notice.objects.create(
            title="Property Public Notice",
            notice_text="Survey 24/2 in Test Village.",
            status=Notice.Status.APPROVED,
        )

        self.survey = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="SURVEY_NUMBER",
            value="24/2",
            confidence="HIGH",
        )

        self.location = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type="LOCATION",
            value="Village: Test Village",
            confidence="HIGH",
        )

        self.assignments = [
            (self.survey.pk, "A"),
            (self.location.pk, "A"),
        ]

    def approve(self, **overrides):
        values = {
            "notice_id": self.notice.pk,
            "assignments": self.assignments,
            "administrator": self.admin,
            "expected_fingerprint":
                get_notice_evidence_fingerprint(
                    self.notice.pk
                ),
            "remarks": "Verified against newspaper notice.",
        }

        values.update(overrides)

        return approve_notice_associations(**values)

    def test_authorized_approval(self):
        review = self.approve()

        self.assertEqual(review.status, "APPROVED")
        self.assertEqual(review.version, 1)
        self.assertEqual(review.reviewed_by, self.admin)
        self.assertEqual(review.assignments.count(), 2)

    def test_history_recorded(self):
        review = self.approve()

        self.assertTrue(
            review.history.filter(
                action="APPROVED"
            ).exists()
        )

    def test_staff_without_permission_denied(self):
        user = get_user_model().objects.create_user(
            username="unauthorized_staff",
            is_staff=True,
        )

        with self.assertRaises(PermissionDenied):
            self.approve(administrator=user)

    def test_customer_denied(self):
        user = get_user_model().objects.create_user(
            username="customer",
        )

        with self.assertRaises(PermissionDenied):
            self.approve(administrator=user)

    def test_inactive_staff_denied(self):
        self.admin.is_active = False
        self.admin.save()

        with self.assertRaises(PermissionDenied):
            self.approve()

    def test_missing_administrator_denied(self):
        with self.assertRaises(PermissionDenied):
            self.approve(administrator=None)

    def test_pending_notice_blocked(self):
        self.notice.status = Notice.Status.NEEDS_REVIEW
        self.notice.save()

        with self.assertRaises(ValidationError):
            self.approve()

    def test_rejected_notice_blocked(self):
        self.notice.status = Notice.Status.REJECTED
        self.notice.save()

        with self.assertRaises(ValidationError):
            self.approve()

    def test_incomplete_assignment_blocked(self):
        with self.assertRaises(ValidationError):
            self.approve(
                assignments=[(self.survey.pk, "A")]
            )

    def test_duplicate_assignment_blocked(self):
        with self.assertRaises(ValidationError):
            self.approve(
                assignments=self.assignments + [
                    (self.survey.pk, "B")
                ]
            )

    def test_unknown_entity_blocked(self):
        with self.assertRaises(ValidationError):
            self.approve(
                assignments=self.assignments + [
                    (999999, "A")
                ]
            )

    def test_foreign_entity_blocked(self):
        other_notice = Notice.objects.create(
            title="Other notice",
            notice_text="Other property.",
        )

        entity = NoticeEntity.objects.create(
            notice=other_notice,
            entity_type="SURVEY_NUMBER",
            value="99",
        )

        with self.assertRaises(ValidationError):
            self.approve(
                assignments=self.assignments + [
                    (entity.pk, "B")
                ]
            )

    def test_empty_schedule_key_blocked(self):
        with self.assertRaises(ValidationError):
            self.approve(
                assignments=[
                    (self.survey.pk, ""),
                    (self.location.pk, "A"),
                ]
            )

    def test_stale_fingerprint_blocked(self):
        before = get_notice_evidence_fingerprint(
            self.notice.pk
        )

        NoticeEntity.objects.filter(
            pk=self.survey.pk
        ).update(value="24/3")

        with self.assertRaises(ValidationError):
            self.approve(
                expected_fingerprint=before
            )

    def test_repeated_approval_is_idempotent(self):
        first = self.approve()
        second = self.approve()

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            NoticeAssociationReview.objects.count(),
            1,
        )

    def test_new_version_supersedes_previous(self):
        first = self.approve()

        second = self.approve(
            assignments=[
                (self.survey.pk, "B"),
                (self.location.pk, "B"),
            ]
        )

        first.refresh_from_db()

        self.assertEqual(first.status, "SUPERSEDED")
        self.assertEqual(second.version, 2)
        self.assertEqual(second.status, "APPROVED")

    def test_multiple_schedules_preserved(self):
        review = self.approve(
            assignments=[
                (self.survey.pk, "A"),
                (self.location.pk, "B"),
            ]
        )

        self.assertEqual(
            set(
                review.assignments.values_list(
                    "schedule_key",
                    flat=True,
                )
            ),
            {"A", "B"},
        )

    def test_failure_rolls_back_approval(self):
        first = self.approve()

        with patch(
            "monitoring.services.association_review."
            "NoticeScheduleAssignment.save",
            side_effect=RuntimeError("Database failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.approve(
                    assignments=[
                        (self.survey.pk, "B"),
                        (self.location.pk, "B"),
                    ]
                )

        first.refresh_from_db()

        self.assertEqual(first.status, "APPROVED")

        self.assertEqual(
            NoticeAssociationReview.objects.count(),
            1,
        )

    def test_assignment_snapshots_preserved(self):
        review = self.approve()

        assignment = review.assignments.get(
            entity_id_snapshot=self.survey.pk
        )

        self.assertEqual(
            assignment.entity_value_snapshot,
            "24/2",
        )

        self.assertEqual(
            assignment.confidence_snapshot,
            "HIGH",
        )

    def test_empty_notice_blocked(self):
        self.notice.entities.all().delete()

        with self.assertRaises(ValidationError):
            self.approve(assignments=[])
