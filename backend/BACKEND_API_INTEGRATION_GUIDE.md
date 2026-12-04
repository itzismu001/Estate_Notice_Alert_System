# Backend API Integration Guide

## Base URL and authentication

The API base path is `/api/v1/`. The backend uses Django session authentication for the customer portal and admin, with CSRF protection for state-changing session requests. DRF also has Basic Authentication enabled globally, although customer-auth views explicitly use session authentication. A DRF API index is available at `/api/v1/`; there is no generated OpenAPI/Swagger endpoint.

For the customer portal:

1. `GET /api/v1/customer/auth/csrf/` to obtain the CSRF token and cookie.
2. `POST /api/v1/customer/auth/register/` or `POST /api/v1/customer/auth/login/`, sending the session cookie and CSRF token.
3. Send the cookie on later requests and the CSRF token on POST/PATCH/PUT/DELETE requests.
4. `GET /api/v1/customer/auth/me/` returns the active customer profile; `POST /api/v1/customer/auth/logout/` ends the session.

Login, registration, and CSRF bootstrap are public and throttled. Customer data APIs require an authenticated active non-staff customer and scope records to that user. Admin operations require an administrator/staff account. The WhatsApp provider webhook is the exception: it is public at the HTTP layer and must pass token verification for GET or HMAC signature validation for POST.

## Customer workflows

| Method and path | Purpose / access |
| --- | --- |
| `GET /customer/auth/csrf/` | CSRF bootstrap; public, throttled |
| `POST /customer/auth/register/` | Customer registration; CSRF-protected, throttled |
| `POST /customer/auth/login/` | Session login; CSRF-protected, throttled |
| `GET /customer/auth/me/` | Current active customer profile |
| `POST /customer/auth/logout/` | End customer session; CSRF-protected |
| `POST /customer/notices/search/` | Search approved notices using typed, normalized criteria; paginated |
| `GET /customer/notices/{notice_id}/` | Retrieve a customer-visible approved notice |
| `GET, POST /saved-searches/` | List or create the current customer’s saved searches |
| `GET, PUT, PATCH, DELETE /saved-searches/{id}/` | Read/update/delete an owned saved search |
| `GET, POST /saved-search-criteria/` | List/create criteria; the related search must belong to the current customer |
| `GET, PUT, PATCH, DELETE /saved-search-criteria/{id}/` | Read/update/delete criteria for an owned search |
| `GET /saved-search-matches/` | List persisted matches for the current customer’s active searches and approved notices |
| `GET /saved-search-matches/{id}/` | Read an owned persisted match |
| `GET, POST /whatsapp-subscriptions/` | List or create the current customer’s WhatsApp subscription/consent record |
| `POST /whatsapp-subscriptions/{id}/opt_out/` | Opt out and deactivate an owned subscription |
| `GET /notification-history/` | Read notification records belonging to the current customer |

The saved-search match response now stores canonical evidence in `matched_criteria`. Each entry includes `criterion_index`, `field_type`, `search_value`, `match_type`, and an `entities` array containing `entity_id`, `entity_type`, original `value`, `confidence`, and match type. This replaces the earlier list of criterion IDs. Search results are possible matches; the API deliberately does not claim property identity or ownership.

WhatsApp subscription creation records consent, but customers cannot mark a phone number verified. Opt-out is available; there is no customer-facing opt-in reset or OTP verification. Property-match verification is administrator-only; customers cannot view or change identity decisions. A verified state describes internal notice-to-property identity review, not ownership, legal title, or absence of disputes.

## Administrator workflows

| Method and path | Purpose / access |
| --- | --- |
| `GET, POST /sources/` | List/create newspaper sources; admin |
| `GET, PUT, PATCH, DELETE /sources/{id}/` | Manage a source; admin |
| `GET, POST /collection-runs/` | List or create a manual persisted collection request; admin |
| `GET /collection-runs/{id}/` | Inspect a run and its persisted status |
| `POST /collection-runs/{id}/recover/` | Recover an abandoned execution attempt; admin |
| `POST /collection-runs/{id}/recover-dispatch/` | Recover an interrupted dispatch; admin |
| `GET, POST /scheduled-collection-sources/` | List/create schedule configuration; admin |
| `GET, PUT, PATCH, DELETE /scheduled-collection-sources/{id}/` | Manage schedule configuration; admin |
| `GET, POST /documents/` | List, inspect, or create source document metadata; admin |
| `POST /documents/upload/` | Upload and validate a PDF for registration; admin session |
| `GET /document-pages/`, `GET /document-pages/{id}/` | Inspect processed pages; admin |
| `GET /processing-jobs/`, `GET /processing-jobs/{id}/` | Inspect document processing status; admin |
| `GET /notices/`, `GET /notices/{id}/` | Review notice details; admin |
| `GET /notices/{id}/entities/` | Inspect extracted entities; admin |
| `GET /notices/{id}/evidence/` | Inspect extraction evidence; admin |
| `GET /notice-pages/{page_id}/crop/` | Retrieve a protected notice crop; admin |
| `POST /notices/{id}/approve/`, `POST /notices/{id}/reject/` | Record an administrator review decision |
| `PATCH /notices/{id}/correct-entity/` | Correct an extracted entity with audit history; admin |
| `POST /notices/search/` | Search notices from the admin review workspace |
| `GET /property-match-verifications/` | Paginated pending matches for approved notices and active searches/customers; admin |
| `GET /property-match-verifications/{match_id}/` | View one customer-specific notice match and verification state; admin |
| `GET /property-match-verifications/{match_id}/evidence/` | View matched criteria, extracted notice entities, and extraction evidence; admin |
| `POST /property-match-verifications/{match_id}/verify/` | Verify a pending match; JSON body requires `remarks`; admin |
| `POST /property-match-verifications/{match_id}/reject/` | Reject a pending match; JSON body requires `remarks`; admin |
| `POST /property-match-verifications/{match_id}/revoke/` | Revoke an existing verification; JSON body requires `remarks`; admin |
| `GET /property-match-verifications/{match_id}/history/` | View decision and invalidation history with evidence snapshots; admin |

Collection run creation accepts a `pdf_list` of source IDs, PDF URLs, titles, and optional publication dates. It persists the request before publishing a Celery task. Recovery operations are state-changing; recovery management commands default to dry-run, while the administrator API recovery actions apply a validated recovery immediately.

## Notification provider callbacks

`GET /whatsapp/webhook/` performs provider challenge verification using the configured verify token. `POST /whatsapp/webhook/` validates `X-Hub-Signature-256` with the configured app secret before updating delivery status or scheduling a retry. These routes are public only because the provider cannot use an administrator/customer session; invalid signatures return 403.

## Frontend gaps and integration notes

- There is no OpenAPI schema, generated client, phone OTP/number verification, or customer notification preference workflow beyond consent and opt-out.
- Alert eligibility requires an approved notice, exact canonical identifier and location evidence, a verified snapshot for that customer/search/notice match, an active saved search and customer, an active verified WhatsApp subscription, recorded consent, and no opt-out. Eligibility is rechecked before provider submission; changed matching evidence invalidates prior verification.
- A notification row is deduplicated by subscription and notice. External provider delivery is not guaranteed exactly once.
- Verification endpoints are internal administrator review tools. They do not certify ownership, legal title, or absence of disputes.
- Collection supports only the currently configured Indupaper/Hindustan Times Delhi source.
- The match evidence field changed from criterion IDs to canonical evidence objects. Clients should treat it as a JSON evidence structure, not an integer list.
- Production deployment must set `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, HTTPS/cookie/HSTS options, and `CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND` for the actual environment.

The merged frontend source was not edited as part of this backend integration.
