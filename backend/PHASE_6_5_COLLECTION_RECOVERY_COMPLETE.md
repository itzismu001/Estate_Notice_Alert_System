# Phase 6.5: Collection Dispatch and Recovery

## Implemented

Collection runs created from manual requests and scheduled Indupaper requests now receive durable dispatch rows with UUID v4 Celery task identities. Publication state is recorded before broker submission and after its result. The dispatch record contains publication attempt count, retry limit, last attempt, next retry, submission and consumption timestamps, and a sanitized error summary.

The dispatch state machine is `PENDING -> SUBMITTING -> SUBMITTED -> CONSUMED`. A broker error moves it to `RETRY_WAIT`; five publication attempts are allowed, with delays of 30, 60, 120, 240, and 480 seconds (capped at 900 seconds). A due retry keeps its existing task identity. A new execution generation after abandoned work receives a new task identity.

Workers validate the persisted dispatch id and task id and consume the dispatch in the same transaction that claims the collection run and creates its execution attempt. Duplicate, stale, terminal, mismatched, and unpersisted tasks cannot claim a persistent manual or scheduled run. Legacy direct execution remains supported for compatibility.

Collection recovery detects stale monitored attempts after a minimum 300 second heartbeat threshold. Apply mode revokes the old execution token and marks the attempt abandoned atomically before resetting the run and creating a replacement dispatch. Three retries are allowed after the initial execution. Exhaustion marks the run failed. Existing registered documents and the unique document hash/collection-run constraints remain in force.

Interrupted `SUBMITTING` dispatches recover to a bounded retry or `EXHAUSTED`. Admin-only endpoints support explicit stale run and dispatch recovery. `recover_abandoned_collections`, `recover_collection_dispatches`, and the read-only `inspect_abandoned_collections` command are available. Dry-run recovery paths do not save model state or publish Celery tasks. The shared recovery script includes collection and notification recovery stages and defaults to `--dry-run`.

## Database and lock order

`CollectionDispatch` belongs to a `CollectionRun` and has a globally unique Celery task id. A conditional unique constraint permits one active dispatch per run; check constraints bound publication attempts. Collection claims and recovery lock the collection run before the dispatch/attempt records. Replacement dispatch creation and ownership revocation share a transaction so a dispatch creation failure rolls back the recovery transition.

Migrations added by this work: `collection.0007_persistent_collection_dispatch` (already present as an uncommitted user change), `collection.0008_collectionrun_scheduled_local_date_and_more`, `collection.0009_alter_scheduledcollectionsource_collection_time`. They were applied only to the disposable test database during validation.

## Recovery operation

Preview first with `scripts/recover_dispatches.sh --dry-run`. Applying the script is an operator action and can publish retry tasks through the configured broker. Production unattended recovery remains disabled; this change does not install or alter cron entries.

## Validation status

The focused dispatch/recovery/scheduling/saved-search/notification tests passed 84 tests. The collection suite passed 577 tests. The full backend regression and isolated worker/Redis failure results are recorded in `POORNIMA_BACKEND_COMPLETION_REPORT.md` after those gates complete.

## Limits

Broker acceptance and downstream execution are not exactly-once. A process can die after a broker accepted a task or provider accepted a message but before the database recorded success. Durable identities, atomic database consumption, idempotent registration, and duplicate notification keys reduce duplicates but cannot eliminate ambiguous external side effects.
