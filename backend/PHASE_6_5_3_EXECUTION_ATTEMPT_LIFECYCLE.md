# Phase 6.5.3 - Persistent Collection Execution Lifecycle

## Objective

Maintain persistent collection execution history and
protect collection operations against duplicate execution,
invalid ownership and concurrent state changes.

## Implemented Components

- CollectionExecutionAttempt database model.
- Migration 0006_collection_execution_attempts.
- Persistent execution retry eligibility.
- Default maximum of three execution retries.
- Unique execution tokens.
- Unique retry numbers per collection run.
- Database protection against multiple running attempts.
- Atomic initial execution claiming.
- Dual-record execution ownership validation.
- Atomic heartbeat synchronization.
- Atomic collection and attempt finalization.
- PDF registration ownership protection.
- PostgreSQL concurrency regression tests.

## Transaction and Ownership Rules

Collection operations acquire the collection run lock
before acquiring the execution attempt lock.

Protected database writes require valid execution
ownership.

Heartbeat and finalization operations update both
records within the same transaction.

Revoked or outdated execution tokens cannot perform
protected database writes.

## Verification

Reported regression results:

- Collection tests: 508 passed.
- Complete backend tests: 842 passed.
- Repeated concurrency tests: 70 passed.
- Seven distinct concurrency tests across ten rounds.
- Django system checks passed.
- Migration consistency checks passed.
- Git whitespace validation passed.

## Database Safety

Existing application database records remain unchanged.

Collection migrations 0003 through 0006 remain unapplied
to the application database.

Documents migration 0006 remains unapplied.

Production Celery workers must remain stopped during
this development checkpoint.

Recovery cron must remain in dry-run mode.

## Known Limitations

- Replacement execution is intentionally disabled.
- Persistent collection dispatch is not implemented.
- Automatic abandoned collection recovery is not enabled.
- Abandoned detection currently uses collection run data.
- Retry eligibility is not complete payload validation.
- Execution attempts do not retain individual document counts.
- Replacement test fixtures may preserve older heartbeat timestamps.
- Historical scheduled newspaper editions are unsupported.
- Repeated concurrency tests cannot establish absence
  of every possible race condition.
- Live collection worker crash recovery remains unverified.

## Next Phase

Phase 6.5.4 - Persistent Collection Dispatch.

Implement durable task identity, dispatch state tracking,
publication retries, atomic task consumption and
protection against outdated Celery messages before
enabling replacement collection execution.
