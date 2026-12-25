from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone
from django.core.exceptions import ValidationError

from monitoring.models import CompanyAlert
from monitoring.test_company_alerts import CompanyAlertTests

from notifications.models import CompanyAlertDelivery
from notifications.company_delivery import queue_company_alert
from notifications.company_delivery_execution import execute_mock_delivery
from notifications.company_delivery_recovery import (
    record_delivery_failure,
    recover_company_deliveries,
)


@override_settings(
    WHATSAPP_DELIVERY_ENABLED=False,
    WHATSAPP_USE_MOCK_PROVIDER=True,
)
class CompanyDeliveryTests(TestCase):

    def setUp(self):
        fixture = CompanyAlertTests(
            "test_confirmation_generates_alert"
        )
        fixture.setUp()
        fixture.test_confirmation_generates_alert()

        self.alert = CompanyAlert.objects.get()
        result = queue_company_alert(self.alert.pk)

        self.delivery = CompanyAlertDelivery.objects.get(
            pk=result["delivery_id"]
        )

    def test_queue_is_idempotent(self):
        result = queue_company_alert(self.alert.pk)

        self.assertFalse(result["created"])
        self.assertEqual(
            result["delivery_id"], self.delivery.pk
        )
        self.assertEqual(
            self.delivery.status, "WAITING_CONTACT"
        )

    def test_mock_delivery_is_idempotent(self):
        self.delivery.recipient_key = "MOCK:TEST"
        self.delivery.status = "PENDING"
        self.delivery.save()

        result = execute_mock_delivery(self.delivery.pk)
        self.assertTrue(result["executed"])

        result = execute_mock_delivery(self.delivery.pk)
        self.assertFalse(result["executed"])

        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "MOCK_SENT")
        self.assertEqual(self.delivery.attempt_count, 1)

    def test_real_recipient_blocked(self):
        self.delivery.status = "PENDING"
        self.delivery.recipient_key = "REAL:TEST"
        self.delivery.save()

        with self.assertRaises(ValidationError):
            execute_mock_delivery(self.delivery.pk)

    def test_known_failure_schedules_retry(self):
        self.delivery.status = "SUBMITTING"
        self.delivery.attempt_count = 1
        self.delivery.save()

        status = record_delivery_failure(
            self.delivery.pk,
            expected_attempt=1,
            definitely_not_sent=True,
        )

        self.assertEqual(status, "RETRY_WAIT")

        self.delivery.refresh_from_db()
        self.assertIsNotNone(self.delivery.next_retry_at)

    def test_unknown_outcome_not_retried(self):
        self.delivery.status = "SUBMITTING"
        self.delivery.attempt_count = 1
        self.delivery.save()

        status = record_delivery_failure(
            self.delivery.pk,
            expected_attempt=1,
        )

        self.assertEqual(status, "UNKNOWN")

    def test_interrupted_delivery_recovery(self):
        CompanyAlertDelivery.objects.filter(
            pk=self.delivery.pk
        ).update(
            status="SUBMITTING",
            attempt_count=1,
            updated_at=timezone.now() - timedelta(minutes=10),
        )

        preview = recover_company_deliveries()
        self.assertEqual(preview["selected"], 1)
        self.assertEqual(preview["recovered"], 0)

        result = recover_company_deliveries(apply=True)
        self.assertEqual(result["recovered"], 1)

        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "UNKNOWN")

    def test_automatic_mock_delivery(self):

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        self.delivery.recipient_key = "MOCK:TEST"
        self.delivery.status = "PENDING"
        self.delivery.save()

        result = execute_due_mock_deliveries()

        self.assertEqual(result["executed"], 1)
        self.assertFalse(result["external_delivery"])

        self.delivery.refresh_from_db()

        self.assertEqual(self.delivery.status, "MOCK_SENT")

        repeated = execute_due_mock_deliveries()

        self.assertEqual(repeated["executed"], 0)

    def test_automatic_retry_respects_due_time(self):

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        self.delivery.recipient_key = "MOCK:TEST"
        self.delivery.status = "RETRY_WAIT"
        self.delivery.attempt_count = 1
        self.delivery.next_retry_at = (
            timezone.now() + timedelta(minutes=10)
        )
        self.delivery.save()

        result = execute_due_mock_deliveries()
        self.assertEqual(result["selected"], 0)

        self.delivery.next_retry_at = (
            timezone.now() - timedelta(minutes=1)
        )
        self.delivery.save()

        result = execute_due_mock_deliveries()

        self.assertEqual(result["executed"], 1)

        self.delivery.refresh_from_db()

        self.assertEqual(self.delivery.status, "MOCK_SENT")
        self.assertEqual(self.delivery.attempt_count, 2)

    def test_automation_excludes_unsafe_deliveries(self):

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        cases = [
            ("UNKNOWN", "MOCK:TEST", ""),
            ("CANCELLED", "MOCK:TEST", ""),
            ("WAITING_CONTACT", "UNASSIGNED", ""),
            ("PENDING", "REAL:TEST", ""),
            ("PENDING", "MOCK:TEST", "synthetic-address"),
        ]

        for status, key, address in cases:

            with self.subTest(status=status, key=key):

                self.delivery.status = status
                self.delivery.recipient_key = key
                self.delivery.recipient_address = address
                self.delivery.save()

                result = execute_due_mock_deliveries()

                self.assertEqual(result["selected"], 0)

    @override_settings(
        COMPANY_MOCK_DELIVERY_AUTOMATION_ENABLED=False
    )
    def test_automation_disabled_by_default(self):

        from notifications.tasks import (
            execute_due_mock_deliveries_task,
        )

        result = execute_due_mock_deliveries_task.run()

        self.assertEqual(result["status"], "DISABLED")
        self.assertFalse(result["external_delivery"])
