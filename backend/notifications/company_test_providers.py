"""Isolated Meta WhatsApp and Resend provider adapters."""

import json
import re
import urllib.error
import urllib.request

from django.conf import settings

from notifications.provider import ProviderResult
from notifications.company_test_safety import require_test_delivery


class TestProviderError(Exception):

    def __init__(self, message, *, outcome_unknown=False):
        super().__init__(message)
        self.outcome_unknown = outcome_unknown


def submit_request(
    *, endpoint, token, payload, provider, idempotency_key=None
):

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key

    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))

            if provider == "META":
                message_id = data["messages"][0]["id"]
            else:
                message_id = data["id"]

            if not isinstance(message_id, str) or not message_id:
                raise ValueError("Missing provider message ID")

            return ProviderResult(
                message_id=message_id,
                response={
                    "provider": provider,
                    "http_status": response.status,
                    "accepted": True,
                },
            )

    except urllib.error.HTTPError as error:
        raise TestProviderError(
            f"{provider} HTTP {error.code}",
            outcome_unknown=error.code not in {
                400, 401, 403, 404, 422, 429
            },
        ) from None

    except Exception:
        raise TestProviderError(
            f"{provider} submission outcome unknown.",
            outcome_unknown=True,
        ) from None


class CompanyTestWhatsAppProvider:

    def send(self, *, recipient, alert):

        require_test_delivery(
            channel="WHATSAPP",
            recipient=recipient,
            alert_id=alert.pk,
        )

        token = settings.COMPANY_TEST_META_ACCESS_TOKEN
        phone_id = settings.COMPANY_TEST_META_PHONE_NUMBER_ID
        version = settings.COMPANY_TEST_META_API_VERSION
        template = settings.COMPANY_TEST_META_TEMPLATE_NAME

        if not (
            token
            and re.fullmatch(r"[0-9]+", phone_id)
            and re.fullmatch(r"v[0-9]+\.[0-9]+", version)
            and template
        ):
            raise TestProviderError("Meta configuration incomplete.")

        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", recipient):
            raise TestProviderError("Invalid recipient number.")

        payload = {
            "messaging_product": "whatsapp",
            "to": recipient.lstrip("+"),
            "type": "template",
            "template": {
                "name": template,
                "language": {
                    "code": settings.COMPANY_TEST_META_TEMPLATE_LANGUAGE
                },
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {
                                "type": "text",
                                "text": str(alert.pk),
                            },
                            {
                                "type": "text",
                                "text": "EstateGuard test alert",
                            },
                        ],
                    }
                ],
            },
        }

        return submit_request(
            endpoint=(
                f"https://graph.facebook.com/"
                f"{version}/{phone_id}/messages"
            ),
            token=token,
            payload=payload,
            provider="META",
        )


class CompanyTestEmailProvider:

    def send(self, *, recipient, alert, delivery_id):

        require_test_delivery(
            channel="EMAIL",
            recipient=recipient,
            alert_id=alert.pk,
        )

        token = settings.COMPANY_TEST_RESEND_API_KEY
        sender = settings.COMPANY_TEST_RESEND_FROM_EMAIL

        if not token or not sender:
            raise TestProviderError("Resend configuration incomplete.")

        payload = {
            "from": sender,
            "to": [recipient],
            "subject": "[TEST] EstateGuard Property Notice Alert",
            "text": (
                "EstateGuard notification integration test.\n\n"
                f"Test alert reference: {alert.pk}\n\n"
                "This is a controlled test notification, "
                "not an actual legal or property warning."
            ),
        }

        return submit_request(
            endpoint="https://api.resend.com/emails",
            token=token,
            payload=payload,
            provider="RESEND",
            idempotency_key=f"estateguard-test-{delivery_id}",
        )
