import hashlib
import hmac
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from notices.models import Notice, NoticeEntity
from notifications.models import NotificationLog, WhatsAppSubscription
from notifications.provider import MockWhatsAppProvider, NotificationProviderError
from notifications.services import deliver_notification, queue_approved_notice_notifications
from searches.models import SavedSearch, SavedSearchCriteria, SavedSearchMatch


class NotificationDeliveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="wa-user", password="secret")
        self.other = User.objects.create_user(username="wa-other", password="secret")
        self.notice = Notice.objects.create(title="Matching property", status=Notice.Status.APPROVED)
        self.subscription = WhatsAppSubscription.objects.create(
            user=self.user, phone_number="+919876543210", is_opted_in=True,
            is_verified=True, is_active=True,
        )
        self.search = SavedSearch.objects.create(user=self.user, name="Property")
        SavedSearchCriteria.objects.create(saved_search=self.search, field_type=SavedSearchCriteria.FieldType.OWNER, search_value="Owner")
        SavedSearchMatch.objects.create(saved_search=self.search, notice=self.notice)

    def add_verified_canonical_match(self):
        search = SavedSearch.objects.create(
            user=self.user,
            name="Verified delivery match",
            match_mode=SavedSearch.MatchMode.ALL,
        )
        SavedSearchCriteria.objects.bulk_create([
            SavedSearchCriteria(
                saved_search=search,
                field_type=SavedSearchCriteria.FieldType.SURVEY_NUMBER,
                match_type=SavedSearchCriteria.MatchType.EXACT,
                search_value="123/4",
            ),
            SavedSearchCriteria(
                saved_search=search,
                field_type=SavedSearchCriteria.FieldType.LOCATION,
                match_type=SavedSearchCriteria.MatchType.EXACT,
                search_value="Ramanagara",
            ),
        ])
        NoticeEntity.objects.bulk_create([
            NoticeEntity(
                notice=self.notice,
                entity_type=NoticeEntity.EntityType.SURVEY_NUMBER,
                value="123/4",
            ),
            NoticeEntity(
                notice=self.notice,
                entity_type=NoticeEntity.EntityType.LOCATION,
                value="Ramanagara",
            ),
        ])
        from searches.services import match_approved_notice

        match_approved_notice(self.notice.pk)
        match = SavedSearchMatch.objects.get(saved_search=search, notice=self.notice)
        match.verification_status = SavedSearchMatch.VerificationStatus.VERIFIED
        match.verification_evidence = match.matched_criteria
        match.save(update_fields=["verification_status", "verification_evidence"])
        return match

    @override_settings(WHATSAPP_USE_MOCK_PROVIDER=True)
    def test_mock_provider_delivery_is_persisted_and_deduplicated(self):
        self.add_verified_canonical_match()
        record, _ = NotificationLog.objects.get_or_create(subscription=self.subscription, notice=self.notice)
        sent, accepted = deliver_notification(record.id, provider=MockWhatsAppProvider())
        self.assertTrue(accepted)
        self.assertEqual(sent.status, NotificationLog.Status.SENT)
        self.assertTrue(sent.provider_message_id.startswith("mock-"))
        repeated, accepted = deliver_notification(record.id, provider=MockWhatsAppProvider())
        self.assertFalse(accepted)
        self.assertEqual(repeated.attempt_count, 1)

    def test_failed_delivery_uses_bounded_backoff(self):
        self.add_verified_canonical_match()
        class FailingProvider:
            def send(self, **kwargs):
                raise NotificationProviderError("Safe provider failure")
        record = NotificationLog.objects.create(subscription=self.subscription, notice=self.notice)
        failed, sent = deliver_notification(record.id, provider=FailingProvider())
        self.assertFalse(sent)
        self.assertEqual(failed.status, NotificationLog.Status.RETRY_WAIT)
        self.assertEqual(failed.attempt_count, 1)
        self.assertGreaterEqual((failed.next_retry_at - timezone.now()).total_seconds(), 25)
        self.assertLessEqual((failed.next_retry_at - timezone.now()).total_seconds(), 30)

    def test_retry_exhaustion_is_terminal(self):
        self.add_verified_canonical_match()
        class FailingProvider:
            def send(self, **kwargs):
                raise NotificationProviderError("Safe provider failure")
        record = NotificationLog.objects.create(subscription=self.subscription, notice=self.notice, attempt_count=4, max_attempts=5)
        failed, _ = deliver_notification(record.id, provider=FailingProvider())
        self.assertEqual(failed.status, NotificationLog.Status.FAILED)
        self.assertEqual(failed.attempt_count, 5)

    def test_opted_out_or_unverified_subscription_never_sends(self):
        self.subscription.is_opted_in = False
        self.subscription.save(update_fields=["is_opted_in"])
        record = NotificationLog.objects.create(subscription=self.subscription, notice=self.notice)
        provider = MockWhatsAppProvider()
        with patch.object(provider, "send") as send:
            result, sent = deliver_notification(record.id, provider=provider)
        self.assertFalse(sent)
        self.assertEqual(result.status, NotificationLog.Status.FAILED)
        send.assert_not_called()

    def test_incomplete_match_evidence_does_not_queue_notifications(self):
        other_subscription = WhatsAppSubscription.objects.create(user=self.other, phone_number="+919876543211", is_opted_in=True, is_verified=True)
        records = queue_approved_notice_notifications(self.notice.id)
        self.assertEqual(records, [])
        self.assertFalse(NotificationLog.objects.filter(subscription=self.subscription).exists())
        self.assertFalse(NotificationLog.objects.filter(subscription=other_subscription).exists())

    def test_canonical_exact_match_waits_for_property_identity_verification(self):
        search = SavedSearch.objects.create(
            user=self.user,
            name="Verified identity required",
            match_mode=SavedSearch.MatchMode.ALL,
        )
        SavedSearchCriteria.objects.bulk_create([
            SavedSearchCriteria(
                saved_search=search,
                field_type=SavedSearchCriteria.FieldType.SURVEY_NUMBER,
                match_type=SavedSearchCriteria.MatchType.EXACT,
                search_value="123/4",
            ),
            SavedSearchCriteria(
                saved_search=search,
                field_type=SavedSearchCriteria.FieldType.LOCATION,
                match_type=SavedSearchCriteria.MatchType.EXACT,
                search_value="Ramanagara",
            ),
        ])
        NoticeEntity.objects.bulk_create([
            NoticeEntity(
                notice=self.notice,
                entity_type=NoticeEntity.EntityType.SURVEY_NUMBER,
                value="123/4",
            ),
            NoticeEntity(
                notice=self.notice,
                entity_type=NoticeEntity.EntityType.LOCATION,
                value="Ramanagara",
            ),
        ])

        from searches.services import match_approved_notice

        match_approved_notice(self.notice.id)
        records = queue_approved_notice_notifications(self.notice.id)

        self.assertEqual(records, [])
        self.assertFalse(NotificationLog.objects.filter(subscription=self.subscription).exists())

    def test_subscription_api_requires_consent_and_is_owner_scoped(self):
        client = APIClient()
        client.force_authenticate(self.user)
        response = client.post("/api/v1/whatsapp-subscriptions/", {"phone_number": "+919876543212", "consent": False, "consent_text": ""}, format="json")
        self.assertEqual(response.status_code, 400)
        response = client.get("/api/v1/whatsapp-subscriptions/")
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertEqual([row["id"] for row in rows], [self.subscription.id])

    def test_customer_can_record_consent_but_cannot_mark_number_verified(self):
        client = APIClient()
        client.force_authenticate(self.other)
        response = client.post("/api/v1/whatsapp-subscriptions/", {
            "phone_number": "+919876543212",
            "consent": True,
            "consent_text": "I agree to receive notice alerts.",
        }, format="json")
        self.assertEqual(response.status_code, 201)
        subscription = WhatsAppSubscription.objects.get(user=self.other)
        self.assertTrue(subscription.is_opted_in)
        self.assertFalse(subscription.is_verified)
        self.assertEqual(subscription.consent_text, "I agree to receive notice alerts.")

    def test_opt_out_endpoint_rejects_other_customer(self):
        client = APIClient()
        client.force_authenticate(self.other)
        response = client.post(f"/api/v1/whatsapp-subscriptions/{self.subscription.id}/opt_out/")
        self.assertEqual(response.status_code, 404)

    def test_notification_history_is_customer_isolated(self):
        owner_log = NotificationLog.objects.create(subscription=self.subscription, notice=self.notice)
        other_subscription = WhatsAppSubscription.objects.create(user=self.other, phone_number="+919876543211")
        other_notice = Notice.objects.create(title="Other approved notice", status=Notice.Status.APPROVED)
        NotificationLog.objects.create(subscription=other_subscription, notice=other_notice)
        client = APIClient()
        client.force_authenticate(self.user)
        response = client.get("/api/v1/notification-history/")
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertEqual([row["id"] for row in rows], [owner_log.id])

    @override_settings(WHATSAPP_APP_SECRET="unit-test-secret")
    def test_webhook_requires_valid_signature(self):
        body = json.dumps({"entry": []}).encode()
        client = APIClient()
        response = client.post("/api/v1/whatsapp/webhook/", body, content_type="application/json")
        self.assertEqual(response.status_code, 403)
        signature = "sha256=" + hmac.new(b"unit-test-secret", body, hashlib.sha256).hexdigest()
        response = client.post("/api/v1/whatsapp/webhook/", body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signature)
        self.assertEqual(response.status_code, 200)
