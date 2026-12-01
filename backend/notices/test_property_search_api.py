from django.contrib.auth.models import User
from django.urls import reverse

from rest_framework.test import APITestCase

from notices.models import Notice, NoticeEntity


class PropertySearchAPITests(APITestCase):

    @classmethod
    def setUpTestData(cls):

        cls.admin = User.objects.create_user(
            username="search_admin",
            password="test-password",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="search_customer",
            password="test-password",
        )

        def create_notice(title, status, survey, village):

            notice = Notice.objects.create(
                title=title,
                status=status,
                notice_type="PUBLIC_NOTICE",
            )

            NoticeEntity.objects.create(
                notice=notice,
                entity_type="SURVEY_NUMBER",
                value=survey,
                confidence="LOW",
            )

            NoticeEntity.objects.create(
                notice=notice,
                entity_type="LOCATION",
                value=f"Village: {village}",
                confidence="LOW",
            )

            return notice

        cls.approved = create_notice(
            "Approved notice",
            "APPROVED",
            "123/4",
            "Ramanagara",
        )

        cls.second = create_notice(
            "Second approved notice",
            "APPROVED",
            "123/4",
            "Devanahalli",
        )

        cls.unreviewed = create_notice(
            "Unreviewed notice",
            "NEEDS_REVIEW",
            "123/4",
            "Ramanagara",
        )

        cls.rejected = create_notice(
            "Rejected notice",
            "REJECTED",
            "123/4",
            "Ramanagara",
        )

        cls.different = create_notice(
            "Different survey number",
            "APPROVED",
            "123/40",
            "Ramanagara",
        )

    def setUp(self):

        self.url = reverse("notices-search")

        self.client.force_authenticate(
            user=self.admin
        )

    def payload(self):

        return {
            "criteria": [
                {
                    "field_type": "SURVEY_NUMBER",
                    "search_value": "123/4",
                }
            ]
        }

    def post(self, payload):

        return self.client.post(
            self.url,
            payload,
            format="json",
        )

    def test_exact_search(self):

        response = self.post(self.payload())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)

    def test_unreviewed_and_rejected_excluded(self):

        response = self.post(self.payload())

        ids = {
            item["notice_id"]
            for item in response.data["results"]
        }

        self.assertNotIn(self.unreviewed.id, ids)
        self.assertNotIn(self.rejected.id, ids)
        self.assertNotIn(self.different.id, ids)

    def test_all_criteria(self):

        payload = self.payload()

        payload["criteria"].append({
            "field_type": "LOCATION",
            "search_value": "Village: Ramanagara",
        })

        response = self.post(payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        self.assertEqual(
            response.data["results"][0]["notice_id"],
            self.approved.id,
        )

    def test_any_criteria(self):

        payload = self.payload()

        payload["match_mode"] = "ANY"

        payload["criteria"].append({
            "field_type": "LOCATION",
            "search_value": "Village: Ramanagara",
        })

        response = self.post(payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)

    def test_kannada_digits(self):

        payload = self.payload()

        payload["criteria"][0]["search_value"] = "೧೨೩/೪"

        response = self.post(payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)

    def test_pagination(self):

        payload = self.payload()

        payload["page_size"] = 1

        first = self.post(payload)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["count"], 2)
        self.assertEqual(len(first.data["results"]), 1)
        self.assertTrue(first.data["has_next"])

        payload["page"] = 2

        second = self.post(payload)

        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.data["has_previous"])
        self.assertFalse(second.data["has_next"])

        self.assertNotEqual(
            first.data["results"][0]["notice_id"],
            second.data["results"][0]["notice_id"],
        )

    def test_invalid_page(self):

        payload = self.payload()
        payload["page"] = 999

        response = self.post(payload)

        self.assertEqual(response.status_code, 404)

    def test_invalid_page_size(self):

        payload = self.payload()
        payload["page_size"] = 101

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)

    def test_empty_criteria(self):

        response = self.post({"criteria": []})

        self.assertEqual(response.status_code, 400)

    def test_invalid_field(self):

        payload = self.payload()

        payload["criteria"][0]["field_type"] = "INVALID"

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)

    def test_invalid_match_type(self):

        payload = self.payload()

        payload["criteria"][0]["match_type"] = "INVALID"

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)

    def test_invalid_match_mode(self):

        payload = self.payload()
        payload["match_mode"] = "INVALID"

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)

    def test_blank_search(self):

        payload = self.payload()

        payload["criteria"][0]["search_value"] = "   "

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)

    def test_duplicate_criteria(self):

        payload = self.payload()

        payload["criteria"].append({
            "field_type": "SURVEY_NUMBER",
            "search_value": "೧೨೩ / ೪",
        })

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)

    def test_no_matching_notices(self):

        payload = self.payload()

        payload["criteria"][0]["search_value"] = "999/99"

        response = self.post(payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_matching_evidence(self):

        response = self.post(self.payload())

        self.assertEqual(response.status_code, 200)

        result = response.data["results"][0]

        self.assertEqual(result["matched_count"], 1)

        self.assertEqual(
            result["matched_criteria"][0]["entities"][0]["value"],
            "123/4",
        )

    def test_disclaimer(self):

        response = self.post(self.payload())

        self.assertTrue(
            response.data["requires_property_verification"]
        )

        self.assertIn("disclaimer", response.data)

    def test_category_filter(self):

        payload = self.payload()

        payload["notice_type"] = "UNKNOWN_CATEGORY"

        response = self.post(payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_customer_access_denied(self):

        self.client.force_authenticate(
            user=self.customer
        )

        response = self.post(self.payload())

        self.assertEqual(response.status_code, 403)

    def test_anonymous_access_denied(self):

        self.client.force_authenticate(user=None)

        response = self.post(self.payload())

        self.assertIn(
            response.status_code,
            [401, 403],
        )
