from django.core.exceptions import ValidationError
from django.test import TestCase

from monitoring import test_match_review as fixtures

from monitoring.models import CompanyAlert, AlertHistory
from monitoring.services.alerts import generate_company_alert


class CompanyAlertTests(TestCase):

    def setUp(self):
        fixtures.PropertyMatchReviewTests.setUp(self)

    def confirm(self):
        return fixtures.PropertyMatchReviewTests.review(self)

    def test_confirmed_match_creates_single_alert(self):
        self.confirm()

        first = generate_company_alert(self.match_id)
        second = generate_company_alert(self.match_id)

        self.assertFalse(first["created"])
        self.assertFalse(second["created"])

        self.assertEqual(CompanyAlert.objects.count(), 1)
        self.assertEqual(AlertHistory.objects.count(), 1)

        alert = CompanyAlert.objects.get()

        self.assertEqual(
            alert.company_id,
            self.prop.company_id,
        )

        self.assertFalse(first["external_delivery"])

    def test_pending_match_blocked(self):
        with self.assertRaises(ValidationError):
            generate_company_alert(self.match_id)

        self.assertFalse(CompanyAlert.objects.exists())

    def test_stale_notice_blocked(self):
        self.confirm()

        self.notice.entities.update(
            source_text="Changed after confirmation"
        )

        with self.assertRaises(ValidationError):
            generate_company_alert(self.match_id)

        self.assertEqual(CompanyAlert.objects.count(), 1)

    def test_rejected_match_blocked(self):
        fixtures.PropertyMatchReviewTests.review(
            self, "REJECTED"
        )

        with self.assertRaises(ValidationError):
            generate_company_alert(self.match_id)

    def test_stale_alert_withdrawn(self):
        from monitoring.services.alert_validation import (
            validate_company_alert,
        )

        self.confirm()

        result = generate_company_alert(self.match_id)

        self.notice.entities.update(
            source_text="Evidence changed"
        )

        self.assertFalse(
            validate_company_alert(result["alert_id"])
        )

        alert = CompanyAlert.objects.get(
            pk=result["alert_id"]
        )

        self.assertEqual(alert.status, "WITHDRAWN")

        self.assertEqual(
            alert.history.filter(action="WITHDRAWN").count(),
            1,
        )

    def test_valid_alert_remains_active(self):
        from monitoring.services.alert_validation import (
            validate_company_alert,
        )

        self.confirm()

        result = generate_company_alert(self.match_id)

        self.assertTrue(
            validate_company_alert(result["alert_id"])
        )

    def test_staff_customer_access_blocked(self):
        from django.core.exceptions import PermissionDenied
        from monitoring.services.alert_access import (
            get_company_alerts,
        )

        with self.assertRaises(PermissionDenied):
            get_company_alerts(self.user)

    def test_confirmation_generates_alert(self):
        result = self.confirm()

        self.assertIsNotNone(result["alert_id"])

        self.assertTrue(
            CompanyAlert.objects.filter(
                pk=result["alert_id"],
                match_id=self.match_id,
                company_id=self.prop.company_id,
            ).exists()
        )

    def test_company_customer_access_and_read_status(self):
        from django.contrib.auth import get_user_model
        from companies.models import CompanyMembership

        from monitoring.services.alert_access import (
            get_company_alerts,
            get_unread_alert_count,
            mark_alert_as_read,
            mark_alert_as_unread,
        )

        result = self.confirm()
        alert_id = result["alert_id"]

        customer = get_user_model().objects.create_user(
            username="alert-customer"
        )

        CompanyMembership.objects.create(
            company=self.prop.company,
            user=customer,
            role="VIEWER",
            is_active=True,
        )

        self.assertEqual(
            get_company_alerts(customer).count(), 1
        )

        self.assertEqual(
            get_unread_alert_count(customer), 1
        )

        mark_alert_as_read(
            user=customer,
            alert_id=alert_id,
        )

        self.assertEqual(
            get_unread_alert_count(customer), 0
        )

        mark_alert_as_unread(
            user=customer,
            alert_id=alert_id,
        )

        self.assertEqual(
            get_unread_alert_count(customer), 1
        )

    def test_nonmember_cannot_access_alert(self):
        from django.contrib.auth import get_user_model
        from django.core.exceptions import PermissionDenied

        from monitoring.services.alert_access import (
            get_company_alerts,
            mark_alert_as_read,
        )

        result = self.confirm()

        outsider = get_user_model().objects.create_user(
            username="outside-customer"
        )

        self.assertEqual(
            get_company_alerts(outsider).count(), 0
        )

        with self.assertRaises(PermissionDenied):
            mark_alert_as_read(
                user=outsider,
                alert_id=result["alert_id"],
            )
