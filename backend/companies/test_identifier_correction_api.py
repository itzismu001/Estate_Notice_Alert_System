"""Regression checks for the internal human-reviewed identifier correction."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from rest_framework.test import APIClient

from companies.identifier_correction_api import InternalIdentifierCorrectionView
from companies.services.internal_roles import EMPLOYEE_GROUP, MANAGER_GROUP
from documents.models import DocumentPage, SourceDocument
from notices.models import Notice, NoticeEntity, NoticePage, ReviewHistory
from sources.models import Source


class InternalIdentifierCorrectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(
            username="identifier_manager", is_staff=True,
        )
        cls.employee = User.objects.create_user(
            username="identifier_employee", is_staff=True,
        )
        cls.owner = User.objects.create_superuser(
            username="identifier_owner", email="owner@example.invalid", password="test-only",
        )
        cls.customer = User.objects.create_user(username="identifier_customer")
        cls.unassigned_staff = User.objects.create_user(username="unassigned_staff", is_staff=True)
        cls.manager.groups.add(Group.objects.get_or_create(name=MANAGER_GROUP)[0])
        cls.employee.groups.add(Group.objects.get_or_create(name=EMPLOYEE_GROUP)[0])
        for permission in set(InternalIdentifierCorrectionView.required_permissions):
            app_label, codename = permission.split(".", 1)
            record = Permission.objects.get(content_type__app_label=app_label, codename=codename)
            cls.manager.user_permissions.add(record)
            cls.employee.user_permissions.add(record)
            cls.unassigned_staff.user_permissions.add(record)

        source = Source.objects.create(
            name="Synthetic review newspaper", source_type=Source.SourceType.NEWSPAPER,
        )
        document = SourceDocument.objects.create(source=source, title="Synthetic review PDF")
        dp = DocumentPage.objects.create(document=document, page_number=17)
        cls.notice = Notice.objects.create(title="Synthetic test", notice_text="Khata No. 69%00")
        cls.page = NoticePage.objects.create(
            notice=cls.notice, document_page=dp, extracted_text="Khata No. 69%00",
        )
        cls.entity = NoticeEntity.objects.create(
            notice=cls.notice, entity_type="PROPERTY_NUMBER", value="Khata No. 69",
            source_text="Khata No. 69%00", confidence=Notice.Confidence.LOW,
        )
        cls.other_notice = Notice.objects.create(title="Other notice")
        cls.other_page = NoticePage.objects.create(notice=cls.other_notice, document_page=dp)
        cls.other_entity = NoticeEntity.objects.create(
            notice=cls.other_notice, entity_type="PROPERTY_NUMBER", value="Other value",
        )
        cls.location = NoticeEntity.objects.create(
            notice=cls.notice, entity_type="LOCATION", value="Test village",
        )

    def setUp(self):
        self.client = APIClient()
        self.url = f"/api/v1/internal/notices/{self.notice.pk}/correct-identifier/"
        self.payload = {
            "entity_id": self.entity.pk,
            "page_id": self.page.pk,
            "expected_updated_at": self.notice.updated_at.isoformat(),
            "expected_value": self.entity.value,
            "new_value": "Khata No. 69ACC",
            "reason": "Compared synthetic original image.",
            "confirmed_original": True,
        }

    def post(self, user=None, **changes):
        self.client.logout()
        if user is not None:
            self.client.force_login(user)
        return self.client.post(self.url, {**self.payload, **changes}, format="json")

    def unchanged(self):
        self.entity.refresh_from_db()
        self.assertEqual(self.entity.value, "Khata No. 69")
        self.assertFalse(ReviewHistory.objects.filter(notice=self.notice).exists())

    def assert_saved(self, response, reviewer):
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data["automatic_alert_allowed"])
        self.assertTrue(response.data["requires_property_verification"])
        self.entity.refresh_from_db()
        self.notice.refresh_from_db()
        self.page.refresh_from_db()
        self.assertEqual(self.entity.value, "Khata No. 69ACC")
        self.assertEqual(self.entity.confidence, Notice.Confidence.LOW)
        self.assertEqual(self.entity.source_text, "Khata No. 69%00")
        self.assertEqual(self.notice.notice_text, "Khata No. 69%00")
        self.assertEqual(self.page.extracted_text, "Khata No. 69%00")
        self.assertEqual(self.notice.status, Notice.Status.NEEDS_REVIEW)
        self.assertNotEqual(self.notice.updated_at.isoformat(), self.payload["expected_updated_at"])
        history = ReviewHistory.objects.get(notice=self.notice)
        self.assertEqual(history.action, ReviewHistory.Action.CORRECTED)
        self.assertEqual(history.reviewed_by_id, reviewer.pk)
        self.assertEqual(history.changes["previous_value"], "Khata No. 69")
        self.assertEqual(history.changes["new_value"], "Khata No. 69ACC")
        self.assertTrue(history.changes["source_text_preserved"])
        self.assertIn(self.payload["reason"], history.comments)
        self.assertIn(str(self.page.pk), history.comments)

    def test_manager_correction_preserves_evidence_and_audit(self):
        self.assert_saved(self.post(self.manager), self.manager)

    def test_owner_correction(self):
        self.assert_saved(self.post(self.owner), self.owner)

    def test_no_access_for_employee_customer_anonymous_or_unassigned_staff(self):
        for user in (None, self.employee, self.customer, self.unassigned_staff):
            with self.subTest(user=user):
                self.assertIn(self.post(user).status_code, (401, 403))
        self.unchanged()

    def test_manager_without_required_permission_denied(self):
        self.manager.user_permissions.remove(Permission.objects.get(
            content_type__app_label="notices", codename="change_notice",
        ))
        self.assertEqual(self.post(self.manager).status_code, 403)
        self.unchanged()

    def test_csrf_required(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.post(self.manager).status_code, 403)
        self.unchanged()

    def test_stale_notice_and_stale_entity(self):
        self.assertEqual(self.post(self.manager, expected_updated_at="2000-01-01T00:00:00Z").status_code, 409)
        self.assertEqual(self.post(self.manager, expected_value="Wrong value").status_code, 409)
        self.unchanged()

    def test_cross_notice_entity_and_page_not_found(self):
        self.assertEqual(self.post(self.manager, entity_id=self.other_entity.pk).status_code, 404)
        self.assertEqual(self.post(self.manager, page_id=self.other_page.pk).status_code, 404)
        self.unchanged()

    def test_only_identifiers(self):
        response = self.post(self.manager, entity_id=self.location.pk, expected_value=self.location.value)
        self.assertEqual(response.status_code, 400)
        self.unchanged()
        self.location.refresh_from_db()
        self.assertEqual(self.location.value, "Test village")

    def test_requires_confirmation_reason_and_valid_input(self):
        for invalid in (
            {"confirmed_original": False}, {"reason": ""},
            {"new_value": ""}, {"new_value": self.entity.value},
            {"confidence": "HIGH"}, {"new_value": "x" * 2001},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.post(self.manager, **invalid).status_code, 400)
        self.unchanged()

    def test_already_reviewed_notices_blocked(self):
        for state in (Notice.Status.APPROVED, Notice.Status.REJECTED):
            Notice.objects.filter(pk=self.notice.pk).update(status=state)
            self.assertEqual(self.post(self.manager).status_code, 409)
        self.unchanged()

    def test_repeated_correction_and_old_approval_blocked(self):
        response = self.post(self.manager)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.post(self.manager).status_code, 409)
        review_url = f"/api/v1/internal/notices/{self.notice.pk}/review/"
        review_response = self.client.post(review_url, {
            "new_status": "APPROVED",
            "comments": "Old review form",
            "expected_updated_at": self.payload["expected_updated_at"],
        }, format="json")
        self.assertEqual(review_response.status_code, 409)
        self.assertEqual(ReviewHistory.objects.filter(notice=self.notice).count(), 1)
        self.notice.refresh_from_db()
        self.assertEqual(self.notice.status, Notice.Status.NEEDS_REVIEW)
