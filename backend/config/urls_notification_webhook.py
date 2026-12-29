from django.urls import path
from notifications.company_test_webhooks import CompanyTestResendWebhook

urlpatterns = [
    path(
        "api/v1/company-test/email/webhook/",
        CompanyTestResendWebhook.as_view(),
        name="isolated-resend-webhook",
    ),
]
