# Phase 6.4 - Collection Execution Safety

## Objective

Protect collection execution against duplicate workers,
interrupted execution, stale ownership, unauthorized PDF
registration and inconsistent collection finalization.

## Implemented Features

### Execution Tracking

- Unique UUID execution token.
- Execution start timestamp.
- Heartbeat monitoring eligibility.
- Last heartbeat timestamp.
- Worker hostname tracking.
- Celery task identity tracking.
- Ownership revocation timestamp.

### Atomic Execution Ownership

- PostgreSQL row-level locking.
- Atomic PENDING to RUNNING transition.
- Duplicate collection claim prevention.
- Execution token validation.
- Revoked ownership rejection.
- Ownership-protected finalization.

### Heartbeat Monitoring

- Background heartbeat worker.
- Independent database connections.
- Default 30-second heartbeat interval.
- Database failure handling.
- Heartbeat shutdown handling.
- Monitoring eligibility for autocommit execution.
- Manual and scheduled collection integration.

### Registration Safety

- Ownership validation before PDF registration.
- Execution token forwarding through PDF downloaders.
- Execution token forwarding through local registrars.
- Protection against revoked worker registration.
- Restricted standalone legacy registration.
- Rejection of tokenless monitored legacy registration.
- Ownership validation before collection operations.

### Abandoned Collection Detection

- Read-only stale heartbeat inspection.
- Default stale threshold of 300 seconds.
- Configurable inspection threshold.
- Collection run ID filtering.
- Result limit validation.
- Deterministic result ordering.
- Timestamp chronology validation.
- Datetime overflow protection.
- Consistent inspection timestamp.
- Sensitive execution token and payload exclusion.

### Management Command

    python manage.py inspect_abandoned_collections

Optional arguments:

    --collection-run-id
    --stale-seconds
    --limit

The command is read-only and does not recover,
republish or modify collection runs.

### Concurrency Validation

- Duplicate execution prevention.
- Ownership revocation versus registration.
- Ownership revocation versus finalization.
- Heartbeat refresh versus ownership revocation.
- Inspection before and after heartbeat refresh.
- Uncommitted heartbeat visibility.
- Heartbeat transaction rollback.
- Concurrent read-only inspection.

## Database Migrations

Collection:

- 0004_collection_execution_tracking
- 0005_collection_heartbeat_eligibility

The migrations were validated through Django test databases.

Actual database migrations remain unapplied.

## Verified Regression Results

Collection tests: 405 passed.
Complete backend tests: 739 passed.

Collection regression duration: 48.818 seconds.
Backend regression duration: 111.470 seconds.

Django system check: Passed.
Migration consistency check: Passed.
Git diff validation: Passed.

## Environment Safety

- Redis available.
- PostgreSQL available.
- Celery workers stopped.
- Recovery cron remains in dry-run mode.
- Actual database migrations remain unapplied.

## Known Limitations

- A stale heartbeat does not prove worker death.
- Inspection results represent a database snapshot.
- Recovery must revalidate ownership under a row lock.
- Heartbeat monitoring does not guarantee worker health.
- Heartbeat startup failures require recovery handling.
- Database lock delays may affect heartbeat updates.
- Revoked workers may continue external network operations.
- Registration fencing prevents unauthorized database writes,
  but does not immediately terminate external operations.
- Inconsistent execution metadata may require manual audit.
- Persistent payload presence does not prove payload validity.
- Historical scheduled editions are not currently supported.
- Automatic collection recovery is not yet implemented.
- Live collection worker-crash recovery remains unverified.
- Existing fitz deprecation warning remains unresolved.

## Next Phase

Phase 6.5 - Abandoned Collection Recovery and Retry Management.

Planned work:

- Atomic abandoned collection recovery.
- Execution ownership revocation.
- Persistent collection retry tracking.
- Retry limits and backoff.
- Safe task republication.
- Legacy request recovery restrictions.
- Recovery management commands.
- Concurrent recovery protection.
- Isolated live worker-crash validation.
