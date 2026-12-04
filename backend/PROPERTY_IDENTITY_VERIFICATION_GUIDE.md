# Property Identity Verification Guide

## Purpose and scope

This workflow records an administrator's internal assessment that a specific approved notice refers to the property represented by a particular customer's saved search. It is not government certification of ownership, legal title, or absence of disputes. The existing canonical matcher and its exact identifier plus geographic evidence requirements remain authoritative.

Verification belongs to one `SavedSearchMatch` (one saved search and one notice). Verifying one customer's match does not verify another customer's match for the same notice.

## States and audit record

- `PENDING`: canonical matching evidence exists and needs administrator review.
- `VERIFIED`: an authorized active staff user reviewed and accepted the evidence snapshot.
- `REJECTED`: an authorized active staff user rejected the pending match.
- `REVOKED`: a previous verification was withdrawn by an administrator.
- `INVALIDATED`: the canonical match disappeared or its evidence changed. A changed match returns to `PENDING` with a new review required.

The current match stores the decision user, decision time, review remarks, status, and an exact JSON snapshot of `matched_criteria`. `PropertyMatchVerificationHistory` stores immutable decision/invalidation events, actor, remarks, evidence and previous evidence, plus saved-search/notice/match ID snapshots. History survives deletion of the current match through nullable references and ID snapshots.

Verification requires an approved notice, active customer account and saved search, a current match, and complete canonical ALL-mode evidence with at least one exact typed property identifier and one exact location/address. A survey number or location alone is insufficient. A successful action snapshots the complete criteria evidence. Repeated verify/reject/revoke requests for the already-completed same state are idempotent and do not create duplicate decision events.

## Administrator API

All routes are under `/api/v1/property-match-verifications/` and require DRF `IsAdminUser` permission (an authenticated active staff user). Customer accounts receive 403 and cannot submit verification decisions. Session-authenticated state-changing requests require CSRF.

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/` | Paginated pending current matches for approved notices and active searches/customers (`page`, `page_size`, max 100). |
| `GET` | `/{match_id}/` | Inspect the customer-specific match, current status, evidence snapshot, and decision metadata. |
| `GET` | `/{match_id}/evidence/` | Inspect canonical matched criteria, all extracted notice entities, and extraction evidence, including page references. |
| `POST` | `/{match_id}/verify/` | Verify a pending match. JSON: `{"remarks":"Reviewed identifier and geographic evidence."}` |
| `POST` | `/{match_id}/reject/` | Reject a pending match. JSON requires nonblank `remarks` (max 5000 characters). |
| `POST` | `/{match_id}/revoke/` | Revoke a verified match. JSON requires nonblank `remarks`. |
| `GET` | `/{match_id}/history/` | Read the ordered decision and invalidation history. |

Invalid input returns 400; a stale or incompatible transition returns 409. Evidence and history are restricted to staff. The endpoints do not accept customer IDs or writable status/evidence fields from the caller; the authenticated administrator identity is recorded server-side.

## Notification policy

The notification queue and delivery-time check require all of the following:

1. Notice is approved.
2. The current saved-search match passes Ismail's canonical exact ALL-mode matching policy, including an exact identifier and exact geographic evidence.
3. Identity is `VERIFIED`, and the verification snapshot equals the current canonical evidence.
4. Saved search and customer are active.
5. WhatsApp subscription is active, verified, has recorded consent, and has no opt-out timestamp.
6. A unique notification record for the subscription/notice can be created or reused.

Eligibility is rechecked immediately before provider submission. Rejecting or revoking a match cancels queued/retry records when no other current eligible match for that customer/notice remains. Changed evidence resets the decision and snapshot and blocks later delivery; a removed match is retained as invalidated history. Notice rejection, deactivated search/customer, missing consent, unverified number, or opt-out also blocks delivery.

Database uniqueness prevents multiple notification rows for one subscription/notice. A worker crash or provider timeout can leave the external outcome unknown; the system does not claim exactly-once delivery by WhatsApp. Already submitted or in-flight messages cannot be recalled. Real delivery remains disabled unless explicitly configured; tests use a mock provider.

## Operational review

Administrators should compare the matched criterion, extracted entity value/type, source text, page-level extraction evidence, and notice context. Require distinct typed identity evidence plus location context, and document the reasoning in remarks. Escalate ambiguous, conflicting, low-quality, or incomplete evidence rather than verifying it. The verification is an internal matching judgment only.

Before production use, deploy migration `searches.0003_property_match_verification` after testing it against a disposable representative database, confirm administrator account controls and audit retention, set environment-specific security and Celery settings from `BACKEND_DEPLOYMENT_GUIDE.md`, and validate the workflow in staging with real delivery disabled.
