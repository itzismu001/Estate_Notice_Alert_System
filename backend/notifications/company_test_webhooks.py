"""Authenticated Meta and Resend test webhooks."""

import base64
import hashlib
import hmac
import json
import time

from django.conf import settings
from django.http import HttpResponse
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.company_test_status import (
    update_test_delivery_status,
)


def webhook_enabled(channel):
    if settings.SETTINGS_MODULE not in {
        "config.settings_notification_test",
        "config.settings_notification_webhook",
    }:
        return False

    flags = {
        "EMAIL": "COMPANY_TEST_EMAIL_WEBHOOK_ENABLED",
        "WHATSAPP": "COMPANY_TEST_WHATSAPP_WEBHOOK_ENABLED",
    }

    flag = flags.get(channel)

    return bool(flag and getattr(settings, flag, False))


class CompanyTestMetaWebhook(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):

        if not webhook_enabled("WHATSAPP"):
            return HttpResponse(status=404)

        token = settings.COMPANY_TEST_META_WEBHOOK_VERIFY_TOKEN

        if (
            token
            and request.query_params.get("hub.mode") == "subscribe"
            and hmac.compare_digest(
                request.query_params.get("hub.verify_token", ""),
                token,
            )
        ):
            return HttpResponse(
                request.query_params.get("hub.challenge", ""),
                content_type="text/plain",
            )

        return HttpResponse(status=403)

    def post(self, request):

        if not webhook_enabled("WHATSAPP"):
            return Response(status=404)

        secret = settings.COMPANY_TEST_META_APP_SECRET

        expected = "sha256=" + hmac.new(
            secret.encode(),
            request.body,
            hashlib.sha256,
        ).hexdigest()

        supplied = request.headers.get(
            "X-Hub-Signature-256", ""
        )

        if not secret or not hmac.compare_digest(
            supplied, expected
        ):
            return Response(status=403)

        updated = 0
        unmatched = 0

        try:
            payload = json.loads(request.body)

            for entry in payload.get("entry", []):
                for change in entry.get("changes", []):

                    value = change.get("value", {})

                    if (
                        value.get("metadata", {}).get("phone_number_id")
                        != settings.COMPANY_TEST_META_PHONE_NUMBER_ID
                    ):
                        continue

                    for item in value.get("statuses", []):

                        event = {
                            "sent": "SENT",
                            "delivered": "DELIVERED",
                            "read": "DELIVERED",
                            "failed": "FAILED",
                        }.get(item.get("status"))

                        if not event:
                            continue

                        if update_test_delivery_status(
                            channel="WHATSAPP",
                            message_id=item.get("id"),
                            event=event,
                        ):
                            updated += 1
                        else:
                            unmatched += 1

        except (ValueError, TypeError, AttributeError):
            return Response(status=400)

        return Response(
            {"updated": updated, "unmatched": unmatched},
            status=503 if unmatched else 200,
        )


def verify_resend_signature(request):

    secret = settings.COMPANY_TEST_RESEND_WEBHOOK_SECRET

    if not secret.startswith("whsec_"):
        return False

    message_id = request.headers.get("svix-id", "")
    timestamp = request.headers.get("svix-timestamp", "")
    signatures = request.headers.get("svix-signature", "")

    try:
        if not message_id:
            return False

        if abs(time.time() - int(timestamp)) > 300:
            return False

        key = base64.b64decode(
            secret.removeprefix("whsec_"),
            validate=True,
        )

        if not key:
            return False

        content = (
            f"{message_id}.{timestamp}.".encode()
            + request.body
        )

        expected = base64.b64encode(
            hmac.new(
                key, content, hashlib.sha256
            ).digest()
        ).decode()

        return any(
            hmac.compare_digest(signature, "v1," + expected)
            for signature in signatures.split()
        )

    except (ValueError, TypeError):
        return False


class CompanyTestResendWebhook(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        if not webhook_enabled("EMAIL"):
            return Response(status=404)

        if not verify_resend_signature(request):
            return Response(status=403)

        try:
            payload = json.loads(request.body)

            event = {
                "email.sent": "SENT",
                "email.delivered": "DELIVERED",
                "email.bounced": "FAILED",
                "email.failed": "FAILED",
            }.get(payload.get("type"))

            if not event:
                return Response({"updated": False})

            updated = update_test_delivery_status(
                channel="EMAIL",
                message_id=payload.get("data", {}).get("email_id"),
                event=event,
            )

        except (ValueError, TypeError, AttributeError):
            return Response(status=400)

        return Response(
            {"updated": updated},
            status=200 if updated else 503,
        )
