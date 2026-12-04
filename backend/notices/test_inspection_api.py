from django.contrib.auth.models import User
from django.urls import reverse

from rest_framework.test import APITestCase

from notices.models import Notice, NoticeEntity


class NoticeInspectionAPITests(APITestCase):

    @classmethod
    def setUpTestData(cls):

        cls.admin = User.objects.create_user(
            username="inspection_admin",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="inspection_customer",
        )

        cls.notice = Notice.objects.create(
            title="Property inspection test",
            status="NEEDS_REVIEW",
        )

        cls.other_notice = Notice.objects.create(
            title="Unrelated notice",
            status="NEEDS_REVIEW",
        )

        cls.entity = NoticeEntity.objects.create(
            notice=cls.notice,
            entity_type="SURVEY_NUMBER",
            value="123/4",
            confidence="LOW",
            source_text="Survey No. 123/4",
        )

        NoticeEntity.objects.create(
            notice=cls.other_notice,
            entity_type="SURVEY_NUMBER",
            value="999/99",
        )

    def setUp(self):

        self.client.force_authenticate(
            user=self.admin
        )

        self.entities_url = reverse(
            "notices-entities",
            args=[self.notice.id],
        )

        self.evidence_url = reverse(
            "notices-evidence",
            args=[self.notice.id],
        )

    def test_entity_retrieval(self):

        response = self.client.get(self.entities_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        self.assertEqual(
            response.data["entities"][0]["value"],
            "123/4",
        )

    def test_entity_source_text(self):

        response = self.client.get(self.entities_url)

        self.assertEqual(
            response.data["entities"][0]["source_text"],
            "Survey No. 123/4",
        )

    def test_entity_confidence_preserved(self):

        response = self.client.get(self.entities_url)

        self.assertEqual(
            response.data["entities"][0]["confidence"],
            "LOW",
        )

    def test_unreviewed_notice_inspection(self):

        response = self.client.get(self.entities_url)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["notice_status"],
            "NEEDS_REVIEW",
        )

    def test_verification_required(self):

        response = self.client.get(self.entities_url)

        self.assertTrue(
            response.data["requires_property_verification"]
        )

    def test_unrelated_entities_excluded(self):

        response = self.client.get(self.entities_url)

        ids = [
            entity["notice"]
            for entity in response.data["entities"]
        ]

        self.assertEqual(ids, [self.notice.id])

    def test_empty_evidence(self):

        response = self.client.get(self.evidence_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["evidence"], [])

    def test_customer_access_denied(self):

        self.client.force_authenticate(
            user=self.customer
        )

        for url in [
            self.entities_url,
            self.evidence_url,
        ]:
            with self.subTest(url=url):

                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    403,
                )

    def test_anonymous_access_denied(self):

        self.client.force_authenticate(user=None)

        for url in [
            self.entities_url,
            self.evidence_url,
        ]:
            with self.subTest(url=url):

                response = self.client.get(url)

                self.assertIn(
                    response.status_code,
                    [401, 403],
                )

    def test_missing_notice(self):

        for endpoint in [
            "notices-entities",
            "notices-evidence",
        ]:

            url = reverse(
                endpoint,
                args=[999999999],
            )

            response = self.client.get(url)

            self.assertEqual(response.status_code, 404)

    def test_read_only_endpoints(self):

        for url in [
            self.entities_url,
            self.evidence_url,
        ]:

            response = self.client.post(
                url,
                {},
                format="json",
            )

            self.assertEqual(response.status_code, 405)
