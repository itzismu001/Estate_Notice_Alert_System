"""Web OCR is a manager-only, CSRF-protected, read-only operation."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from companies.secondary_ocr_api import InternalSecondaryOCRPreviewView
from companies.services.internal_roles import MANAGER_GROUP, EMPLOYEE_GROUP
from notices.models import Notice, NoticeEntity
from notices.services.secondary_ocr_slot import OCRPreviewBusy


URL = "/api/v1/internal/notices/57/pages/57/secondary-ocr/"
API = "companies.secondary_ocr_api"


@override_settings(ESTATEGUARD_SECONDARY_OCR_WEB_PREVIEW_ENABLED=True)
class SecondaryOCRAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(
            username="ocr_manager", password="test-only", is_staff=True,
        )
        cls.employee = User.objects.create_user(
            username="ocr_employee", password="test-only", is_staff=True,
        )
        cls.customer = User.objects.create_user(username="ocr_customer", password="test-only")
        cls.owner = User.objects.create_superuser(
            username="ocr_owner", email="owner@example.invalid", password="test-only",
        )
        cls.manager.groups.add(Group.objects.get_or_create(name=MANAGER_GROUP)[0])
        cls.employee.groups.add(Group.objects.get_or_create(name=EMPLOYEE_GROUP)[0])
        for permission in set(InternalSecondaryOCRPreviewView.required_permissions):
            app_label, codename = permission.split(".", 1)
            record = Permission.objects.get(content_type__app_label=app_label, codename=codename)
            cls.manager.user_permissions.add(record)
            # Direct grants must not elevate an employee's authorized role.
            cls.employee.user_permissions.add(record)

    def setUp(self):
        self.client = APIClient()
        self.now = timezone.now()
        self.payload = {"expected_updated_at": self.now.isoformat()}
        self.page = SimpleNamespace(
            pk=57, notice_id=57, notice=SimpleNamespace(updated_at=self.now),
            document_page_id=8, coordinate_format="XYXY", coordinate_unit="NORMALIZED",
            bounding_box={"x0": 0.1, "y0": 0.1, "x1": 0.2, "y1": 0.3},
            document_page=SimpleNamespace(
                page_number=17,
                document=SimpleNamespace(file_path="example.pdf", file_hash="test"),
            ),
        )
        self.preview = {
            "read_only": True, "notice_id": 57, "notice_page_id": 57,
            "verified": False, "human_review_required": True,
            "automatic_alert_allowed": False, "engine": "easyocr",
            "regions": [],
        }

    def post(self, user=None, payload=None):
        if user:
            self.client.force_login(user)
        return self.client.post(URL, self.payload if payload is None else payload, format="json")

    @patch(API + ".preview_notice_page")
    def test_non_managers_cannot_execute(self, runner):
        for user in (None, self.customer, self.employee):
            with self.subTest(user=user):
                self.client.logout()
                self.assertIn(self.post(user).status_code, (401, 403))
        runner.assert_not_called()

    @patch(API + ".preview_notice_page")
    def test_csrf_is_required(self, runner):
        self.client = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.post(self.manager).status_code, 403)
        runner.assert_not_called()

    @override_settings(ESTATEGUARD_SECONDARY_OCR_WEB_PREVIEW_ENABLED=False)
    @patch(API + ".preview_notice_page")
    def test_disabled_even_for_owner(self, runner):
        self.assertEqual(self.post(self.owner).status_code, 503)
        runner.assert_not_called()

    @patch(API + ".preview_notice_page")
    def test_wrong_page_is_not_found(self, runner):
        self.assertEqual(self.post(self.manager).status_code, 404)
        runner.assert_not_called()

    @patch(API + ".preview_notice_page")
    def test_invalid_and_extra_inputs_rejected(self, runner):
        self.assertEqual(self.post(self.manager, {}).status_code, 400)
        self.assertEqual(self.post(self.manager, {
            **self.payload, "ocr_python": "/untrusted/path",
        }).status_code, 400)
        runner.assert_not_called()

    @patch(API + ".preview_notice_page")
    @patch(API + ".get_object_or_404")
    def test_stale_notice_does_not_start_ocr(self, get_page, runner):
        get_page.return_value = self.page
        self.assertEqual(self.post(self.manager, {
            "expected_updated_at": "2000-01-01T00:00:00Z",
        }).status_code, 409)
        runner.assert_not_called()

    @patch(API + ".preview_notice_page")
    @patch(API + ".get_object_or_404")
    @patch(API + ".preview_slot")
    def test_busy_returns_429_without_work(self, slot, get_page, runner):
        get_page.return_value = self.page
        slot.side_effect = OCRPreviewBusy("Busy")
        response = self.post(self.manager)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "10")
        runner.assert_not_called()

    @patch(API + ".preview_notice_page")
    @patch(API + ".get_object_or_404")
    @patch(API + ".preview_slot")
    def test_manager_and_owner_preview_preserves_records(self, slot, get_page, runner):
        slot.side_effect = lambda lab: nullcontext()
        get_page.return_value = self.page
        runner.side_effect = lambda **kwargs: dict(self.preview)
        counts = (Notice.objects.count(), NoticeEntity.objects.count())
        for user in (self.manager, self.owner):
            response = self.post(user)
            self.assertEqual(response.status_code, 200)
            directives = {
                value.strip().lower()
                for value in response["Cache-Control"].split(",")
            }
            self.assertIn("no-store", directives)
            self.assertIn("private", directives)
            self.assertTrue(response.data["read_only"])
            self.assertFalse(response.data["verified"])
            self.assertFalse(response.data["automatic_alert_allowed"])
            self.assertEqual(runner.call_args.kwargs["timeout"], 45)
            self.assertEqual(get_page.call_args.kwargs, {"pk": 57, "notice_id": 57})
            self.assertEqual((Notice.objects.count(), NoticeEntity.objects.count()), counts)

    @patch(API + ".preview_notice_page")
    @patch(API + ".get_object_or_404")
    @patch(API + ".preview_slot")
    def test_changed_evidence_after_ocr_is_rejected(self, slot, get_page, runner):
        slot.return_value = nullcontext()
        second = SimpleNamespace(**vars(self.page))
        second.bounding_box = {**second.bounding_box, "x1": 0.5}
        get_page.side_effect = [self.page, second]
        runner.return_value = dict(self.preview)
        self.assertEqual(self.post(self.manager).status_code, 409)
