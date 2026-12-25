from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient

from notices.models import Notice, ReviewHistory


class NewspaperReviewAPITests(TestCase):

    @classmethod
    def setUpTestData(cls):

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.manager = User.objects.create_user(
            username="notice_review_manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="notice_review_employee",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="notice_review_customer",
        )

        cls.manager.groups.add(
            Group.objects.get(
                name="EstateGuard Managers"
            )
        )

        cls.employee.groups.add(
            Group.objects.get(
                name="EstateGuard Employees"
            )
        )

        cls.notice = Notice.objects.create(
            title="Synthetic property notice",
            notice_type="PROPERTY_COURT_NOTICE",
            notice_text="Fictional text for automated testing.",
            summary="Synthetic test notice.",
            confidence="LOW",
            status=Notice.Status.NEEDS_REVIEW,
        )

    def setUp(self):

        self.client = APIClient()

        self.base = (
            f"/api/v1/internal/notices/"
            f"{self.notice.pk}/"
        )

    def review(self, status="APPROVED", timestamp=None):

        return self.client.post(
            self.base + "review/",
            {
                "new_status": status,
                "comments": "Synthetic review validation.",
                "expected_updated_at": (
                    timestamp
                    or self.notice.updated_at.isoformat()
                ),
            },
            format="json",
        )

    def test_manager_approves_notice(self):

        self.client.force_login(self.manager)

        response = self.review()

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.notice.refresh_from_db()

        self.assertEqual(self.notice.status, "APPROVED")
        self.assertEqual(
            self.notice.reviewed_by_id,
            self.manager.pk,
        )

        self.assertTrue(
            ReviewHistory.objects.filter(
                notice=self.notice,
                reviewed_by=self.manager,
                action="APPROVED",
            ).exists()
        )

    def test_manager_rejects_notice(self):

        self.client.force_login(self.manager)

        response = self.review("REJECTED")

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.notice.refresh_from_db()

        self.assertEqual(self.notice.status, "REJECTED")

    def test_employee_review_denied(self):

        self.client.force_login(self.employee)

        response = self.review()

        self.assertEqual(response.status_code, 403)

        self.notice.refresh_from_db()

        self.assertEqual(
            self.notice.status,
            "NEEDS_REVIEW",
        )

    def test_customer_review_denied(self):

        self.client.force_login(self.customer)

        response = self.review()

        self.assertEqual(response.status_code, 403)

    def test_employee_permission_escalation_denied(self):

        self.employee.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="notices",
                codename="change_notice",
            )
        )

        self.client.force_login(self.employee)

        response = self.review()

        self.assertEqual(response.status_code, 403)

    def test_manager_without_review_permission_denied(self):

        group = self.manager.groups.get(
            name="EstateGuard Managers"
        )

        group.permissions.remove(
            Permission.objects.get(
                content_type__app_label="notices",
                codename="change_notice",
            )
        )

        self.client.force_login(self.manager)

        response = self.review()

        self.assertEqual(response.status_code, 403)

    def test_stale_timestamp_rejected(self):

        self.client.force_login(self.manager)

        timestamp = (
            self.notice.updated_at
            - timedelta(days=1)
        ).isoformat()

        response = self.review(
            timestamp=timestamp,
        )

        self.assertEqual(response.status_code, 409)

    def test_repeated_approval_rejected(self):

        self.client.force_login(self.manager)

        response = self.review()

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.notice.refresh_from_db()

        response = self.review()

        self.assertEqual(response.status_code, 409)

        self.assertEqual(
            ReviewHistory.objects.filter(
                notice=self.notice
            ).count(),
            1,
        )

    def test_empty_review_comments_rejected(self):

        self.client.force_login(self.manager)

        response = self.client.post(
            self.base + "review/",
            {
                "new_status": "APPROVED",
                "comments": "",
                "expected_updated_at": (
                    self.notice.updated_at.isoformat()
                ),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_employee_missing_crop_returns_404(self):

        self.client.force_login(self.employee)

        response = self.client.get(
            self.base + "pages/999999999/crop/"
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_crop_access_denied(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            self.base + "pages/999999999/crop/"
        )

        self.assertEqual(response.status_code, 403)
