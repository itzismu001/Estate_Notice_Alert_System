# Saved Search Integration

## Existing interfaces and integration boundary

Saved searches and criteria existed in the `searches` app, and extracted notice properties are represented by `NoticeEntity`. Repository inspection found no existing customer property-matching service or interface. Matching here consumes the existing extracted entities and does not modify Ismail's extraction, classification, OCR, or property search algorithms. If Ismail's branch has a canonical matcher that is not present in this branch, wiring this service to that interface remains an integration dependency; do not merge branches without authorization.

## Matching behavior

When an administrator approves a notice, active saved searches are evaluated against the notice's already-persisted `NoticeEntity` rows. Exact comparison is case-insensitive equality; contains and partial comparison are case-insensitive substring matching. `ALL` requires every criterion to match; `ANY` requires one or more. Searches with no criteria do not match. Non-approved notices never generate matches.

`SavedSearchMatch` records one `(saved_search, notice)` pair with matched criterion ids. A database uniqueness constraint prevents duplicate records. Existing matches are returned only when their search remains active and the notice remains approved.

## Customer APIs

All saved-search endpoints require authentication and scope every query to `request.user`:

- `/api/v1/saved-searches/`: create/list/read/update/delete the authenticated user's saved searches.
- `/api/v1/saved-search-criteria/`: manage criteria only for searches owned by the authenticated user.
- `/api/v1/saved-search-matches/`: read matches for the authenticated user's active searches and approved notices.

The user id is read-only on create. Criteria cannot be attached to another customer's search. The implementation does not expose an algorithm for parsing free text or interpreting ambiguous property identifiers; those remain extraction/matching integration responsibilities.

## Database relationships

`SavedSearch.user -> User`; `SavedSearchCriteria.saved_search -> SavedSearch`; `SavedSearchMatch.saved_search -> SavedSearch`; `SavedSearchMatch.notice -> Notice`. `searches.0002_savedsearchmatch` creates the deduplicated match table and notice/time index.

Approved notice matching is synchronous within the review transaction. Notification records are created only for matching users with eligible verified WhatsApp subscriptions; Celery publication runs on commit.
