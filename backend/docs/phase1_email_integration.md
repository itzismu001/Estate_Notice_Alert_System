# EstateGuard Phase 1 Email Integration

## Scope

Phase 1 supports controlled Resend email testing.
WhatsApp activation and live testing are deferred to Phase 2.
Existing WhatsApp adapter code remains disabled.

## Implemented

- Resend email provider adapter.
- EstateGuard HTML and plain-text synthetic email templates.
- Consent verification and authorized recipient selection.
- Persistent notification delivery records.
- Delivery attempts and sanitized failure diagnostics.
- Resend idempotency keys.
- Controlled retry and recovery handling.
- Authenticated Resend webhook processing.
- Delivery status transition history.
- Isolated Celery notification automation.
- Separate inbound webhook settings without outbound credentials.

## Safety

All external notification delivery is disabled by default.
Automatic notification execution is disabled by default.
Credentials are supplied through environment variables.
Only authorized synthetic alerts and recipients are permitted
in the isolated notification test environment.

Test settings:
config.settings_notification_test

Webhook settings:
config.settings_notification_webhook

Test database:
estate_notice_notification_test

## Environment Variables

- COMPANY_TEST_NOTIFICATION_ENABLED
- COMPANY_TEST_EMAIL_ENABLED
- COMPANY_TEST_EMAIL_WEBHOOK_ENABLED
- COMPANY_TEST_NOTIFICATION_AUTOMATION_ENABLED
- COMPANY_TEST_EMAIL_RECIPIENTS
- COMPANY_TEST_ALERT_IDS
- COMPANY_TEST_RESEND_API_KEY
- COMPANY_TEST_RESEND_FROM_EMAIL
- COMPANY_TEST_RESEND_WEBHOOK_SECRET

Enablement flags default to false.
Never commit actual credential or recipient values.

## Email Webhook

POST /api/v1/company-test/email/webhook/

Supported events:

- email.sent
- email.delivered
- email.bounced
- email.failed

Webhook signatures and timestamps are validated.
Repeated status updates do not create duplicate transitions.
Delivered status is protected against regression.

## Validation

- Actual synthetic test email accepted by Resend.
- Provider dashboard recorded email opened.
- Signed webhook simulation passed.
- Invalid and expired signatures rejected.
- Duplicate status update simulation passed.
- Delivery status transitions validated.
- Django system checks passed.
- No pending model migrations.

## Pending and Limitations

- Live webhook callback validation remains pending because
  the temporary Cloudflare tunnel returned error 1033.
- Production sender domain and HTTPS endpoint are required.
- Production property alert template requires approval.
- Persistent webhook event ID deduplication is not implemented.
- Provider acceptance does not itself confirm delivery.
- Production automation requires additional integration validation.
- WhatsApp live testing is deferred to Phase 2.

This branch is intended for controlled integration testing,
not unrestricted production notification delivery.
