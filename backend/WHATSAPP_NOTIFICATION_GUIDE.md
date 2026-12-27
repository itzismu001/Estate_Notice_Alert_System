# WhatsApp Notification Guide

## Consent and eligibility

Customers manage only their own subscriptions at `/api/v1/whatsapp-subscriptions/`. Creation requires an E.164 phone number, an explicit `consent: true`, and the recorded consent statement. New subscriptions are unverified and cannot receive messages. Verification is intentionally an administrator-controlled operation until a real OTP/verification provider is implemented. `POST /{id}/opt_out/` revokes consent and disables that subscription immediately.

An alert record is created only after a notice is approved and matches an active saved search owned by the subscriber. Delivery rechecks notice approval, subscription active state, opt-in, verification, and opt-out state immediately before the provider call. `(subscription, notice)` is unique.

## Provider and credentials

Real delivery is disabled by default. Configure environment variables only in the deployment secret store:

```text
WHATSAPP_DELIVERY_ENABLED=false
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_TEMPLATE_NAME=
WHATSAPP_TEMPLATE_LANGUAGE=en
WHATSAPP_API_VERSION=v27.0
WHATSAPP_APP_SECRET=
WHATSAPP_WEBHOOK_VERIFY_TOKEN=
```

Set `WHATSAPP_DELIVERY_ENABLED=true` only after approved Meta WhatsApp Cloud API credentials and a template with two body parameters (notice title and notice id) are configured. Credentials are never returned by APIs or included in sanitized errors. Tests use the local mocked provider and never send messages or require paid credentials.

## Delivery and recovery

Approval creates persistent `NotificationLog` records and queues `notifications.send_whatsapp_notification` after commit. Status moves through `PENDING`, `SUBMITTING`, `SENT`, `DELIVERED`; failures move to `RETRY_WAIT` or terminal `FAILED`. Five attempts are allowed with exponential 30 second backoff capped at 900 seconds. The record stores the provider message id, safe response fields, attempt count, next retry, and sanitized failure reason.

`python manage.py recover_notification_deliveries --dry-run` previews pending, due, and interrupted deliveries. `--apply` queues them. The command is included in the shared recovery script, which defaults to dry-run. An interrupted call may have been accepted by the provider before a worker crashed; a retry can therefore duplicate an external message. Delivery is not exactly-once.

## APIs and webhook

- `GET/POST /api/v1/whatsapp-subscriptions/` manage the authenticated customer's subscriptions.
- `POST /api/v1/whatsapp-subscriptions/{id}/opt_out/` withdraw consent.
- `GET /api/v1/notification-history/` returns only that customer's records.
- `/api/v1/whatsapp/webhook/` validates the Meta challenge token and HMAC SHA-256 `X-Hub-Signature-256` before applying delivery status updates. The endpoint rejects requests when no app secret is configured.

The webhook stores only safe status data; untrusted provider bodies and authorization headers are not written to logs. Production delivery stays disabled until a deployment operator intentionally enables it.
