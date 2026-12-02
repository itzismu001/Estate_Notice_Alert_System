# Phase 6.3 - Persistent Collection Requests

## Objective

Persist manual and scheduled collection requests
before publishing Celery execution tasks.

## Implemented Features

- Persistent manual and scheduled collection payloads.
- Request schema versioning.
- Legacy request compatibility.
- Atomic collection run claiming.
- Duplicate execution protection for the same run.
- Persistent manual collection execution.
- Persistent scheduled collection execution.
- Celery Beat trigger integration.
- Publication after database transaction commit.
- Autocommit protection.
- Publication failure recovery state preservation.
- Late publication failure race protection.
- Safe publication error messages.
- Read-only collection administration.
- Scheduled PDF staging cleanup.
- Historical and future edition validation.

## Database Migration

collection/0003_persistent_collection_requests.py

Introduces persistent request metadata and
execution start tracking.

The actual database migration remains unapplied
pending integration approval.

## Verified Regression Results

Collection tests:
165 passed, 0 failed.
Duration: 22.689 seconds.

Full backend tests:
499 passed, 0 failed.
Duration: 57.808 seconds.

Django system checks: Passed.
Migration consistency checks: Passed.
Git whitespace checks: Passed.

## Publication Guarantees

Collection requests are persisted before publication.

Publication exceptions do not prove broker rejection.

Pending requests remain recoverable when publication
cannot be confirmed.

Late publication failures cannot overwrite running
or completed collection runs.

Successful publication return does not guarantee
worker receipt or execution.

## Known Limitations

- Automatic collection republication is not implemented.
- Collection execution ownership tokens are pending.
- Collection heartbeat monitoring is pending.
- Abandoned collection recovery is pending.
- Persistent collection retry limits are pending.
- Daily schedule deduplication is pending.
- Client request idempotency is pending.
- Historical newspaper collection is unsupported.
- Only the current supported Indupaper source is scheduled.
- Live scheduled collection testing is pending.
- Publication error protection does not cover all
  downstream collection and download exceptions.
- Legacy pending requests without payloads cannot
  be automatically reconstructed.
- The fitz deprecation warning remains.

## Next Phase

Phase 6.4 - Collection execution ownership
and heartbeat monitoring.
