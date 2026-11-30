# Phase 5 - PDF Registration and Deduplication Reliability

## 1. Objective

Ensure reliable newspaper PDF registration under concurrent
requests, duplicate downloads, filesystem failures and
message broker outages.

## 2. Implemented Components

- Database-level SHA256 uniqueness for nonempty hashes.
- Shared PDF registration service.
- Concurrent local and remote PDF registration.
- Canonical PDF storage.
- Temporary file isolation.
- Atomic document registration and collection association.
- Persistent processing dispatch creation.
- Transaction-aware task publication.
- Redis failure recovery integration.
- Unique Indupaper download staging filenames.

## 3. Database Changes

Migration:
documents/0006_unique_nonempty_document_hash.py

The conditional unique constraint prevents multiple
SourceDocument records from storing the same nonempty
SHA256 hash.

Pending documents with empty hashes remain supported.

Deduplication is global across newspaper sources.
The first canonical document retains its metadata.

## 4. Registration Architecture

Local PDF or remote PDF download
    -> Temporary staging
    -> PDF validation
    -> SHA256 calculation
    -> Atomic database registration
    -> Canonical filesystem installation
    -> Collection run association
    -> Persistent processing dispatch
    -> Transaction commit
    -> Celery publication

Automatic dispatch is enabled for collection tasks.
Direct registration retains optional dispatch behavior.

## 5. Filesystem Protection

- Unique temporary staging files.
- Content-addressed permanent filenames.
- Non-overwriting filesystem installation.
- Existing canonical file hash verification.
- Missing canonical file restoration.
- Corrupted canonical files preserved for investigation.
- Temporary file cleanup.

A database rollback can leave an orphaned canonical PDF.
Subsequent registration can adopt the verified file.

Database and filesystem operations are not a single
distributed atomic transaction.

## 6. Automated Testing

Previous regression baseline: 342 tests.
Phase 5 regression result: 379 tests passed.
Additional tests: 37.
Execution time: 79.651 seconds.

Coverage includes:

- Conditional database uniqueness.
- Duplicate registration.
- Concurrent registration.
- Local and remote registration.
- Filesystem integrity.
- Transaction rollback.
- Persistent dispatch creation.
- Completed document duplicate protection.
- Broker publication failure.

## 7. Verified Isolated Live Testing

Database: estate_notice_phase5_test
Redis port: 6389
Queue: estate_notice_phase5_test

Initial processing results:

- Canonical documents: 1
- Collection associations: 4
- Persistent dispatches: 1
- Completed processing jobs: 1
- Completed pages: 1
- Extracted notices: 2
- Extraction evidence: 2

Real Redis outage results:

- New document ID: 5
- Persistent dispatch ID: 2
- Document status: DOWNLOADED
- Dispatch status: RETRY_WAIT
- Publication attempts: 1
- Permanent PDF preserved.
- Retry timestamp preserved.
- No premature processing job created.

Final recovery and cleanup results must be recorded
after reviewing the corresponding terminal evidence.

## 8. Production Safety

The isolated environment uses a separate database,
media directory, Redis instance and Celery queue.

The actual Redis instance uses port 6379.

Production migration 0006 requires separate approval
and deployment validation.

Recovery cron remains in dry-run mode.

## 9. Known Limitations

- Large scanned newspaper processing remains unverified.
- Live concurrent browser downloads remain unverified.
- Full structural PDF validation is not guaranteed.
- Input mutation during staging requires further review.
- Filesystem crash durability requires further review.
- Orphaned file reconciliation remains a future task.
- Global hash deduplication does not detect visually
  identical PDFs with different binary contents.
- Collection run crash recovery remains a future task.
- Exactly-once broker delivery is not guaranteed.
- Unattended production recovery remains unverified.
- The fitz deprecation warning requires coordination
  with the notice processing team.

## 10. Next Phase

Phase 6 - Automated Collection Scheduling and Reliability.

Planned work:

- Collection run lifecycle management.
- Scheduled newspaper collection.
- Duplicate schedule prevention.
- Collection task execution ownership.
- Interrupted collection recovery.
- Download retry management.
- Collection monitoring and operational reporting.
