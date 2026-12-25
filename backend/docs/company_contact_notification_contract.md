# EstateGuard — Company Contact and Notification Consent

## Ownership

Company contact and consent module: Ismail.
Alert delivery integration: Poornima.

## Models

- companies.CompanyContact
- companies.CompanyContactConsent
- companies.CompanyContactConsentHistory

Each company can have multiple contacts without customer user accounts.

CompanyContact fields:
company, name, designation, email, phone_number, is_active,
notes, created_by, updated_by, created_at, updated_at.

Supported channels:
- WHATSAPP
- EMAIL

Consent statuses:
- PENDING
- GRANTED
- WITHDRAWN
- INVALIDATED

## Recipient selection

Import:

from companies.services.contact_consent import (
    get_eligible_recipients,
    revalidate_recipient,
)

Use:

recipients = get_eligible_recipients(company_id)

Each eligible recipient includes:

- company_id
- contact_id
- consent_id
- consent_revision
- channel
- recipient_key
- recipient_address

recipient_key format: CONTACT:<contact_id>

Store the complete recipient snapshot with the delivery record.

## Eligibility requirements

- Company is active.
- Contact is active.
- Channel consent is GRANTED.
- Consent evidence is recorded.
- Destination verification evidence is recorded.
- Current destination matches the consent destination.
- Consent is not withdrawn.
- Latest consent history matches the current revision.

Verification is recorded by an authorized operator based on
actual evidence. Automatic OTP verification is not implemented.

Existing Company.email and Company.phone must not be used as
automatic consented recipient destinations.

## Delivery revalidation

Before dispatch or retry:

revalidate_recipient(**recipient_snapshot)

Returns True only when the recipient snapshot remains eligible.

If False, block or cancel the pending delivery according to
the delivery state machine. Do not substitute another destination
automatically.

Consent changes increment the consent revision. A snapshot
from an earlier revision is no longer eligible.

Revalidation establishes eligibility at check time. Integrate
with delivery claiming and cancellation. An in-flight provider
request cannot necessarily be recalled.

## Consent invalidation

- Email change invalidates email consent.
- Phone change invalidates WhatsApp consent.
- Contact name change invalidates active channel consent.
- Contact deactivation invalidates pending or granted consent.
- Reactivation does not restore consent automatically.
- Withdrawal requires fresh consent and verification before reuse.

## REST API

GET/POST /api/v1/internal/contacts/
GET/PATCH /api/v1/internal/contacts/<id>/
GET /api/v1/internal/contacts/<id>/consents/
POST /api/v1/internal/contacts/<id>/consent-actions/
GET /api/v1/internal/contacts/<id>/consent-history/

Consent actions:
GRANTED, VERIFIED, WITHDRAWN, VERIFICATION_REVOKED.

Use expected_revision=0 when no consent record exists.

Each consent action requires the expected destination,
expected revision and reason.

Stale revisions return HTTP 409.

## Safety

Contact creation does not imply consent.
Real external delivery must remain disabled until combined
integration testing and authorization are complete.

Do not bypass the consent services through direct ORM updates
or editable consent administration forms.
