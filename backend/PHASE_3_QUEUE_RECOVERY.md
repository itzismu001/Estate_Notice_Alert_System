# Phase 3 - Persistent Queue Failure Recovery

## Implemented Features

- Persistent ProcessingDispatch database model.
- Unique active dispatch per document.
- Persistent Celery task identity.
- Automatic submission retry with exponential backoff.
- Maximum five submission attempts.
- Recovery of interrupted submissions.
- Administrator-controlled stale submitted dispatch recovery.
- Transactional worker claim and dispatch consumption.
- Duplicate message protection.
- Concurrent dispatch and worker claim protection.
- Detailed publication and recovery reporting.
- Read-only dispatch monitoring through Django Admin.
- Recovery scheduler script with dry-run and apply modes.

## Verification Results

- Django automated tests: 239/239 passed.
- PostgreSQL concurrency tests: passed.
- Live Redis and Celery processing: passed.
- Live Redis failure and manual recovery: passed.
- Duplicate message database protection: passed.
- Django system checks: passed.
- Migration consistency: passed.
- Git diff validation: passed.

## Live Integration Results

- Completed documents: 2.
- Consumed dispatches: 2.
- Completed processing jobs: 2.
- Extracted notices: 4.
- Extraction evidence records: 4.
- Unfinished jobs: 0.
- Pending dispatches: 0.
- Original database remained unchanged.
- Temporary test environment removed.

## Recovery Commands

Dry-run:
python manage.py recover_dispatches --dry-run

Apply:
python manage.py recover_dispatches --apply

Interrupted submission recovery:
python manage.py recover_interrupted_dispatches --dry-run

Stale submitted dispatch inspection:
python manage.py recover_submitted_dispatches --dry-run

## Local Scheduler

- Recovery interval: every minute.
- Concurrent scheduler execution prevented using flock.
- Daily log rotation with seven retained archives.
- Recovery scheduler remains in dry-run mode.

## Known Limitations

- Automatic worker crash recovery is not implemented.
- Unattended recovery during a real Redis outage is not verified.
- Redis and worker restart were used during live recovery testing.
- Stale submitted dispatch age does not prove message loss.
- Large newspaper processing remains unverified.
- WSL must remain running for local Cron execution.
- Production scheduler deployment remains pending.

## Next Phase

Phase 4 - Worker Crash Protection and Interrupted Job Recovery.
