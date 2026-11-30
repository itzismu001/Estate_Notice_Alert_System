# Phase 4 - Worker Crash Recovery

## Status

Implementation completed.
Full local regression suite: 342/342 passed.
Production automatic recovery remains disabled.

Validation date: 29 November 2026.

## Objective

Recover interrupted document processing safely when
a Celery worker crashes or stops updating its heartbeat.

Preserve processing history, enforce retry limits,
prevent stale execution writes and avoid duplicate
notice extraction records.

## Execution Ownership

ProcessingJob includes:

- execution_token
- heartbeat_at
- worker_hostname
- ownership_revoked_at

Each processing attempt receives a unique execution token.

Database writes require valid execution ownership.
Revoked executions cannot save processing results,
update heartbeats or overwrite replacement job status.

## Heartbeat Monitoring

Default heartbeat interval: 30 seconds.
Minimum abandonment threshold: 300 seconds.

Heartbeat expiration identifies a potentially abandoned
execution. It does not independently confirm worker death.

Legacy jobs without execution tracking require
manual investigation and recovery.

## Automatic Recovery

Recovery acquires document and processing job locks.

Before recovery, the service validates:

- Document processing status
- Execution ownership
- Heartbeat expiration
- Competing active processing jobs
- Latest processing job identity
- Conflicting active dispatches
- Persistent retry limits

If recovery is permitted:

1. Mark the original job as FAILED.
2. Revoke its execution ownership.
3. Preserve the original execution identity.
4. Calculate the next persistent retry.
5. Return the document to DOWNLOADED.
6. Create a new persistent processing dispatch.

If retries are exhausted, mark the document FAILED
without creating another dispatch.

Recovery and dispatch creation are atomic.

Broker publication is handled separately.

## Dry-Run Safety

Dry-run is the default recovery mode.

The recovery preview:

- Does not save model records.
- Does not create persistent dispatches.
- Does not advance dispatch ID sequences.
- Does not publish Celery tasks.
- Uses projected retry calculations.
- Retains database row locks for consistency.

Apply mode verifies that persisted retry calculations
match the projected recovery state.

## Celery Worker-Loss Configuration

The document processing task uses:

- acks_late=True
- reject_on_worker_lost=True
- acks_on_failure_or_timeout=True
- track_started=True

These settings are task-specific.

Redelivered tasks with consumed dispatch identities
are skipped instead of creating duplicate jobs.

## Recovery Commands

Inspect potentially abandoned jobs:

    python manage.py inspect_abandoned_jobs

Preview abandoned job recovery:

    python manage.py recover_abandoned_jobs --dry-run

Preview recovery for a specific document:

    python manage.py recover_abandoned_jobs \
        --document-id DOCUMENT_ID --dry-run

Apply recovery only after operational approval:

    python manage.py recover_abandoned_jobs \
        --document-id DOCUMENT_ID --apply

Preview pending dispatch recovery:

    python manage.py recover_dispatches --dry-run

## Recovery Scheduler

The recovery script executes:

1. recover_abandoned_jobs
2. recover_interrupted_dispatches
3. recover_dispatches

Failure in one stage does not prevent subsequent
stages from running.

The script returns a nonzero exit code if any
recovery stage fails.

Local Cron executes the script every minute
with flock protection and dry-run mode.

Automatic submitted-dispatch recovery is not enabled.

## Live Worker Crash Test

The test used isolated infrastructure:

- PostgreSQL: estate_notice_crash_test
- Redis: port 6389
- Separate Celery queue
- Separate media directory
- Celery prefork worker

Test procedure:

1. Register a sample PDF.
2. Submit a persistent processing dispatch.
3. Verify live heartbeat updates.
4. Terminate the isolated worker child.
5. Observe broker redelivery.
6. Verify consumed dispatch protection.
7. Wait for genuine heartbeat expiration.
8. Preview abandoned job recovery.
9. Revoke the abandoned execution.
10. Create and submit a replacement dispatch.
11. Complete replacement processing.
12. Verify final database consistency.

Observed results:

- Original job: FAILED
- Original ownership: revoked
- Replacement job: COMPLETED
- Replacement retry count: 1
- Source document: COMPLETED
- Stored pages: 1
- Extracted notices: 2
- Extraction evidence records: 2
- Persistent dispatches: 2
- Running jobs: 0
- Duplicate processing jobs: 0

The live crash test passed before the final
recovery safety hardening.

The final hardening passed targeted and full
regression testing.

## Regression Testing

Previous Phase 3 baseline: 239 tests.
Phase 4 before final hardening: 330 tests.
Additional hardening tests: 12.
Final regression suite: 342 tests.

Targeted recovery tests: 36/36 passed.
Full regression tests: 342/342 passed.
Full regression execution time: 75.252 seconds.

Django system check: passed.
Migration consistency check: passed.
Git whitespace validation: passed.

## Production Safety Validation

The monitored production database records
remained unchanged during isolated testing.

Document ID 3:

- Status: DOWNLOADED
- Stored pages: 0
- Processing dispatches: 0

Total running production jobs: 0.

Production Redis and PostgreSQL remain operational.
Production Celery workers remain stopped.
Recovery Cron remains in dry-run mode.

Temporary crash test resources were removed.
Test evidence was backed up outside the repository.

## Known Limitations

- Heartbeat expiration does not prove worker death.
- Revoked workers may continue consuming resources.
- Exactly-once execution is not guaranteed.
- Conflicting active dispatches require investigation.
- Exhausted dispatches require operator intervention.
- Database lock and heartbeat timeout hardening
  may require additional work.
- Large scanned newspaper processing is unverified.
- Final hardened implementation has not repeated
  the isolated live crash test.
- Unattended production apply mode is unverified.
- WSL shutdown prevents local Cron execution.
- The fitz dependency emits a deprecation warning.

## Next Phase

Phase 5 - Concurrent Registration Reliability.

Focus on concurrent document registration,
SHA256 deduplication, database uniqueness,
filesystem consistency and safe dispatch creation.
