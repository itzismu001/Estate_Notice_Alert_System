from django.contrib.auth import get_user_model
from django.test import TestCase

from companies.models import CompanyContact

from companies.services.contact_consent import (
    change_contact_consent,
)

from monitoring.models import CompanyAlert
from monitoring import test_company_alerts as fixtures

from notifications.models import CompanyAlertDelivery

from notifications.company_recipient_resolution import (
    resolve_company_alert_recipients,
)

from notifications.company_recipient_validation import (
    validate_pending_recipient,
)


class RecipientIntegrationTests(TestCase):

    def setUp(self):

        fixture = fixtures.CompanyAlertTests(
            "test_confirmation_generates_alert"
        )

        fixture.setUp()
        fixture.test_confirmation_generates_alert()

        self.alert = CompanyAlert.objects.get()

        self.operator = get_user_model().objects.create_user(
            username="recipient-test-operator",
            is_staff=True,
            is_superuser=True,
        )

        self.contact = CompanyContact.objects.create(
            company=self.alert.company,
            name="Test Recipient",
            email="recipient@example.com",
            phone_number="+12025550102",
        )

    def change(self, action, revision=0, channel="EMAIL"):

        return change_contact_consent(
            contact_id=self.contact.pk,
            channel=channel,
            action=action,
            actor=self.operator,
            expected_destination=(
                self.contact.email
                if channel == "EMAIL"
                else self.contact.phone_number
            ),
            expected_revision=revision,
            reason="Integration test",
            consent_text="Synthetic test consent",
            verification_reference="TEST-ONLY",
        )

    def grant(self, channel="EMAIL"):

        consent = self.change("GRANTED", channel=channel)

        return self.change(
            "VERIFIED",
            consent.revision,
            channel,
        )

    def test_unconsented_contact_not_queued(self):

        result = resolve_company_alert_recipients(
            self.alert.pk
        )

        self.assertEqual(result["created"], 0)

    def test_verified_recipients_and_duplicates(self):

        self.grant("EMAIL")
        self.grant("WHATSAPP")

        first = resolve_company_alert_recipients(
            self.alert.pk
        )

        second = resolve_company_alert_recipients(
            self.alert.pk
        )

        self.assertEqual(first["created"], 2)
        self.assertEqual(second["created"], 0)

        deliveries = CompanyAlertDelivery.objects.filter(
            alert=self.alert,
            recipient_key__startswith="CONTACT:",
        )

        self.assertEqual(deliveries.count(), 2)

        for delivery in deliveries:

            self.assertTrue(delivery.recipient_snapshot)
            self.assertTrue(
                validate_pending_recipient(delivery.pk)
            )

    def test_withdrawn_consent_cancels_delivery(self):

        consent = self.grant()

        resolve_company_alert_recipients(
            self.alert.pk
        )

        delivery = CompanyAlertDelivery.objects.get(
            alert=self.alert,
            channel="EMAIL",
            recipient_key=f"CONTACT:{self.contact.pk}",
        )

        self.change("WITHDRAWN", consent.revision)

        self.assertFalse(
            validate_pending_recipient(delivery.pk)
        )

        delivery.refresh_from_db()

        self.assertEqual(delivery.status, "CANCELLED")
        self.assertEqual(delivery.attempt_count, 0)

        self.assertTrue(
            delivery.history.filter(
                action="RECIPIENT_INVALIDATED"
            ).exists()
        )

    def test_automatic_waiting_recipient_resolution(self):

        from notifications.company_recipient_automation import (
            execute_recipient_maintenance,
        )

        self.grant("WHATSAPP")

        result = execute_recipient_maintenance()

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["resolution"]["created"], 1)
        self.assertFalse(result["external_delivery"])

        delivery = CompanyAlertDelivery.objects.get(
            alert=self.alert,
            recipient_key=f"CONTACT:{self.contact.pk}",
            channel="WHATSAPP",
        )

        self.assertEqual(delivery.status, "PENDING")

        repeated = execute_recipient_maintenance()

        self.assertEqual(
            repeated["resolution"]["created"], 0
        )

    def test_automatic_consent_withdrawal(self):

        from notifications.company_recipient_automation import (
            execute_recipient_maintenance,
        )

        consent = self.grant("WHATSAPP")

        execute_recipient_maintenance()

        delivery = CompanyAlertDelivery.objects.get(
            alert=self.alert,
            recipient_key=f"CONTACT:{self.contact.pk}",
            channel="WHATSAPP",
        )

        self.change(
            "WITHDRAWN",
            consent.revision,
            "WHATSAPP",
        )

        result = execute_recipient_maintenance()

        self.assertEqual(
            result["reconciliation"]["cancelled"], 1
        )

        delivery.refresh_from_db()

        self.assertEqual(delivery.status, "CANCELLED")
        self.assertEqual(delivery.attempt_count, 0)

    def test_recipient_maintenance_disabled(self):

        from django.test import override_settings

        from notifications.tasks import (
            execute_recipient_maintenance_task,
        )

        with override_settings(
            COMPANY_RECIPIENT_MAINTENANCE_ENABLED=False
        ):
            result = execute_recipient_maintenance_task.run()

        self.assertEqual(result["status"], "DISABLED")
        self.assertFalse(result["external_delivery"])

    def test_contact_mock_delivery_both_channels(self):

        from django.test import override_settings

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        self.grant("EMAIL")
        self.grant("WHATSAPP")

        resolve_company_alert_recipients(self.alert.pk)

        with override_settings(
            COMPANY_CONTACT_MOCK_ENABLED=True,
            WHATSAPP_USE_MOCK_PROVIDER=True,
            WHATSAPP_DELIVERY_ENABLED=False,
        ):
            result = execute_due_mock_deliveries()
            repeated = execute_due_mock_deliveries()

        self.assertEqual(result["executed"], 2)
        self.assertEqual(repeated["executed"], 0)
        self.assertFalse(result["external_delivery"])

        deliveries = CompanyAlertDelivery.objects.filter(
            alert=self.alert,
            recipient_key__startswith="CONTACT:",
        )

        self.assertEqual(deliveries.count(), 2)

        for delivery in deliveries:
            self.assertEqual(delivery.status, "MOCK_SENT")
            self.assertEqual(delivery.attempt_count, 1)
            self.assertTrue(
                delivery.provider_message_id.startswith("mock-")
            )
            self.assertIsNone(delivery.delivered_at)

    def test_contact_mock_automatic_retry(self):

        from datetime import timedelta
        from unittest.mock import patch

        from django.test import override_settings
        from django.utils import timezone

        from notifications.company_delivery_execution import (
            MockSubmissionFailure,
        )

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        self.grant("WHATSAPP")
        resolve_company_alert_recipients(self.alert.pk)

        delivery = CompanyAlertDelivery.objects.get(
            alert=self.alert,
            recipient_key=f"CONTACT:{self.contact.pk}",
            channel="WHATSAPP",
        )

        with override_settings(
            COMPANY_CONTACT_MOCK_ENABLED=True,
            WHATSAPP_USE_MOCK_PROVIDER=True,
            WHATSAPP_DELIVERY_ENABLED=False,
        ):

            with patch(
                "notifications.company_delivery_execution."
                "simulate_mock_submission",
                side_effect=MockSubmissionFailure,
            ):
                execute_due_mock_deliveries()

            delivery.refresh_from_db()

            self.assertEqual(delivery.status, "RETRY_WAIT")
            self.assertEqual(delivery.attempt_count, 1)
            self.assertIsNotNone(delivery.next_retry_at)

            early = execute_due_mock_deliveries()

            self.assertEqual(early["executed"], 0)

            CompanyAlertDelivery.objects.filter(
                pk=delivery.pk
            ).update(
                next_retry_at=timezone.now()
                - timedelta(seconds=1)
            )

            result = execute_due_mock_deliveries()

        delivery.refresh_from_db()

        self.assertEqual(result["executed"], 1)
        self.assertEqual(delivery.status, "MOCK_SENT")
        self.assertEqual(delivery.attempt_count, 2)

    def test_withdrawal_blocks_mock_execution(self):

        from django.test import override_settings

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        consent = self.grant("WHATSAPP")

        resolve_company_alert_recipients(self.alert.pk)

        self.change(
            "WITHDRAWN",
            consent.revision,
            "WHATSAPP",
        )

        with override_settings(
            COMPANY_CONTACT_MOCK_ENABLED=True,
            WHATSAPP_USE_MOCK_PROVIDER=True,
            WHATSAPP_DELIVERY_ENABLED=False,
        ):
            result = execute_due_mock_deliveries()

        delivery = CompanyAlertDelivery.objects.get(
            alert=self.alert,
            recipient_key=f"CONTACT:{self.contact.pk}",
            channel="WHATSAPP",
        )

        self.assertEqual(result["executed"], 0)
        self.assertEqual(delivery.status, "CANCELLED")
        self.assertEqual(delivery.attempt_count, 0)

    def test_contact_mock_disabled_by_default(self):

        from django.test import override_settings

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        self.grant("WHATSAPP")
        resolve_company_alert_recipients(self.alert.pk)

        with override_settings(
            COMPANY_CONTACT_MOCK_ENABLED=False,
            WHATSAPP_USE_MOCK_PROVIDER=True,
            WHATSAPP_DELIVERY_ENABLED=False,
        ):
            result = execute_due_mock_deliveries()

        self.assertEqual(result["executed"], 0)

    def test_contact_mock_retry_exhaustion(self):

        from unittest.mock import patch
        from django.test import override_settings

        from notifications.company_delivery_execution import (
            MockSubmissionFailure,
        )

        from notifications.company_delivery_automation import (
            execute_due_mock_deliveries,
        )

        self.grant("WHATSAPP")
        resolve_company_alert_recipients(self.alert.pk)

        delivery = CompanyAlertDelivery.objects.get(
            alert=self.alert,
            recipient_key=f"CONTACT:{self.contact.pk}",
            channel="WHATSAPP",
        )

        CompanyAlertDelivery.objects.filter(
            pk=delivery.pk
        ).update(max_attempts=1)

        with override_settings(
            COMPANY_CONTACT_MOCK_ENABLED=True,
            WHATSAPP_USE_MOCK_PROVIDER=True,
            WHATSAPP_DELIVERY_ENABLED=False,
        ):
            with patch(
                "notifications.company_delivery_execution."
                "simulate_mock_submission",
                side_effect=MockSubmissionFailure,
            ):
                execute_due_mock_deliveries()

            repeated = execute_due_mock_deliveries()

        delivery.refresh_from_db()

        self.assertEqual(delivery.status, "FAILED")
        self.assertEqual(delivery.attempt_count, 1)
        self.assertIsNone(delivery.next_retry_at)
        self.assertEqual(repeated["executed"], 0)
