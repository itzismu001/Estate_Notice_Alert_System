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


    def test_bounded_alert_validation(self):
        from monitoring.services.alert_validation import (
            validate_active_alerts,
        )

        self.confirm()

        report = validate_active_alerts(limit=1)

        self.assertEqual(report["checked"], 1)
        self.assertEqual(report["valid"], 1)
        self.assertEqual(report["failed"], 0)
        self.assertFalse(report["has_more"])

    def test_alert_validation_cursor(self):
        from monitoring.services.alert_validation import (
            validate_active_alerts,
        )

        self.confirm()
        alert = CompanyAlert.objects.get()

        report = validate_active_alerts(
            limit=1,
            after_id=alert.pk,
        )

        self.assertEqual(report["checked"], 0)
        self.assertIsNone(report["next_cursor"])

    def test_alert_validation_failure_isolated(self):
        from unittest.mock import patch
        from monitoring.services.alert_validation import (
            validate_active_alerts,
        )

        self.confirm()

        with patch(
            "monitoring.services.alert_validation.validate_company_alert",
            side_effect=RuntimeError("Synthetic failure"),
        ):
            report = validate_active_alerts(limit=10)

        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["failed"], 1)
        self.assertEqual(
            report["errors"][0]["error"],
            "RuntimeError",
        )

        self.assertEqual(
            CompanyAlert.objects.get().status,
            "ACTIVE",
        )

    def test_invalid_alert_batch_arguments(self):
        from monitoring.services.alert_validation import (
            validate_active_alerts,
        )

        for limit in (0, -1, 501):
            with self.assertRaises(ValueError):
                validate_active_alerts(limit=limit)

        with self.assertRaises(ValueError):
            validate_active_alerts(after_id=-1)

    def test_repeated_withdrawal_is_idempotent(self):
        from monitoring.services.alert_validation import (
            validate_company_alert,
        )

        self.confirm()
        alert = CompanyAlert.objects.get()

        self.notice.entities.update(
            source_text="Changed reviewed evidence"
        )

        self.assertFalse(validate_company_alert(alert.pk))
        self.assertFalse(validate_company_alert(alert.pk))

        alert.refresh_from_db()

        self.assertEqual(alert.status, "WITHDRAWN")
        self.assertEqual(
            alert.history.filter(
                action="WITHDRAWN"
            ).count(),
            1,
        )


    def test_periodic_alert_validation_state(self):
        from monitoring.models import AlertValidationState
        from monitoring.services.alert_automation import (
            execute_periodic_alert_validation,
        )

        self.confirm()

        report = execute_periodic_alert_validation(limit=1)

        self.assertEqual(report["valid"], 1)
        self.assertEqual(report["saved_cursor"], 0)
        self.assertEqual(report["completed_cycles"], 1)
        self.assertFalse(report["external_delivery"])

        state = AlertValidationState.objects.get(
            key="company-alerts"
        )

        self.assertIsNotNone(state.last_checked_at)
        self.assertEqual(state.completed_cycles, 1)

    def test_periodic_validation_resumes_cursor(self):
        from unittest.mock import patch
        from monitoring.models import AlertValidationState
        from monitoring.services.alert_automation import (
            execute_periodic_alert_validation,
        )

        with patch(
            "monitoring.services.alert_automation.validate_active_alerts",
            return_value={
                "status": "COMPLETED",
                "has_more": True,
                "next_cursor": 100,
                "failed": 0,
            },
        ):
            execute_periodic_alert_validation(limit=100)

        state = AlertValidationState.objects.get(
            key="company-alerts"
        )

        self.assertEqual(state.cursor, 100)

        with patch(
            "monitoring.services.alert_automation.validate_active_alerts",
            return_value={
                "status": "COMPLETED",
                "has_more": False,
                "next_cursor": None,
                "failed": 0,
            },
        ) as validate:

            execute_periodic_alert_validation(limit=100)

            validate.assert_called_once_with(
                limit=100,
                after_id=100,
            )

        state.refresh_from_db()

        self.assertEqual(state.cursor, 0)
        self.assertEqual(state.completed_cycles, 1)

    def test_periodic_validation_disabled(self):
        from django.test import override_settings
        from monitoring.tasks import validate_active_alerts_task

        with override_settings(
            MONITORING_ALERT_VALIDATION_ENABLED=False
        ):
            report = validate_active_alerts_task()

        self.assertEqual(report["status"], "DISABLED")
        self.assertFalse(report["external_delivery"])


    def test_periodic_database_error_isolated(self):
        from unittest.mock import patch
        from django.db import IntegrityError, connection
        from monitoring.models import AlertValidationState
        from monitoring.services.alert_automation import (
            execute_periodic_alert_validation,
        )

        self.confirm()

        def database_failure(alert_id):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")

        with patch(
            "monitoring.services.alert_validation.validate_company_alert",
            side_effect=database_failure,
        ):
            report = execute_periodic_alert_validation(limit=10)

        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["failed"], 1)

        self.assertTrue(
            AlertValidationState.objects.filter(
                key="company-alerts"
            ).exists()
        )

        self.assertEqual(
            CompanyAlert.objects.get().status,
            "ACTIVE",
        )
