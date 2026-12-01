from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse

from rest_framework.test import APITestCase

from notices.models import (
    Notice,
    NoticeEntity,
    ReviewHistory,
)

from notices.services.entity_correction import (
    correct_notice_entity,
)


class EntityCorrectionTests(APITestCase):

    @classmethod
    def setUpTestData(cls):

        cls.admin = User.objects.create_user(
            username="correction_admin",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="correction_customer",
        )

        cls.notice = Notice.objects.create(
            title="Entity correction test",
            status="NEEDS_REVIEW",
        )

        cls.entity = NoticeEntity.objects.create(
            notice=cls.notice,
            entity_type="SURVEY_NUMBER",
            value="123/40",
            confidence="LOW",
            source_text="Survey No. 123/40",
        )

        cls.other_notice = Notice.objects.create(
            title="Other notice"
        )

        cls.other_entity = NoticeEntity.objects.create(
            notice=cls.other_notice,
            entity_type="SURVEY_NUMBER",
            value="999/9",
        )

    def setUp(self):

        self.client.force_authenticate(user=self.admin)

        self.url = reverse(
            "notices-correct-entity",
            args=[self.notice.id],
        )

    def payload(self, **kwargs):

        data = {
            "entity_id": self.entity.id,
            "expected_value": "123/40",
            "new_value": "123/4",
            "reason": "Checked original newspaper.",
        }

        data.update(kwargs)

        return data

    def correct(self, **kwargs):

        return self.client.patch(
            self.url,
            self.payload(**kwargs),
            format="json",
        )

    def test_successful_correction(self):

        response = self.correct()

        self.assertEqual(response.status_code, 200)

        self.entity.refresh_from_db()

        self.assertEqual(self.entity.value, "123/4")

    def test_original_source_preserved(self):

        self.correct()

        self.entity.refresh_from_db()

        self.assertEqual(
            self.entity.source_text,
            "Survey No. 123/40",
        )

    def test_correction_history(self):

        self.correct()

        history = ReviewHistory.objects.get(
            notice=self.notice
        )

        self.assertEqual(history.action, "CORRECTED")

        self.assertEqual(
            history.changes["previous_value"],
            "123/40",
        )

        self.assertEqual(
            history.changes["new_value"],
            "123/4",
        )

        self.assertEqual(history.reviewed_by, self.admin)

    def test_notice_status_preserved(self):

        self.correct()

        self.notice.refresh_from_db()

        self.assertEqual(
            self.notice.status,
            "NEEDS_REVIEW",
        )

    def test_confidence_remains_low(self):

        self.correct()

        self.entity.refresh_from_db()

        self.assertEqual(self.entity.confidence, "LOW")

    def test_approved_notice_blocked(self):

        self.notice.status = "APPROVED"
        self.notice.save()

        response = self.correct()

        self.assertEqual(response.status_code, 409)

    def test_rejected_notice_blocked(self):

        self.notice.status = "REJECTED"
        self.notice.save()

        response = self.correct()

        self.assertEqual(response.status_code, 409)

    def test_customer_access_denied(self):

        self.client.force_authenticate(
            user=self.customer
        )

        response = self.correct()

        self.assertEqual(response.status_code, 403)

    def test_missing_reason(self):

        response = self.correct(reason="")

        self.assertEqual(response.status_code, 400)

    def test_empty_value(self):

        response = self.correct(new_value="")

        self.assertEqual(response.status_code, 400)

    def test_unchanged_value(self):

        response = self.correct(new_value="123/40")

        self.assertEqual(response.status_code, 400)

    def test_unrelated_entity_blocked(self):

        response = self.correct(
            entity_id=self.other_entity.id
        )

        self.assertEqual(response.status_code, 404)

    def test_stale_correction_blocked(self):

        response = self.correct(
            expected_value="123/99"
        )

        self.assertEqual(response.status_code, 409)

    def test_repeated_request_blocked(self):

        self.assertEqual(
            self.correct().status_code,
            200,
        )

        self.assertEqual(
            self.correct().status_code,
            409,
        )

        self.assertEqual(
            self.notice.review_history.count(),
            1,
        )

    def test_history_failure_rolls_back(self):

        with patch(
            "notices.services.entity_correction."
            "ReviewHistory.objects.create",
            side_effect=RuntimeError("Simulated failure"),
        ):

            with self.assertRaises(RuntimeError):

                correct_notice_entity(
                    notice_id=self.notice.id,
                    entity_id=self.entity.id,
                    reviewer=self.admin,
                    expected_value="123/40",
                    new_value="123/4",
                    reason="Correction test",
                )

        self.entity.refresh_from_db()

        self.assertEqual(
            self.entity.value,
            "123/40",
        )

        self.assertFalse(
            self.notice.review_history.exists()
        )
