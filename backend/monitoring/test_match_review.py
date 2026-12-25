from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from matching.test_verified_associations import VerifiedAssociationTests
from matching.models import PropertyMatch

from monitoring.models import PropertyMatchReviewHistory
from monitoring.services.matching_persistence import persist_monitoring_candidate
from monitoring.services.match_review import review_property_match


class PropertyMatchReviewTests(TestCase):

    def setUp(self):
        VerifiedAssociationTests.setUp(self)

        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from io import StringIO

        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        self.user.groups.add(
            Group.objects.get(name="EstateGuard Managers")
        )

        VerifiedAssociationTests.submit(self)

        result = persist_monitoring_candidate(
            property=self.prop,
            notice=self.notice,
        )

        self.match_id = result["match_id"]

        self.user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="monitoring",
                codename="review_propertymatch",
            )
        )

    def review(self, decision="CONFIRMED"):
        return review_property_match(
            match_id=self.match_id,
            administrator=self.user,
            decision=decision,
            remarks="Administrator verified evidence",
            expected_status="PENDING_REVIEW",
        )

    def test_confirm_match(self):
        result = self.review()

        self.assertEqual(
            result["review_status"], "CONFIRMED"
        )

        self.assertEqual(
            PropertyMatchReviewHistory.objects.count(), 1
        )

        self.assertFalse(result["automatic_alert_allowed"])

    def test_unauthorized_review(self):
        self.user.groups.clear()
        self.user.user_permissions.clear()

        with self.assertRaises(PermissionDenied):
            self.review()

    def test_stale_evidence_blocked(self):
        self.notice.entities.update(
            source_text="Modified evidence"
        )

        with self.assertRaises(ValidationError):
            self.review()

        self.assertEqual(
            PropertyMatch.objects.get(
                pk=self.match_id
            ).review_status,
            "PENDING_REVIEW",
        )

    def test_reject_match(self):
        result = self.review("REJECTED")

        self.assertEqual(
            result["review_status"], "REJECTED"
        )

    def test_duplicate_review_blocked(self):
        self.review()

        with self.assertRaises(ValidationError):
            self.review()

    def test_employee_direct_review_permission_blocked(self):
        from django.contrib.auth.models import Group

        self.user.groups.clear()

        self.user.groups.add(
            Group.objects.get(name="EstateGuard Employees")
        )

        self.assertTrue(
            self.user.user_permissions.filter(
                codename="review_propertymatch",
                content_type__app_label="monitoring",
            ).exists()
        )

        with self.assertRaises(PermissionDenied):
            self.review()

        self.assertEqual(
            PropertyMatch.objects.get(
                pk=self.match_id
            ).review_status,
            "PENDING_REVIEW",
        )


class ConflictMatchReviewSafetyTests(TestCase):

    def setUp(self):
        PropertyMatchReviewTests.setUp(self)

        PropertyMatch.objects.filter(
            pk=self.match_id
        ).update(
            match_level="CONFLICT"
        )

    def test_conflicting_match_confirmation_blocked(self):

        from monitoring.models import CompanyAlert
        from notifications.models import CompanyAlertDelivery

        with self.assertRaisesMessage(
            ValidationError,
            "Conflicting property matches cannot be confirmed",
        ):
            review_property_match(
                match_id=self.match_id,
                administrator=self.user,
                decision="CONFIRMED",
                remarks="Synthetic conflicting match safety test",
                expected_status="PENDING_REVIEW",
            )

        match = PropertyMatch.objects.get(
            pk=self.match_id
        )

        self.assertEqual(
            match.review_status,
            "PENDING_REVIEW",
        )

        self.assertFalse(
            PropertyMatchReviewHistory.objects.filter(
                match_id=self.match_id
            ).exists()
        )

        self.assertFalse(
            CompanyAlert.objects.filter(
                match_id=self.match_id
            ).exists()
        )

        self.assertFalse(
            CompanyAlertDelivery.objects.filter(
                alert__match_id=self.match_id
            ).exists()
        )

    def test_conflicting_match_can_request_information(self):

        result = review_property_match(
            match_id=self.match_id,
            administrator=self.user,
            decision="NEEDS_INFORMATION",
            remarks="Additional evidence required",
            expected_status="PENDING_REVIEW",
        )

        self.assertEqual(
            result["review_status"],
            "NEEDS_INFORMATION",
        )

    def test_conflicting_match_can_be_rejected(self):

        result = review_property_match(
            match_id=self.match_id,
            administrator=self.user,
            decision="REJECTED",
            remarks="Verified conflicting property identifiers",
            expected_status="PENDING_REVIEW",
        )

        self.assertEqual(
            result["review_status"],
            "REJECTED",
        )


class ConflictAlertSafetyTests(TestCase):

    def setUp(self):
        PropertyMatchReviewTests.setUp(self)

    def test_conflicting_match_cannot_generate_alert(self):

        from monitoring.models import CompanyAlert
        from monitoring.services.alerts import generate_company_alert

        PropertyMatch.objects.filter(
            pk=self.match_id
        ).update(
            match_level="CONFLICT",
            review_status="CONFIRMED",
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Conflicting property matches cannot generate alerts",
        ):
            generate_company_alert(self.match_id)

        self.assertFalse(
            CompanyAlert.objects.filter(
                match_id=self.match_id
            ).exists()
        )

    def test_existing_conflict_alert_is_withdrawn(self):

        from monitoring.models import CompanyAlert, AlertHistory

        from monitoring.services.alert_validation import (
            validate_company_alert,
        )

        from notifications.models import CompanyAlertDelivery

        result = review_property_match(
            match_id=self.match_id,
            administrator=self.user,
            decision="CONFIRMED",
            remarks="Verified positive synthetic match",
            expected_status="PENDING_REVIEW",
        )

        alert_id = result["alert_id"]

        pending_ids = list(
            CompanyAlertDelivery.objects.filter(
                alert_id=alert_id,
                status__in=[
                    "WAITING_CONTACT",
                    "PENDING",
                    "RETRY_WAIT",
                ],
            ).values_list("pk", flat=True)
        )

        self.assertTrue(pending_ids)

        PropertyMatch.objects.filter(
            pk=self.match_id
        ).update(
            match_level="CONFLICT"
        )

        self.assertFalse(validate_company_alert(alert_id))

        alert = CompanyAlert.objects.get(pk=alert_id)

        self.assertEqual(alert.status, "WITHDRAWN")

        self.assertEqual(
            CompanyAlertDelivery.objects.filter(
                pk__in=pending_ids,
                status="CANCELLED",
            ).count(),
            len(pending_ids),
        )

        self.assertTrue(
            AlertHistory.objects.filter(
                alert_id=alert_id,
                action="WITHDRAWN",
                remarks__contains="Conflicting property matches",
            ).exists()
        )
