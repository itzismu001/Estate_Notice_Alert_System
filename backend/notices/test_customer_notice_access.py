from django.contrib.auth.models import User, AnonymousUser
from django.http import Http404
from django.test import TestCase

from rest_framework.exceptions import (
    PermissionDenied,
    ValidationError,
)

from notices.models import Notice, NoticeEntity

from notices.customer_serializers import (
    CustomerNoticeSerializer,
)

from notices.services.customer_notice_access import (
    customer_notice_queryset,
    get_customer_notice,
)


class CustomerNoticeAccessTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            username="customer_access_test",
        )

        cls.inactive = User.objects.create_user(
            username="inactive_access_test",
            is_active=False,
        )

        cls.admin = User.objects.create_user(
            username="admin_access_test",
            is_staff=True,
        )

        cls.approved = Notice.objects.create(
            title="Internal title",
            notice_type="PUBLIC_NOTICE",
            notice_text="Internal OCR text",
            summary="Internal summary",
            status=Notice.Status.APPROVED,
        )

        cls.pending = Notice.objects.create(
            status=Notice.Status.NEEDS_REVIEW,
        )

        cls.rejected = Notice.objects.create(
            status=Notice.Status.REJECTED,
        )

        NoticeEntity.objects.create(
            notice=cls.approved,
            entity_type="OWNER",
            value="Synthetic owner name",
            source_text="Internal evidence",
        )

    def test_approved_notice_access(self):

        notice = get_customer_notice(
            user=self.customer,
            notice_id=self.approved.pk,
        )

        self.assertEqual(notice.pk, self.approved.pk)

    def test_pending_notice_blocked(self):

        with self.assertRaises(Http404):
            get_customer_notice(
                user=self.customer,
                notice_id=self.pending.pk,
            )

    def test_rejected_notice_blocked(self):

        with self.assertRaises(Http404):
            get_customer_notice(
                user=self.customer,
                notice_id=self.rejected.pk,
            )

    def test_anonymous_user_blocked(self):

        with self.assertRaises(PermissionDenied):
            customer_notice_queryset(AnonymousUser())

    def test_inactive_user_blocked(self):

        with self.assertRaises(PermissionDenied):
            customer_notice_queryset(self.inactive)

    def test_missing_notice(self):

        with self.assertRaises(Http404):
            get_customer_notice(
                user=self.customer,
                notice_id=999999999,
            )

    def test_queryset_approved_only(self):

        ids = set(
            customer_notice_queryset(self.customer)
            .values_list("id", flat=True)
        )

        self.assertEqual(ids, {self.approved.pk})

    def test_admin_customer_scope(self):

        with self.assertRaises(Http404):
            get_customer_notice(
                user=self.admin,
                notice_id=self.pending.pk,
            )

    def test_response_field_allowlist(self):

        data = CustomerNoticeSerializer(
            self.approved
        ).data

        self.assertEqual(
            set(data),
            {
                "id",
                "notice_type",
                "created_at",
                "requires_property_verification",
                "property_identity_verified",
                "disclaimer",
            },
        )

    def test_internal_information_not_exposed(self):

        data = CustomerNoticeSerializer(
            self.approved
        ).data

        for value in (
            "Synthetic owner name",
            "Internal evidence",
            "Internal OCR text",
            "Internal summary",
            "Internal title",
        ):
            self.assertNotIn(value, str(data))

    def test_property_verification_disclaimer(self):

        data = CustomerNoticeSerializer(
            self.approved
        ).data

        self.assertTrue(
            data["requires_property_verification"]
        )

        self.assertFalse(
            data["property_identity_verified"]
        )

        self.assertIn("potential", data["disclaimer"])

    def test_pending_serialization_blocked(self):

        with self.assertRaises(ValidationError):
            CustomerNoticeSerializer(self.pending).data

    def test_rejected_serialization_blocked(self):

        with self.assertRaises(ValidationError):
            CustomerNoticeSerializer(self.rejected).data
