# Collection Automation Guide

## Supported collector

The implemented scheduled provider is Indupaper for the existing Hindustan Times Delhi source. The configuration model deliberately rejects other providers and newspaper sources until a collector exists for them. The existing Indupaper browser/download implementation is retained.

## Configure a schedule

Create or update an administrator-owned scheduled source through Django admin or `POST /api/v1/scheduled-collection-sources/`:

```json
{
  "source": 1,
  "provider": "INDUPAPER",
  "collection_time": "06:00:00",
  "timezone": "Asia/Kolkata",
  "is_enabled": true
}
```

The API accepts only `IsAdminUser`. Times use IANA timezone names. Invalid zones, inactive/non-newspaper sources, and unsupported source/provider combinations are rejected. Disabling a schedule prevents new requests; it does not cancel a collection already persisted.

Celery Beat checks enabled schedules once per minute and queues only sources whose local hour and minute match. A database row lock and the unique `(scheduled_source, scheduled_local_date)` constraint prevent concurrent scheduler duplicate requests. A due request stores its source/date payload before a dispatch is published.

## Manual collection

`POST /api/v1/collection-runs/` is administrator-only. It validates the request, stores the normalized PDF list, creates a durable dispatch, and submits using the stored UUID task id. The response includes publication state. A broker error leaves a persistent retry record; it does not overwrite execution status.

## Worker and recovery lifecycle

Workers claim only a pending run with the matching persisted task id. The claim, dispatch consumption, execution ownership token, and attempt row are committed together. Heartbeats update the run and attempt together. PDF registration uses a content hash and unique constraints, preserving existing documents across retry.

Execution retries: initial attempt plus at most three retries. Publication attempts: five, exponential backoff from 30 seconds to 900 seconds. Stale heartbeat recovery requires at least 300 seconds and does not claim that worker death is proven. Apply recovery revokes prior ownership before creating a replacement task identity.

Run commands default to previews:

```sh
python manage.py recover_abandoned_collections --dry-run
python manage.py recover_collection_dispatches --dry-run
scripts/recover_dispatches.sh --dry-run
```

`--apply` writes database state and can publish tasks. Use it only as an explicitly authorized operator action. No production cron configuration is changed by these commands.

## API surface

- `GET/POST /api/v1/collection-runs/` and `GET /api/v1/collection-runs/{id}/`: administrator collection history and validated manual request creation.
- `POST /api/v1/collection-runs/{id}/recover/`: administrator-authorized stale execution recovery; minimum threshold 300 seconds.
- `POST /api/v1/collection-runs/{id}/recover-dispatch/`: administrator-authorized interrupted dispatch recovery.
- `GET/POST/PUT/PATCH/DELETE /api/v1/scheduled-collection-sources/`: administrator scheduling configuration.

## Deployment

Deploy code and migrations in a maintenance window after a tested backup. Review the migration plan, apply migrations in the deployment environment, configure Redis/Celery and Beat, and verify manual submission and dry-run recovery before enabling the scheduler. Real production workers and unattended recovery must be started/configured by the deployment operator. Do not run production `migrate` or enable recovery as part of this repository task.
