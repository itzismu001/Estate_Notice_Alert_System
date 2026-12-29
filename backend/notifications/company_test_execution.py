"""Controlled external test delivery with persistent tracking."""

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from notifications.models import CompanyAlertDelivery
from notifications.company_delivery_execution import record_transition
from notifications.company_delivery_recovery import record_delivery_failure
from notifications.company_recipient_validation import validate_pending_recipient
from notifications.company_test_safety import require_test_delivery
from notifications.company_test_providers import (
    CompanyTestWhatsAppProvider,
    CompanyTestEmailProvider,
    TestProviderError,
)

from companies.services.contact_consent import revalidate_recipient
from monitoring.services.alerts import generate_company_alert

Delivery = CompanyAlertDelivery


@transaction.atomic(durable=True)
def claim_test_delivery(delivery_id):

    reference = Delivery.objects.select_related("alert").get(
        pk=delivery_id
    )

    require_test_delivery(
        channel=reference.channel,
        recipient=reference.recipient_address,
        alert_id=reference.alert_id,
    )

    if reference.status not in ["PENDING", "RETRY_WAIT"]:
        return None

    if not reference.recipient_key.startswith("CONTACT:"):
        raise ValidationError("Only validated contact deliveries are allowed.")

    if not validate_pending_recipient(delivery_id):
        return None

    delivery = Delivery.objects.select_for_update().get(
        pk=delivery_id
    )

    require_test_delivery(
        channel=delivery.channel,
        recipient=delivery.recipient_address,
        alert_id=delivery.alert_id,
    )

    if delivery.status not in ["PENDING", "RETRY_WAIT"]:
        return None

    if (
        delivery.next_retry_at
        and delivery.next_retry_at > timezone.now()
    ):
        return None

    if delivery.attempt_count >= delivery.max_attempts:
        delivery.next_retry_at = None
        delivery.error_message = "Retry limit reached"

        record_transition(
            delivery, "FAILED", "TEST_RETRY_EXHAUSTED"
        )

        return None

    if delivery.provider_message_id:
        raise ValidationError("Provider message already exists.")

    delivery.attempt_count += 1
    delivery.next_retry_at = None
    delivery.error_message = ""

    record_transition(
        delivery,
        "SUBMITTING",
        "TEST_SUBMISSION_STARTED",
    )

    return delivery


@transaction.atomic(durable=True)
def finalize_test_delivery(
    delivery_id, *, expected_attempt, message_id
):

    delivery = Delivery.objects.select_for_update().get(
        pk=delivery_id
    )

    if (
        delivery.status != "SUBMITTING"
        or delivery.attempt_count != expected_attempt
    ):
        raise ValidationError(
            "Delivery state changed. Manual reconciliation required."
        )

    if not isinstance(message_id, str) or not 1 <= len(message_id) <= 255:
        raise ValidationError("Invalid provider message ID.")

    delivery.provider_message_id = message_id
    delivery.sent_at = timezone.now()
    delivery.error_message = ""
    delivery.next_retry_at = None

    record_transition(
        delivery,
        "SENT",
        "TEST_PROVIDER_ACCEPTED",
        "Provider accepted submission; delivery not yet confirmed.",
    )

    return delivery.status


def execute_test_delivery(delivery_id):

    if connection.in_atomic_block:
        raise ValidationError(
            "External submission cannot run inside a transaction."
        )

    delivery = claim_test_delivery(delivery_id)

    if delivery is None:
        return {
            "delivery_id": delivery_id,
            "status": Delivery.objects.get(pk=delivery_id).status,
            "executed": False,
        }

    attempt = delivery.attempt_count

    try:
        with transaction.atomic():
            result = generate_company_alert(
                delivery.alert.match_id
            )

            if result["alert_id"] != delivery.alert_id:
                raise ValidationError("Alert identity changed.")

            if not revalidate_recipient(
                **delivery.recipient_snapshot
            ):
                raise ValidationError("Consent is no longer valid.")

            require_test_delivery(
                channel=delivery.channel,
                recipient=delivery.recipient_address,
                alert_id=delivery.alert_id,
            )

    except ValidationError:
        with transaction.atomic():
            current = Delivery.objects.select_for_update().get(
                pk=delivery.pk
            )

            if (
                current.status == "SUBMITTING"
                and current.attempt_count == attempt
            ):
                current.next_retry_at = None
                current.error_message = "Final authorization failed."

                record_transition(
                    current,
                    "CANCELLED",
                    "TEST_AUTHORIZATION_FAILED",
                )

        return {
            "delivery_id": delivery.pk,
            "status": Delivery.objects.get(pk=delivery.pk).status,
            "executed": False,
        }

    try:
        if delivery.channel == "WHATSAPP":
            result = CompanyTestWhatsAppProvider().send(
                recipient=delivery.recipient_address,
                alert=delivery.alert,
            )

        elif delivery.channel == "EMAIL":
            result = CompanyTestEmailProvider().send(
                recipient=delivery.recipient_address,
                alert=delivery.alert,
                delivery_id=delivery.pk,
            )

        else:
            raise ValidationError("Unsupported delivery channel.")

    except TestProviderError as exc:

        with transaction.atomic():
            status = record_delivery_failure(
                delivery.pk,
                expected_attempt=attempt,
                definitely_not_sent=not exc.outcome_unknown,
            )

            current = Delivery.objects.select_for_update().get(
                pk=delivery.pk
            )

            if (
                current.attempt_count == attempt
                and current.status == status
                and status in ["FAILED", "RETRY_WAIT", "UNKNOWN"]
            ):
                current.error_message = str(exc)[:255]

                record_transition(
                    current,
                    status,
                    "TEST_PROVIDER_ERROR",
                    str(exc)[:255],
                )

        return {
            "delivery_id": delivery.pk,
            "status": status,
            "executed": False,
            "provider_error": str(exc)[:255],
        }

    except Exception:

        status = record_delivery_failure(
            delivery.pk,
            expected_attempt=attempt,
            definitely_not_sent=False,
        )

        return {
            "delivery_id": delivery.pk,
            "status": status,
            "executed": False,
        }

    status = finalize_test_delivery(
        delivery.pk,
        expected_attempt=attempt,
        message_id=result.message_id,
    )

    return {
        "delivery_id": delivery.pk,
        "status": status,
        "executed": True,
        "provider_accepted": True,
        "delivery_confirmed": False,
    }
