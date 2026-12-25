# EstateGuard Phase 1 Reporting API Contract

## Authentication

- Django session authentication.
- Active authorized internal accounts only.
- Backend role-based authorization.
- Read-only reporting endpoints.
- Private, no-store response caching.

## Reporting endpoints

Base URL: /api/monitoring/internal/

| Method | Path | Authorized roles | Filters |
|---|---|---|---|
| GET | overview/ | Owner, Manager, Employee | None |
| GET | summary/ | Owner, Manager | None |
| GET | runs/ | Owner, Manager, Employee | status |
| GET | schedules/ | Owner, Manager, Employee | None |
| GET | results/ | Owner, Manager, Employee | run_id, property_id, company_id, status |
| GET | pending-reviews/ | Owner, Manager, Employee | None |
| GET | reevaluations/ | Owner, Manager, Employee | status |
| GET | companies/{company_id}/alerts/ | Owner, Manager, Employee | None |
| GET | companies/{company_id}/deliveries/ | Owner, Manager | None |

All access requires the corresponding role permissions.

## Pagination

- Default limit: 50
- Maximum limit: 100
- Default offset: 0
- Response keys: count, limit, offset, results
- Overview and summary are not paginated.

## Monitoring runs

Fields: id, schedule__name, expected_sources, monitoring_date, status, total_documents,
completed_documents, failed_documents, total_properties,
processed_properties, total_candidates, started_at, completed_at.

## Monitoring schedules

Fields: id, name, monitoring_time, timezone, is_enabled,
updated_at.

Schedule configuration does not establish that Celery Beat
or a monitoring worker is running.

## Monitoring results

Fields: id, monitoring_run_id, property_id,
property__property_code, property__company_id, status,
coverage_status, notices_checked, candidate_count,
matching_version, processed_at.

## Pending match reviews

Fields: id, property_id, property__property_code,
property__company_id, property__company__name, notice_id,
match_level, match_score, review_status, created_at.

## Property matching APIs

Base URL: /api/v1/internal/

- GET property-matches/
- GET property-matches/{id}/
- GET property-matches/{id}/evidence/
- GET property-matches/{id}/history/
- POST property-matches/{id}/review/

Matching list pagination uses page and page_size.
Default page_size is 20; maximum is 100.

Final match review requires Manager or Owner authorization
and the required review permissions.

## Company alerts

Fields: id, company_id, match_id,
match__property__property_code, title, message,
status, created_at.

## Notification deliveries

Fields: id, alert_id, channel, status, attempt_count,
max_attempts, next_retry_at, sent_at, delivered_at,
created_at, updated_at.

Recipient addresses and consent snapshots are excluded.

Delivery statuses:

- WAITING_CONTACT
- PENDING
- SUBMITTING
- RETRY_WAIT
- MOCK_SENT
- SENT
- DELIVERED
- FAILED
- CANCELLED
- UNKNOWN

MOCK_SENT represents simulated delivery only.

## Monitoring reevaluations

Fields: id, monitoring_result_id,
monitoring_result__monitoring_run_id,
monitoring_result__property__property_code,
monitoring_result__property__company_id,
notice_id, association_review_id, match_id,
status, attempt_count, started_at, completed_at,
created_at, updated_at.

## Safety restrictions

- Real WhatsApp and email integration is postponed.
- Mock delivery does not contact external providers.
- Consent and evidence are revalidated before mock delivery.
- Invalid or withdrawn consent blocks pending delivery.
- Unknown delivery outcomes are not automatically retried.
- Absence of alerts does not establish legal clearance.

## Validation

- Combined authorization and notification tests: 72 passed.
- Controlled periodic Celery executions: 16 passed.
- Full combined regression: 2,236 tests passed. Populated positive notification validation pending.
- Employee reporting policy approved: overview and operational reports permitted; detailed summaries and delivery reports restricted.


## Final conflict safety validation

Conflicting matches are blocked from confirmation and alert generation. Invalid active alerts are withdrawn and pending deliveries cancelled when revalidated.

Full combined regression: 2,236/2,236 passed.

## Match review request

POST /api/v1/internal/property-matches/{id}/review/

Request fields:

- decision: CONFIRMED, REJECTED or NEEDS_INFORMATION
- expected_status: PENDING_REVIEW or NEEDS_INFORMATION
- remarks: mandatory, maximum 2000 characters
- confirm: true required for CONFIRMED

Successful response fields:

- match_id
- review_status
- history_id
- alert_id
- delivery_id
- automatic_alert_allowed

Conflicting matches cannot be confirmed.
Duplicate and stale review requests are rejected.
Employee accounts cannot confirm matches even when
review permissions are assigned directly.

The delivery_id may reference the initial waiting-contact
record. Use the company deliveries API for actual
recipient delivery statuses.

## Summary response

Manager and Owner summary response keys:

- monitoring
- results
- coverage
- match_reviews
- alerts
- deliveries
- disclaimer

Employees use overview/ instead of summary/.

## P32 final integration

The combined implementation includes nine reporting endpoints,
including monitoring schedules.

Employees may access operational reporting and monitoring overview.
Detailed summaries and notification delivery reports are restricted
to Managers and System Owners.

Service-level authorization prevents Employee match confirmation
even when permissions are assigned directly.

Populated end-to-end workflow tests are included.
Final combined regression validation is pending.

Real notification delivery remains disabled.
