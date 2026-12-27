import hashlib
import hmac
import json

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.models import NotificationLog, WhatsAppSubscription
from notifications.serializers import NotificationLogSerializer, WhatsAppSubscriptionSerializer


class WhatsAppSubscriptionViewSet(viewsets.ModelViewSet):
    serializer_class = WhatsAppSubscriptionSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return WhatsAppSubscription.objects.filter(user=self.request.user).order_by("-created_at")

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated])
    def opt_out(self, request, pk=None):
        subscription = self.get_object()
        subscription.is_opted_in = False
        subscription.is_active = False
        subscription.opted_out_at = timezone.now()
        subscription.save(update_fields=["is_opted_in", "is_active", "opted_out_at", "updated_at"])
        return Response({"id": subscription.id, "is_opted_in": False, "is_active": False})


class NotificationHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationLogSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return NotificationLog.objects.filter(subscription__user=self.request.user).select_related("notice").order_by("-created_at")


class WhatsAppWebhookView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        if (request.query_params.get("hub.mode") == "subscribe" and
                hmac.compare_digest(request.query_params.get("hub.verify_token", ""), settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN) and
                settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN):
            return HttpResponse(request.query_params.get("hub.challenge", ""), content_type="text/plain")
        return HttpResponse(status=403)

    def post(self, request):
        secret = settings.WHATSAPP_APP_SECRET
        supplied = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest() if secret else ""
        if not secret or not hmac.compare_digest(supplied, expected):
            return Response({"detail": "Invalid webhook signature."}, status=status.HTTP_403_FORBIDDEN)
        try:
            payload = json.loads(request.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return Response({"detail": "Invalid webhook payload."}, status=status.HTTP_400_BAD_REQUEST)
        updates = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                for item in change.get("value", {}).get("statuses", []):
                    message_id = item.get("id")
                    status_value = item.get("status")
                    if not message_id:
                        continue
                    with transaction.atomic():
                        log = NotificationLog.objects.select_for_update().filter(provider_message_id=message_id).first()
                        if log is None:
                            continue
                        if status_value == "delivered":
                            log.status = NotificationLog.Status.DELIVERED
                            log.delivered_at = timezone.now()
                        elif status_value == "failed":
                            from datetime import timedelta
                            from notifications.services import retry_delay
                            log.error_message = "Provider reported delivery failure."
                            if log.attempt_count < log.max_attempts:
                                log.status = NotificationLog.Status.RETRY_WAIT
                                log.next_retry_at = timezone.now() + timedelta(seconds=retry_delay(log.attempt_count))
                            else:
                                log.status = NotificationLog.Status.FAILED
                                log.failed_at = timezone.now()
                                log.next_retry_at = None
                        else:
                            continue
                        log.provider_response = {**(log.provider_response or {}), "webhook_status": status_value}
                        log.save(update_fields=["status", "delivered_at", "failed_at", "next_retry_at", "error_message", "provider_response", "updated_at"])
                        updates.append(log.pk)
                        if log.status == NotificationLog.Status.RETRY_WAIT:
                            notification_id = log.pk
                            countdown = max(0, int((log.next_retry_at - timezone.now()).total_seconds()))
                            def enqueue_retry(notification_id=notification_id, countdown=countdown):
                                from notifications.tasks import send_whatsapp_notification
                                send_whatsapp_notification.apply_async(args=[notification_id], countdown=countdown)
                            transaction.on_commit(enqueue_retry)
        return Response({"updated": len(updates)})
