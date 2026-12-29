from django.urls import path
from rest_framework.routers import DefaultRouter

from notifications.views import NotificationHistoryViewSet, WhatsAppSubscriptionViewSet, WhatsAppWebhookView

router = DefaultRouter()
router.register("whatsapp-subscriptions", WhatsAppSubscriptionViewSet, basename="whatsapp-subscription")
router.register("notification-history", NotificationHistoryViewSet, basename="notification-history")

urlpatterns = router.urls + [path("whatsapp/webhook/", WhatsAppWebhookView.as_view(), name="whatsapp-webhook")]

from notifications.company_test_webhooks import (
    CompanyTestMetaWebhook,
    CompanyTestResendWebhook,
)

urlpatterns += [
    path(
        "company-test/whatsapp/webhook/",
        CompanyTestMetaWebhook.as_view(),
        name="company-test-whatsapp-webhook",
    ),
    path(
        "company-test/email/webhook/",
        CompanyTestResendWebhook.as_view(),
        name="company-test-email-webhook",
    ),
]
