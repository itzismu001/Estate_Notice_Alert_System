"""Isolated mock delivery and persistent execution tracking."""

from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from monitoring.models import CompanyAlert
from monitoring.services.alerts import generate_company_alert

from notifications.models import (
    CompanyAlertDelivery,
    CompanyAlertDeliveryHistory,
)


def record_transition(delivery, status, action, remarks=""):
    previous = delivery.status
    delivery.status = status
    delivery.save()

    CompanyAlertDeliveryHistory.objects.create(
        delivery=delivery,
        action=action,
        previous_status=previous,
        new_status=status,
        remarks=remarks,
    )


class MockSubmissionFailure(Exception):
    pass


def simulate_mock_submission():
    return f"mock-{uuid4().hex}"


@transaction.atomic
def execute_mock_delivery(delivery_id):
    if not getattr(
        settings, "WHATSAPP_USE_MOCK_PROVIDER", False
    ):
        raise ValidationError("Mock provider is disabled")

    if getattr(settings, "WHATSAPP_DELIVERY_ENABLED", False):
        raise ValidationError("Real delivery must be disabled")

    reference = (
        CompanyAlertDelivery.objects
        .select_related("alert")
        .get(pk=delivery_id)
    )

    contact_delivery = reference.recipient_key.startswith(
        "CONTACT:"
    )

    if contact_delivery:

        if not getattr(
            settings,
            "COMPANY_CONTACT_MOCK_ENABLED",
            False,
        ):
            raise ValidationError(
                "Contact mock delivery is disabled"
            )

        from notifications.company_recipient_validation import (
            validate_pending_recipient,
        )

        if not validate_pending_recipient(delivery_id):

            reference.refresh_from_db()

            return {
                "delivery_id": reference.pk,
                "status": reference.status,
                "executed": False,
                "external_delivery": False,
            }

    result = generate_company_alert(
        reference.alert.match_id
    )

    if result["alert_id"] != reference.alert_id:
        raise ValidationError("Alert identity mismatch")

    alert = CompanyAlert.objects.select_for_update().get(
        pk=reference.alert_id
    )

    if alert.status != CompanyAlert.Status.ACTIVE:
        raise ValidationError("Alert is not active")

    delivery = (
        CompanyAlertDelivery.objects
        .select_for_update()
        .get(pk=delivery_id)
    )

    if delivery.alert_id != alert.pk:
        raise ValidationError("Delivery alert identity mismatch")

    if delivery.status not in ["PENDING", "RETRY_WAIT"]:
        return {
            "delivery_id": delivery.pk,
            "status": delivery.status,
            "executed": False,
        }

    if contact_delivery:

        if (
            not delivery.recipient_key.startswith("CONTACT:")
            or delivery.channel not in ["WHATSAPP", "EMAIL"]
            or not delivery.recipient_snapshot
        ):
            raise ValidationError("Invalid contact delivery")

    else:

        if not delivery.recipient_key.startswith("MOCK:"):
            raise ValidationError(
                "Only synthetic mock recipients are permitted"
            )

        if delivery.recipient_address:
            raise ValidationError(
                "Real recipient addresses are prohibited"
            )

    if delivery.message_snapshot != alert.message:
        raise ValidationError("Alert message has changed")

    if (
        delivery.next_retry_at
        and delivery.next_retry_at > timezone.now()
    ):
        return {
            "delivery_id": delivery.pk,
            "status": delivery.status,
            "executed": False,
        }

    if delivery.attempt_count >= delivery.max_attempts:
        delivery.error_message = "Retry limit reached"
        delivery.next_retry_at = None

        record_transition(
            delivery, "FAILED", "RETRY_EXHAUSTED"
        )

        return {
            "delivery_id": delivery.pk,
            "status": delivery.status,
            "executed": False,
        }

    delivery.attempt_count += 1
    delivery.next_retry_at = None

    record_transition(
        delivery, "SUBMITTING", "MOCK_ATTEMPT_STARTED"
    )

    try:
        delivery.provider_message_id = simulate_mock_submission()

    except MockSubmissionFailure:

        from notifications.company_delivery_recovery import (
            record_delivery_failure,
        )

        status = record_delivery_failure(
            delivery.pk,
            expected_attempt=delivery.attempt_count,
            definitely_not_sent=True,
        )

        return {
            "delivery_id": delivery.pk,
            "status": status,
            "executed": False,
            "external_delivery": False,
        }

    delivery.sent_at = timezone.now()
    delivery.error_message = ""

    record_transition(
        delivery,
        "MOCK_SENT",
        "MOCK_COMPLETED",
        "Simulated delivery only. No external message sent.",
    )

    return {
        "delivery_id": delivery.pk,
        "status": delivery.status,
        "executed": True,
        "external_delivery": False,
    }
