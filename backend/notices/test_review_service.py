from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from notices.models import Notice, ReviewHistory

from notices.services.review_service import (
    review_notice,
    NoticeReviewConflict,
)


class NoticeReviewServiceTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.admin = User.objects.create_user(
            username="review_admin",
            is_staff=True,
        )

        cls.second_admin = User.objects.create_user(
            username="second_review_admin",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="review_customer",
        )

        cls.notice = Notice.objects.create(
            title="Review safety test",
            status=Notice.Status.NEEDS_REVIEW,
        )

    def review(self, new_status, **kwargs):

        return review_notice(
            notice_id=self.notice.id,
            reviewer=kwargs.pop("reviewer", self.admin),
            new_status=new_status,
            **kwargs,
        )

    def test_approve_notice(self):

        result = self.review("APPROVED")

        self.assertEqual(result.status, "APPROVED")
        self.assertEqual(result.reviewed_by, self.admin)
        self.assertIsNotNone(result.reviewed_at)

    def test_reject_notice(self):

        result = self.review("REJECTED")

        self.assertEqual(result.status, "REJECTED")

    def test_approval_history(self):

        self.review(
            "APPROVED",
            comments="Checked original newspaper.",
        )

        history = ReviewHistory.objects.get(
            notice=self.notice
        )

        self.assertEqual(history.action, "APPROVED")
        self.assertEqual(
            history.previous_status,
            "NEEDS_REVIEW",
        )
        self.assertEqual(history.new_status, "APPROVED")
        self.assertEqual(history.reviewed_by, self.admin)

        self.assertEqual(
            history.comments,
            "Checked original newspaper.",
        )

    def test_rejection_history(self):

        self.review("REJECTED")

        history = ReviewHistory.objects.get(
            notice=self.notice
        )

        self.assertEqual(history.action, "REJECTED")
        self.assertEqual(history.new_status, "REJECTED")

    def test_duplicate_approval_blocked(self):

        self.review("APPROVED")

        with self.assertRaises(NoticeReviewConflict):
            self.review("APPROVED")

        self.assertEqual(
            self.notice.review_history.count(),
            1,
        )

    def test_conflicting_review_blocked(self):

        self.review("APPROVED")

        with self.assertRaises(NoticeReviewConflict):

            self.review(
                "REJECTED",
                reviewer=self.second_admin,
            )

        self.notice.refresh_from_db()

        self.assertEqual(self.notice.status, "APPROVED")
        self.assertEqual(self.notice.reviewed_by, self.admin)

        self.assertEqual(
            self.notice.review_history.count(),
            1,
        )

    def test_rejected_notice_cannot_be_approved(self):

        self.review("REJECTED")

        with self.assertRaises(NoticeReviewConflict):
            self.review("APPROVED")

    def test_invalid_status(self):

        with self.assertRaises(ValueError):
            self.review("INVALID")

    def test_customer_review_denied(self):

        with self.assertRaises(PermissionError):

            self.review(
                "APPROVED",
                reviewer=self.customer,
            )

    def test_invalid_comments(self):

        with self.assertRaises(ValueError):
            self.review("APPROVED", comments=[])

    def test_excessive_comments(self):

        with self.assertRaises(ValueError):
            self.review("APPROVED", comments="a" * 5001)

    def test_history_failure_rolls_back_review(self):

        with patch(
            "notices.services.review_service."
            "ReviewHistory.objects.create",
            side_effect=RuntimeError("Simulated failure"),
        ):

            with self.assertRaises(RuntimeError):
                self.review("APPROVED")

        self.notice.refresh_from_db()

        self.assertEqual(
            self.notice.status,
            "NEEDS_REVIEW",
        )

        self.assertIsNone(self.notice.reviewed_by)
        self.assertIsNone(self.notice.reviewed_at)

        self.assertFalse(
            self.notice.review_history.exists()
        )


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import TransactionTestCase


class ConcurrentNoticeReviewTests(TransactionTestCase):

    def test_simultaneous_conflicting_reviews(self):

        notice = Notice.objects.create(
            title="Concurrent review test",
            status="NEEDS_REVIEW",
        )

        admin_one = User.objects.create_user(
            username="concurrent_admin_one",
            is_staff=True,
        )

        admin_two = User.objects.create_user(
            username="concurrent_admin_two",
            is_staff=True,
        )

        barrier = Barrier(2)

        def execute_review(admin_id, new_status):

            try:

                admin = User.objects.get(pk=admin_id)

                barrier.wait(timeout=10)

                review_notice(
                    notice_id=notice.id,
                    reviewer=admin,
                    new_status=new_status,
                )

                return "SUCCESS"

            except NoticeReviewConflict:

                return "CONFLICT"

            finally:

                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:

            first = executor.submit(
                execute_review,
                admin_one.id,
                "APPROVED",
            )

            second = executor.submit(
                execute_review,
                admin_two.id,
                "REJECTED",
            )

            results = [
                first.result(timeout=30),
                second.result(timeout=30),
            ]

        self.assertCountEqual(
            results,
            ["SUCCESS", "CONFLICT"],
        )

        notice.refresh_from_db()

        history = ReviewHistory.objects.get(
            notice=notice
        )

        self.assertEqual(
            history.new_status,
            notice.status,
        )

        self.assertEqual(
            history.reviewed_by_id,
            notice.reviewed_by_id,
        )

        self.assertEqual(
            notice.review_history.count(),
            1,
        )
