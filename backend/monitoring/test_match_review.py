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
