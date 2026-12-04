from django.contrib.auth.models import User
from django.urls import reverse

from rest_framework.test import APITestCase

from notices.models import Notice, NoticeEntity


class CustomerAPITests(APITestCase):

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            username="customer_api_test",
        )

        cls.inactive = User.objects.create_user(
            username="inactive_api_test",
            is_active=False,
        )

        cls.admin = User.objects.create_user(
            username="admin_api_test",
            is_staff=True,
        )

        cls.approved = Notice.objects.create(
            title="Private internal title",
            notice_type="PUBLIC_NOTICE",
            notice_text="Private internal OCR",
            status=Notice.Status.APPROVED,
        )

        cls.pending = Notice.objects.create(
            status=Notice.Status.NEEDS_REVIEW,
        )

        cls.rejected = Notice.objects.create(
            status=Notice.Status.REJECTED,
        )

        for notice in (
            cls.approved,
            cls.pending,
            cls.rejected,
        ):

            NoticeEntity.objects.bulk_create([
                NoticeEntity(
                    notice=notice,
                    entity_type="PROPERTY_NUMBER",
                    value="Site No. ೧೨೫",
                    source_text="Internal evidence",
                ),
                NoticeEntity(
                    notice=notice,
                    entity_type="LOCATION",
                    value="Village: Ramanagara",
                ),
                NoticeEntity(
                    notice=notice,
                    entity_type="OWNER",
                    value="Synthetic private owner",
                ),
            ])

    def setUp(self):

        self.client.force_authenticate(
            user=self.customer
        )

        self.search_url = reverse(
            "customer-notice-search"
        )

        self.payload = {
            "match_mode": "ALL",
            "criteria": [
                {
                    "field_type": "PROPERTY_NUMBER",
                    "search_value": "Site 125",
                    "match_type": "EXACT",
                },
            ],
        }

    def search(self):

        return self.client.post(
            self.search_url,
            self.payload,
            format="json",
        )

    def detail(self, notice_id):

        return self.client.get(
            reverse(
                "customer-notice-detail",
                args=[notice_id],
            )
        )

    def test_customer_search(self):

        response = self.search()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        self.assertEqual(
            response.data["results"][0]["id"],
            self.approved.pk,
        )

    def test_pending_and_rejected_excluded(self):

        response = self.search()

        self.assertEqual(response.status_code, 200)

        ids = {
            item["id"]
            for item in response.data["results"]
        }

        self.assertNotIn(self.pending.pk, ids)
        self.assertNotIn(self.rejected.pk, ids)

    def test_anonymous_search_blocked(self):

        self.client.force_authenticate(user=None)

        self.assertIn(
            self.search().status_code,
            (401, 403),
        )

    def test_anonymous_detail_blocked(self):

        self.client.force_authenticate(user=None)

        self.assertIn(
            self.detail(self.approved.pk).status_code,
            (401, 403),
        )

    def test_inactive_customer_blocked(self):

        self.client.force_authenticate(
            user=self.inactive
        )

        self.assertEqual(
            self.search().status_code, 403
        )

    def test_approved_detail(self):

        response = self.detail(self.approved.pk)

        self.assertEqual(response.status_code, 200)

    def test_pending_detail_blocked(self):

        self.assertEqual(
            self.detail(self.pending.pk).status_code,
            404,
        )

    def test_rejected_detail_blocked(self):

        self.assertEqual(
            self.detail(self.rejected.pk).status_code,
            404,
        )

    def test_missing_detail(self):

        self.assertEqual(
            self.detail(999999999).status_code,
            404,
        )

    def test_no_private_information(self):

        response = self.search()

        self.assertEqual(response.status_code, 200)

        result = response.data["results"][0]

        self.assertEqual(
            set(result),
            {
                "id",
                "notice_type",
                "created_at",
                "requires_property_verification",
                "property_identity_verified",
                "disclaimer",
            },
        )

        self.assertNotIn(
            "Synthetic private owner",
            str(response.data),
        )

        self.assertNotIn(
            "Internal evidence",
            str(response.data),
        )

    def test_owner_search_blocked(self):

        self.payload["criteria"].append({
            "field_type": "OWNER",
            "search_value": "Synthetic private owner",
            "match_type": "EXACT",
        })

        self.assertEqual(
            self.search().status_code, 400
        )

    def test_advocate_search_blocked(self):

        self.payload["criteria"].append({
            "field_type": "ADVOCATE",
            "search_value": "Test advocate",
            "match_type": "EXACT",
        })

        self.assertEqual(
            self.search().status_code, 400
        )

    def test_location_only_search_blocked(self):

        self.payload["criteria"] = [{
            "field_type": "LOCATION",
            "search_value": "Ramanagara",
            "match_type": "CONTAINS",
        }]

        self.assertEqual(
            self.search().status_code, 400
        )

    def test_any_mode_blocked(self):

        self.payload["match_mode"] = "ANY"

        self.assertEqual(
            self.search().status_code, 400
        )

    def test_partial_identifier_only_blocked(self):

        self.payload["criteria"][0][
            "match_type"
        ] = "PARTIAL"

        self.assertEqual(
            self.search().status_code, 400
        )

    def test_identifier_type_conflict(self):

        self.payload["criteria"][0][
            "search_value"
        ] = "Khata 125"

        response = self.search()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_no_match_disclaimer(self):

        self.payload["criteria"][0][
            "search_value"
        ] = "Site 999"

        response = self.search()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])

        self.assertIn(
            "does not establish clear property title",
            response.data["disclaimer"],
        )

    def test_invalid_page_size(self):

        self.payload["page_size"] = 101

        self.assertEqual(
            self.search().status_code, 400
        )

    def test_nonexistent_page(self):

        self.payload["page"] = 999

        self.assertEqual(
            self.search().status_code, 404
        )

    def test_customer_cannot_access_admin_notice(self):

        response = self.client.get(
            reverse(
                "notices-detail",
                args=[self.approved.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_cannot_access_evidence(self):

        response = self.client.get(
            reverse(
                "notices-evidence",
                args=[self.approved.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_cannot_approve_notice(self):

        response = self.client.post(
            reverse(
                "notices-approve",
                args=[self.pending.pk],
            ),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.pending.refresh_from_db()

        self.assertEqual(
            self.pending.status,
            Notice.Status.NEEDS_REVIEW,
        )

    def test_admin_api_preserved(self):

        self.client.force_authenticate(
            user=self.admin
        )

        response = self.client.get(
            reverse(
                "notices-detail",
                args=[self.pending.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_customer_detail_read_only(self):

        response = self.client.patch(
            reverse(
                "customer-notice-detail",
                args=[self.approved.pk],
            ),
            {"status": "REJECTED"},
            format="json",
        )

        self.assertEqual(response.status_code, 405)
