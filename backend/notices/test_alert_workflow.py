from django.contrib.auth.models import User
from django.test import TestCase

from notices.models import (
    Notice,
    NoticeEntity,
    ReviewHistory,
)

from searches.models import (
    SavedSearch,
    SavedSearchCriteria,
)

from notifications.models import NotificationLog

from notices.services.review_service import review_notice

from notices.services.saved_search_matching import (
    evaluate_saved_searches_for_notice,
)

from notices.services.notification_match_policy import (
    evaluate_notification_match,
)


class AlertWorkflowTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.reviewer = User.objects.create_user(
            username="workflow_admin",
            is_staff=True,
        )

        cls.customer = User.objects.create_user(
            username="workflow_customer",
        )

        cls.notice = Notice.objects.create(
            title="Property notice workflow test",
            status=Notice.Status.NEEDS_REVIEW,
        )

        NoticeEntity.objects.bulk_create([
            NoticeEntity(
                notice=cls.notice,
                entity_type="PROPERTY_NUMBER",
                value="Site No. ೧೨೫",
                confidence=Notice.Confidence.LOW,
                source_text="Synthetic property notice",
            ),
            NoticeEntity(
                notice=cls.notice,
                entity_type="LOCATION",
                value="Village: Ramanagara",
                confidence=Notice.Confidence.LOW,
                source_text="Synthetic property notice",
            ),
        ])

        cls.saved = SavedSearch.objects.create(
            user=cls.customer,
            name="My property",
            match_mode="ALL",
            is_active=True,
        )

        SavedSearchCriteria.objects.bulk_create([
            SavedSearchCriteria(
                saved_search=cls.saved,
                field_type="PROPERTY_NUMBER",
                search_value="Site 125",
                match_type="EXACT",
            ),
            SavedSearchCriteria(
                saved_search=cls.saved,
                field_type="LOCATION",
                search_value="Village: Ramanagara",
                match_type="EXACT",
            ),
        ])

    def approve(self):

        return review_notice(
            notice_id=self.notice.pk,
            reviewer=self.reviewer,
            new_status=Notice.Status.APPROVED,
            comments="Workflow test approval",
        )

    def evaluate(self):

        return evaluate_saved_searches_for_notice(
            notice_id=self.notice.pk
        )

    def test_complete_approval_matching_workflow(self):

        before = self.evaluate()

        self.assertEqual(
            before["matched_count"], 0
        )

        self.approve()

        report = self.evaluate()

        self.assertEqual(
            report["matched_count"], 1
        )

        match = report["matches"][0]

        self.assertEqual(
            match["saved_search_id"],
            self.saved.pk,
        )

        self.assertEqual(
            match["user_id"],
            self.customer.pk,
        )

        policy = evaluate_notification_match(match)

        self.assertTrue(
            policy["eligible_for_notification_review"]
        )

        self.assertFalse(
            policy["eligible_for_alert"]
        )

        self.assertFalse(
            policy["property_identity_verified"]
        )

        self.assertEqual(
            NotificationLog.objects.count(), 0
        )

    def test_rejected_notice_never_matches(self):

        review_notice(
            notice_id=self.notice.pk,
            reviewer=self.reviewer,
            new_status=Notice.Status.REJECTED,
            comments="Workflow rejection test",
        )

        self.assertEqual(
            self.evaluate()["matched_count"], 0
        )

    def test_approval_history_preserved(self):

        self.approve()

        self.evaluate()

        self.assertEqual(
            ReviewHistory.objects.filter(
                notice=self.notice
            ).count(),
            1,
        )

    def test_inactive_saved_search_blocked(self):

        self.approve()

        self.saved.is_active = False

        self.saved.save(
            update_fields=["is_active"]
        )

        self.assertEqual(
            self.evaluate()["matched_count"], 0
        )

    def test_inactive_customer_blocked(self):

        self.approve()

        self.customer.is_active = False

        self.customer.save(
            update_fields=["is_active"]
        )

        self.assertEqual(
            self.evaluate()["matched_count"], 0
        )

    def test_cross_identifier_type_blocked(self):

        self.approve()

        self.saved.criteria.filter(
            field_type="PROPERTY_NUMBER"
        ).update(
            search_value="Khata 125"
        )

        self.assertEqual(
            self.evaluate()["matched_count"], 0
        )

    def test_partial_match_not_notification_candidate(self):

        self.approve()

        self.saved.criteria.filter(
            field_type="PROPERTY_NUMBER"
        ).update(
            search_value="Site No. 12",
            match_type="PARTIAL",
        )

        report = self.evaluate()

        self.assertEqual(
            report["matched_count"], 1
        )

        policy = evaluate_notification_match(
            report["matches"][0]
        )

        self.assertFalse(
            policy["eligible_for_notification_review"]
        )

    def test_repeated_matching_has_no_side_effects(self):

        self.approve()

        before = NotificationLog.objects.count()

        first = self.evaluate()
        second = self.evaluate()

        self.assertEqual(first, second)

        self.assertEqual(
            NotificationLog.objects.count(),
            before,
        )

    def test_original_entity_values_preserved(self):

        before = list(
            self.notice.entities.order_by("id")
            .values_list(
                "value",
                "source_text",
                "confidence",
            )
        )

        self.approve()

        self.evaluate()

        after = list(
            self.notice.entities.order_by("id")
            .values_list(
                "value",
                "source_text",
                "confidence",
            )
        )

        self.assertEqual(before, after)
