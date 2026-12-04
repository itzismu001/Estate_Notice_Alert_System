from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from notices.models import Notice, NoticeEntity
from notices.services.notification_match_policy import evaluate_saved_search_match
from notices.services.property_match_verification import (
    PropertyMatchVerificationConflict,
    reject_property_match,
    revoke_property_match_verification,
    verify_property_match,
)
from notifications.models import NotificationLog, WhatsAppSubscription
from notifications.services import (
    deliver_notification,
    queue_approved_notice_notifications,
)
from searches.models import (
    PropertyMatchVerificationHistory,
    SavedSearch,
    SavedSearchCriteria,
    SavedSearchMatch,
)
from searches.services import match_approved_notice


class PropertyMatchVerificationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="verification-admin",
            password="secret",
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            username="verification-customer",
            password="secret",
        )
        self.other_customer = User.objects.create_user(
            username="other-verification-customer",
            password="secret",
        )
        self.notice = Notice.objects.create(
            title="Synthetic property notice",
            status=Notice.Status.APPROVED,
        )
        self.entities = [
            NoticeEntity.objects.create(
                notice=self.notice,
                entity_type=NoticeEntity.EntityType.SURVEY_NUMBER,
                value="123/4",
                source_text="Survey No 123/4",
            ),
            NoticeEntity.objects.create(
                notice=self.notice,
                entity_type=NoticeEntity.EntityType.LOCATION,
                value="Village: Ramanagara",
                source_text="Village Ramanagara",
            ),
        ]
        self.search = self.make_search(self.customer, "Customer one")
        self.other_search = self.make_search(self.other_customer, "Customer two")
        match_approved_notice(self.notice.pk)
        self.match = SavedSearchMatch.objects.get(
            saved_search=self.search,
            notice=self.notice,
        )
        self.other_match = SavedSearchMatch.objects.get(
            saved_search=self.other_search,
            notice=self.notice,
        )

    @staticmethod
    def make_search(user, name):
        search = SavedSearch.objects.create(
            user=user,
            name=name,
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
                search_value="Village: Ramanagara",
            ),
        ])
        return search

    def make_subscription(self, user=None, *, opted_in=True, verified=True):
        return WhatsAppSubscription.objects.create(
            user=user or self.customer,
            phone_number=f"+1555555{(user or self.customer).pk:04d}",
            is_active=True,
            is_opted_in=opted_in,
            is_verified=verified,
            consent_text="Synthetic test consent" if opted_in else "",
        )

    def test_match_starts_pending_and_cannot_queue_before_verification(self):
        subscription = self.make_subscription()

        self.assertEqual(
            self.match.verification_status,
            SavedSearchMatch.VerificationStatus.PENDING,
        )
        self.assertFalse(evaluate_saved_search_match(self.match)["eligible_for_alert"])
        self.assertEqual(queue_approved_notice_notifications(self.notice.pk), [])
        self.assertFalse(NotificationLog.objects.filter(subscription=subscription).exists())

    def test_verify_is_scoped_to_one_customer_match_and_is_idempotent(self):
        self.make_subscription()

        verified, changed = verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Exact property identifier and village evidence reviewed.",
        )
        first_history_count = self.match.verification_history.count()
        repeated, changed_again = verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Duplicate request.",
        )

        self.assertTrue(changed)
        self.assertFalse(changed_again)
        self.assertEqual(verified.pk, repeated.pk)
        self.assertEqual(verified.verification_status, SavedSearchMatch.VerificationStatus.VERIFIED)
        self.assertEqual(verified.verification_decided_by, self.admin)
        self.assertIsNotNone(verified.verification_decided_at)
        self.assertEqual(verified.verification_evidence, verified.matched_criteria)
        self.assertEqual(self.match.verification_history.count(), first_history_count)
        self.assertEqual(self.other_match.verification_status, SavedSearchMatch.VerificationStatus.PENDING)
        self.assertEqual(NotificationLog.objects.count(), 1)
        self.assertEqual(
            PropertyMatchVerificationHistory.objects.filter(
                match=self.match,
                action=PropertyMatchVerificationHistory.Action.VERIFIED,
            ).count(),
            1,
        )

    def test_verified_identity_without_recorded_consent_does_not_queue(self):
        self.make_subscription(opted_in=False, verified=True)
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Property evidence reviewed; customer has not consented.",
        )

        self.assertFalse(NotificationLog.objects.exists())
        self.assertEqual(queue_approved_notice_notifications(self.notice.pk), [])

    def test_customer_cannot_make_verification_decision(self):
        with self.assertRaises(PermissionError):
            verify_property_match(
                match_id=self.match.pk,
                administrator=self.customer,
                remarks="Attempted self-verification.",
            )

    def test_insufficient_identifier_or_location_evidence_is_rejected(self):
        self.match.matched_criteria = self.match.matched_criteria[:1]
        self.match.save(update_fields=["matched_criteria"])

        with self.assertRaises(ValueError):
            verify_property_match(
                match_id=self.match.pk,
                administrator=self.admin,
                remarks="Insufficient evidence.",
            )
        self.match.refresh_from_db()
        self.assertEqual(self.match.verification_status, SavedSearchMatch.VerificationStatus.PENDING)

    def test_rejected_match_cannot_queue(self):
        self.make_subscription()
        rejected, changed = reject_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="The extracted property schedule conflicts with the notice.",
        )
        self.assertTrue(changed)
        self.assertEqual(rejected.verification_status, SavedSearchMatch.VerificationStatus.REJECTED)
        self.assertEqual(queue_approved_notice_notifications(self.notice.pk), [])
        self.assertFalse(NotificationLog.objects.exists())

    def test_verified_match_can_be_revoked_and_pending_delivery_is_cancelled(self):
        subscription = self.make_subscription()
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Evidence reviewed.",
        )
        notification = NotificationLog.objects.get(subscription=subscription, notice=self.notice)

        revoked, changed = revoke_property_match_verification(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="New document evidence contradicts the earlier review.",
        )

        notification.refresh_from_db()
        self.assertTrue(changed)
        self.assertEqual(revoked.verification_status, SavedSearchMatch.VerificationStatus.REVOKED)
        self.assertEqual(notification.status, NotificationLog.Status.FAILED)
        self.assertFalse(evaluate_saved_search_match(revoked)["eligible_for_alert"])
        repeated, changed_again = revoke_property_match_verification(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Repeated revoke.",
        )
        self.assertFalse(changed_again)
        self.assertEqual(repeated.pk, revoked.pk)

    def test_changed_canonical_evidence_invalidates_verification(self):
        self.make_subscription()
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Evidence reviewed.",
        )
        additional = NoticeEntity.objects.create(
            notice=self.notice,
            entity_type=NoticeEntity.EntityType.SURVEY_NUMBER,
            value="123/4",
            source_text="Additional matching identifier evidence",
        )

        match_approved_notice(self.notice.pk)
        self.match.refresh_from_db()

        self.assertTrue(self.match.is_current)
        self.assertEqual(self.match.verification_status, SavedSearchMatch.VerificationStatus.PENDING)
        self.assertEqual(self.match.verification_evidence, [])
        self.assertNotEqual(self.match.matched_criteria, [])
        self.assertTrue(self.match.verification_history.filter(
            action=PropertyMatchVerificationHistory.Action.INVALIDATED,
        ).exists())
        self.assertEqual(queue_approved_notice_notifications(self.notice.pk), [])

    def test_changed_saved_search_criteria_blocks_delivery_before_refresh(self):
        self.make_subscription()
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Evidence reviewed.",
        )
        SavedSearchCriteria.objects.filter(
            saved_search=self.search,
            field_type=SavedSearchCriteria.FieldType.LOCATION,
        ).update(search_value="Village: DifferentPlace")

        self.match.refresh_from_db()
        self.assertFalse(evaluate_saved_search_match(self.match)["eligible_for_alert"])
        self.assertEqual(queue_approved_notice_notifications(self.notice.pk), [])

    def test_removed_match_becomes_invalidated_and_history_is_retained(self):
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Evidence reviewed.",
        )
        NoticeEntity.objects.filter(pk=self.entities[0].pk).delete()

        match_approved_notice(self.notice.pk)
        self.match.refresh_from_db()

        self.assertFalse(self.match.is_current)
        self.assertEqual(self.match.verification_status, SavedSearchMatch.VerificationStatus.INVALIDATED)
        self.assertTrue(self.match.verification_history.filter(
            action=PropertyMatchVerificationHistory.Action.INVALIDATED,
        ).exists())

    def test_notice_rejection_and_opt_out_block_delivery_retries(self):
        subscription = self.make_subscription()
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Evidence reviewed.",
        )
        record = NotificationLog.objects.get(subscription=subscription, notice=self.notice)
        subscription.is_opted_in = False
        subscription.is_active = False
        subscription.opted_out_at = self.notice.created_at
        subscription.save(update_fields=["is_opted_in", "is_active", "opted_out_at", "updated_at"])
        provider = type("Provider", (), {"send": lambda *args, **kwargs: self.fail("delivery should be blocked")})()

        failed, sent = deliver_notification(record.pk, provider=provider)

        self.assertFalse(sent)
        self.assertEqual(failed.status, NotificationLog.Status.FAILED)

    def test_notice_rejection_blocks_already_queued_delivery(self):
        subscription = self.make_subscription()
        verify_property_match(
            match_id=self.match.pk,
            administrator=self.admin,
            remarks="Evidence reviewed.",
        )
        record = NotificationLog.objects.get(subscription=subscription, notice=self.notice)
        self.notice.status = Notice.Status.REJECTED
        self.notice.save(update_fields=["status", "updated_at"])
        provider = type("Provider", (), {"send": lambda *args, **kwargs: self.fail("delivery should be blocked")})()

        failed, sent = deliver_notification(record.pk, provider=provider)

        self.assertFalse(sent)
        self.assertEqual(failed.status, NotificationLog.Status.FAILED)
        self.assertIn("no longer approved", failed.error_message)

    def test_verification_api_is_admin_only_and_returns_evidence_history(self):
        client = APIClient()
        client.force_authenticate(self.customer)
        path = f"/api/v1/property-match-verifications/{self.match.pk}/verify/"
        response = client.post(path, {"remarks": "No."}, format="json")
        self.assertIn(response.status_code, (401, 403))

        client.force_authenticate(self.admin)
        pending = client.get("/api/v1/property-match-verifications/")
        self.assertEqual(pending.status_code, 200)
        self.assertIn(self.match.pk, {row["id"] for row in pending.data["results"]})
        evidence = client.get(f"/api/v1/property-match-verifications/{self.match.pk}/evidence/")
        self.assertEqual(evidence.status_code, 200)
        self.assertTrue(evidence.data["extracted_entities"])
        verified = client.post(path, {"remarks": "Administrator evidence review."}, format="json")
        self.assertEqual(verified.status_code, 200)
        history = client.get(f"/api/v1/property-match-verifications/{self.match.pk}/history/")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data[-1]["action"], "VERIFIED")


class ConcurrentPropertyMatchVerificationTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.admins = [
            User.objects.create_user(
                username=f"concurrent-verifier-{index}",
                password="secret",
                is_staff=True,
            )
            for index in (1, 2)
        ]
        customer = User.objects.create_user(username="concurrent-verification-customer")
        self.notice = Notice.objects.create(title="Concurrent synthetic notice", status=Notice.Status.APPROVED)
        NoticeEntity.objects.bulk_create([
            NoticeEntity(notice=self.notice, entity_type="SURVEY_NUMBER", value="123/4"),
            NoticeEntity(notice=self.notice, entity_type="LOCATION", value="Village: Ramanagara"),
        ])
        search = PropertyMatchVerificationTests.make_search(customer, "Concurrent search")
        match_approved_notice(self.notice.pk)
        self.match = SavedSearchMatch.objects.get(saved_search=search, notice=self.notice)

    def test_concurrent_verify_requests_create_one_decision(self):
        barrier = Barrier(2)

        def verify(index):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return verify_property_match(
                    match_id=self.match.pk,
                    administrator=self.admins[index],
                    remarks=f"Concurrent administrator review {index}.",
                )[1]
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            changed = list(executor.map(verify, (0, 1)))

        self.assertEqual(sorted(changed), [False, True])
        self.assertEqual(
            PropertyMatchVerificationHistory.objects.filter(
                match_id_snapshot=self.match.pk,
                action=PropertyMatchVerificationHistory.Action.VERIFIED,
            ).count(),
            1,
        )
