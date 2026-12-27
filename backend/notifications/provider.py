import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings


class NotificationProviderError(Exception):
    pass


@dataclass
class ProviderResult:
    message_id: str
    response: dict


class MockWhatsAppProvider:
    """Local deterministic provider used by tests and development."""

    def send(self, *, phone_number, notice):
        return ProviderResult(
            message_id=f"mock-{notice.id}-{phone_number[-4:]}",
            response={"provider": "mock", "accepted": True},
        )


class MetaWhatsAppProvider:
    def send(self, *, phone_number, notice):
        if not settings.WHATSAPP_DELIVERY_ENABLED:
            raise NotificationProviderError("WhatsApp delivery is disabled.")
        token = settings.WHATSAPP_ACCESS_TOKEN
        phone_number_id = settings.WHATSAPP_PHONE_NUMBER_ID
        template_name = settings.WHATSAPP_TEMPLATE_NAME
        if not token or not phone_number_id or not template_name:
            raise NotificationProviderError("WhatsApp provider is not configured.")
        endpoint = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": settings.WHATSAPP_TEMPLATE_LANGUAGE},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": notice.title[:500]}, {"type": "text", "text": str(notice.id)}]}],
            },
        }
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
                message_id = data.get("messages", [{}])[0].get("id", "")
                safe_response = {"http_status": response.status, "message_id": message_id}
                return ProviderResult(message_id=message_id, response=safe_response)
        except urllib.error.HTTPError as error:
            # Do not persist or log provider response text or authorization data.
            raise NotificationProviderError(f"WhatsApp provider rejected the request (HTTP {error.code}).") from None
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError):
            raise NotificationProviderError("WhatsApp provider request failed.") from None


def get_whatsapp_provider():
    if getattr(settings, "WHATSAPP_USE_MOCK_PROVIDER", False):
        return MockWhatsAppProvider()
    return MetaWhatsAppProvider()
