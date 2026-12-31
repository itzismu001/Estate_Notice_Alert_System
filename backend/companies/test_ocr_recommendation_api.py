"""Real database and authorization checks for read-only OCR advice."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from companies.secondary_ocr_api import InternalSecondaryOCRPreviewView
from companies.services.internal_roles import EMPLOYEE_GROUP, MANAGER_GROUP
from documents.models import DocumentPage, SourceDocument
from notices.models import Notice, NoticeEntity, NoticePage, ReviewHistory
from sources.models import Source


@override_settings(ESTATEGUARD_SECONDARY_OCR_WEB_PREVIEW_ENABLED=True)
class OCRRecommendationAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(username="recommend_manager", is_staff=True)
        cls.employee = User.objects.create_user(username="recommend_employee", is_staff=True)
        cls.owner = User.objects.create_superuser(
            username="recommend_owner", email="owner@example.invalid", password="test-only",
        )
        cls.customer = User.objects.create_user(username="recommend_customer")
        cls.manager.groups.add(Group.objects.get_or_create(name=MANAGER_GROUP)[0])
        cls.employee.groups.add(Group.objects.get_or_create(name=EMPLOYEE_GROUP)[0])
        for permission in set(InternalSecondaryOCRPreviewView.required_permissions):
            app_label, codename = permission.split(".", 1)
            record = Permission.objects.get(content_type__app_label=app_label, codename=codename)
            cls.manager.user_permissions.add(record)
            cls.employee.user_permissions.add(record)
        source = Source.objects.create(
            name="Synthetic OCR advisory", source_type=Source.SourceType.NEWSPAPER,
        )
        document = SourceDocument.objects.create(source=source, title="Synthetic PDF")
        dp = DocumentPage.objects.create(document=document, page_number=17)
        cls.notice = Notice.objects.create(title="Synthetic notice", status=Notice.Status.NEEDS_REVIEW)
        cls.page = NoticePage.objects.create(
            notice=cls.notice, document_page=dp, extracted_text="ಖಾತಾ ಸಂಖ್ಯೆ: 69%00",
        )
        cls.entity = NoticeEntity.objects.create(
            notice=cls.notice, entity_type="PROPERTY_NUMBER", value="Khata No. 69ACC",
            source_text="ಖಾತಾ ಸಂಖ್ಯೆ: 69%00", confidence=Notice.Confidence.LOW,
        )
        cls.other_notice = Notice.objects.create(title="Other notice")

    def setUp(self):
        self.client = APIClient()
        self.url = f"/api/v1/internal/notices/{self.notice.pk}/pages/{self.page.pk}/secondary-ocr/"

    def get(self, user=None, url=None):
        self.client.logout()
        if user is not None:
            self.client.force_login(user)
        return self.client.get(url or self.url)

    @patch("companies.secondary_ocr_api.preview_notice_page")
    @patch("companies.secondary_ocr_api.preview_slot")
    def test_manager_owner_read_only_advice_does_not_run_ocr(self, slot, runner):
        for user in (self.manager, self.owner):
            response = self.get(user)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertTrue(response.data["recommended"])
            self.assertIn("UNCERTAIN_IDENTIFIER_CONFIDENCE", response.data["reason_codes"])
            self.assertIn("INVALID_SUBJECT_IDENTIFIER", response.data["reason_codes"])
            self.assertTrue(response.data["read_only"])
            self.assertFalse(response.data["verified"])
            self.assertFalse(response.data["automatic_alert_allowed"])
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response.data["notice_page_id"], self.page.pk)
            self.entity.refresh_from_db()
            self.notice.refresh_from_db()
            self.assertEqual(self.entity.value, "Khata No. 69ACC")
            self.assertEqual(self.notice.status, Notice.Status.NEEDS_REVIEW)
            self.assertFalse(ReviewHistory.objects.filter(notice=self.notice).exists())
        slot.assert_not_called()
        runner.assert_not_called()

    def test_conflicting_or_missing_roles_cannot_request(self):
        for user in (None, self.customer, self.employee):
            with self.subTest(user=user):
                self.assertIn(self.get(user).status_code, (401, 403))

    def test_cross_notice_page_not_found(self):
        url = f"/api/v1/internal/notices/{self.other_notice.pk}/pages/{self.page.pk}/secondary-ocr/"
        self.assertEqual(self.get(self.manager, url).status_code, 404)

    @override_settings(ESTATEGUARD_SECONDARY_OCR_WEB_PREVIEW_ENABLED=False)
    def test_feature_disabled_even_for_owner(self):
        self.assertEqual(self.get(self.owner).status_code, 503)

    def test_reviewed_notice_not_eligible(self):
        Notice.objects.filter(pk=self.notice.pk).update(status=Notice.Status.APPROVED)
        self.assertEqual(self.get(self.manager).status_code, 409)

    def test_manager_missing_change_notice_permission_rejected(self):
        self.manager.user_permissions.remove(Permission.objects.get(
            content_type__app_label="notices", codename="change_notice",
        ))
        self.assertEqual(self.get(self.manager).status_code, 403)
