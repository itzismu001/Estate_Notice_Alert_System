# Combined Backend Integration Report

## Integration scope and branch audit

This integration combines the requested backend changes on `integration/complete-estate-backend`.

| Item | Ref / result |
| --- | --- |
| Poornima source | `origin/feature/collection-automation-improvements` at `978f5fe4a0be140bf6c022bdd760e79caacbf326` |
| Previously tested Poornima commit | `b317dbd0e6708c7c8edaf7c11148377e7384f8ce` |
| Ismail source | `origin/feature/property-search-and-extraction` at `1e4ba852d0ddee346a199ca5eb889d3d77992db4` |
| Common ancestor | `c85220f1549b5b39ff1b0ac9da97d32cc910add8` |
| Initial checkout | Clean Poornima branch; no local changes |
| Integration branch | Created after verifying the name was unused |

Between `b317dbd` and `978f5fe4`, only `POORNIMA_BACKEND_COMPLETION_REPORT.md` changed (8 lines: 5 additions and 3 deletions). There were no later Python, migration, model, API, Celery, or test changes on Poornima’s branch.

Ismail’s latest branch adds the canonical property search engine, candidate filtering and identifier normalization, multilingual entity persistence, customer and authentication APIs, review/correction APIs, and admin inspection/cropping tools. It changes `config/settings.py`, `config/urls.py`, `documents/services/database_saver.py`, `documents/urls.py`, `notices/services/location_extractor.py`, `notices/urls.py`, and `notices/views.py`, and adds backend services, APIs, tests, and a frontend tree. The frontend files remain as supplied by Ismail; no frontend source was edited during this integration.

## Integration decisions

- The only textual merge conflict was in `config/urls.py`. The resolved configuration includes both branches’ route sets: collection, document, notice, saved-search, notification, customer, and authentication APIs.
- Saved-search persistence now uses Ismail’s `evaluate_saved_searches_for_notice` and canonical `match_notice` engine. It persists normalized entity evidence in `SavedSearchMatch.matched_criteria`, keeps customer ownership on each search, and removes stale matches. The response evidence is richer than the previous list of criterion IDs; the API guide documents the current shape.
- Ismail’s OCR, extraction, identifier normalization, and multilingual entity algorithms were retained without an independent rewrite.
- Ismail added no migration files. Poornima’s migrations were preserved as authored; no migration numbers needed renumbering.
- The canonical Ismail notification policy remains intact: exact ALL-mode identifier and geographic evidence are required, plus a per-customer saved-search/notice verification whose evidence snapshot equals the current canonical evidence. The administrator workflow records pending, verified, rejected, revoked, and invalidated states with actor, timestamp, remarks, evidence, and immutable history. Verification is scoped to one saved-search/notice pair.
- Ismail’s branch contains frontend work in the same commit as the backend work. It is present unchanged through branch integration, but this task made no frontend edits.

## Combined functionality

The integration retains persisted newspaper collection requests, configurable schedules, dispatch retry/recovery, task identity ownership, heartbeats, abandoned-run recovery, safe PDF registration, SHA256 deduplication, processing dispatch/retry, OCR and multilingual extraction, notice detection/crops, evidence and entity review, customer property search, saved searches, customer-scoped matching, WhatsApp subscription consent/opt-out, notification retry state, and admin/customer APIs.

Collection and processing task state stays in PostgreSQL while Redis carries Celery tasks. The recovery command remains dry-run by default. The existing collector configuration currently supports Indupaper for Hindustan Times Delhi.

## Migration validation

No migration conflicts or model relationship conflicts were found. The integrated migration graph retains the common-ancestor migrations and appends:

- `collection.0003` through `collection.0009` for persistent requests, attempts, dispatch, schedule fields, and lifecycle constraints;
- `notifications.0003` for bounded notification attempts/retry state;
- `searches.0002` for persisted, unique saved-search/notice matches;
- `searches.0003` for per-match verification state, current-match tracking, and audit history.

The `searches.0003` data migration creates a pending-history event for every existing saved-search match and copies its canonical evidence. A seeded legacy match upgraded with its evidence preserved, `PENDING` state, and one corresponding history row.

The integrated migrations were applied to a fresh isolated PostgreSQL database. A second disposable database was migrated to the common-ancestor state, seeded with synthetic source, document, collection, notice/entity, and saved-search rows, then upgraded to the integrated head. The rows and relationships survived. Introspection confirmed the nonempty-document-hash, active-collection-dispatch, and saved-search/notice uniqueness constraints. `makemigrations --check --dry-run` reported no changes, and `migrate --plan` reported no pending operations.

No migration was applied to the configured application database.

## Test and workflow results

All database tests used a fresh temporary PostgreSQL cluster, temporary Redis instance, isolated Celery queues, and temporary media under `/tmp`. No production worker was started.

- Full Django regression after final implementation: **1,306 passed, 0 failed**, 170.224 seconds; no tests skipped.
- Focused verification, notification-policy, saved-search, delivery, and CORS suites: **75 passed, 0 failed**, 39.969 seconds.
- PostgreSQL concurrency suites (collection dispatch, concurrent PDF registration, document recovery, property verification) repeated five times: **20 passed per run; 100 executions total**, 37.865 seconds.
- Fresh isolated PostgreSQL migration through `searches.0003`: passed.
- Representative legacy-match upgrade: passed; canonical evidence survived and one pending history record was backfilled.
- Django system checks and production `check --deploy` with synthetic environment configuration: no issues.
- Migration consistency: no changes detected; no pending migration operations.
- Compile checks and staged/unstaged Git whitespace checks: passed after documentation edits.
- API permission audit: passed after fixing its missing Django initialization. It reports the API index, CSRF/bootstrap, registration, login, and HMAC-protected WhatsApp webhook as public; application data routes require admin or authenticated customer permissions.

An isolated live recovery run set a due collection dispatch in retry state, invoked `recover_collection_dispatches --apply`, and verified that the republished task was consumed by the test worker. The run completed with 1 successful PDF. The document-processing worker then completed OCR/extraction, producing 2 synthetic notices, 10 entities, 2 evidence records, and generated crops. The dispatch was consumed, the document and processing job completed, and the registered SHA256 was 64 characters.

An isolated collection run registered a PDF and its worker completed OCR/extraction with 2 notices, 10 entities, 2 evidence records, and generated crops. For the second extracted notice, an exact saved search was created and an administrator approved it through the API (HTTP 200). The canonical match was `PENDING`; pre-verification notification count was zero. The administrator verified through the property-match API; repeating verification returned `changed: false`. The isolated Celery worker processed the task with the mock provider: status `SENT`, one attempt, and exactly one database row for that subscription/notice. Real delivery was disabled. A recovered collection dispatch was separately republished and observed to execute successfully. Rejection, revocation, changed entity/search evidence, missing consent, opt-out, post-queue notice rejection, unauthorized actions, retry behavior, concurrency, and customer isolation are covered by tests. The database deduplicates each subscription/notice row; external exactly-once delivery is not claimed.

No tests were reported skipped in the full Django run.

## Security and data-safety review

- Admin collection, source, document, notice-review, correction, crop, and all property-match verification APIs use `IsAdminUser`; customer attempts to verify return 401/403.
- Customer search, saved searches, matches, subscription, and notification history are authenticated and scoped to the current user. Customer property access additionally requires an active non-staff account.
- Registration and login are CSRF-protected and throttled. The WhatsApp webhook validates HMAC signatures; webhook tokens and provider credentials are environment settings.
- Notification queueing and immediate pre-delivery checks require an approved notice, current exact canonical match evidence, verified identity snapshot, active saved search/customer, active verified WhatsApp subscription, recorded consent, and no opt-out.
- Recovery commands default to dry-run. This integration used only `/tmp` databases/media and test-specific queues. It did not change crontab, query or modify production document ID 3, run production migrations, start production workers, or send real WhatsApp messages.
- Secrets were not copied into integration artifacts.

## Remaining limitations and delivery state

- Production requires environment-specific secrets, host/origin allowlists, HTTPS termination and secure-cookie configuration, Redis broker/result endpoints, private media storage, and provider callback configuration. Safe code defaults now disable DEBUG and real WhatsApp, require `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and both Celery endpoints when DEBUG is false, and support exact-origin CORS/CSRF/host configuration. See the deployment guide.
- The collector currently supports one provider/source configuration. Customer phone verification is admin-managed; no OTP workflow exists.
- There is no generated OpenAPI schema endpoint. See `BACKEND_API_INTEGRATION_GUIDE.md` for the current route contract and missing frontend-facing workflows.
- Property verification is an internal notice-to-property identity assessment, not proof of ownership, legal title, or absence of disputes. OTP phone verification remains unavailable.

## Git and deployment status

- Current branch: `integration/complete-estate-backend`.
- Source branches and `main` were not modified.
- Merge conflict resolution: only `config/urls.py`; all route families were retained.
- Integration merge commit: `4e881f125af6fb5d901eaf9502eef535963c32c2`.
- Push to `origin`: not completed. `git push origin integration/complete-estate-backend` could not authenticate (`could not read Username for 'https://github.com'`); the GitHub CLI is unavailable in this environment. No remote branch was updated, no force push was attempted, and `main` was not changed.
- Production migration status: not applied.
- Deployment readiness: **not production ready** until deployment-specific secrets, hosts/origins, HTTPS/proxy, Redis, media, provider callback, and production migration are reviewed and validated in staging. Real WhatsApp remains disabled by default.
