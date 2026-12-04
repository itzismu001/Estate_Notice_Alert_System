# Backend Deployment Guide

## Readiness status

This branch is not ready for production deployment until the deployment-specific settings, migrations, provider configuration, and complete post-change regression are reviewed in staging. The property identity review gate is implemented; real WhatsApp remains disabled by default and must only be enabled after staging approval.

## Runtime components

- Python with the versions pinned or constrained by `requirements.txt` (the validated environment used Django 6.1.3, Django REST Framework 3.18.1, Celery 5.7.0, psycopg 3.3.9, and Redis client 8.2.0).
- PostgreSQL for application and durable queue/dispatch state.
- Redis as the Celery broker and result backend.
- Celery workers for collection, document processing, and notification tasks; Celery Beat for the configured collection schedule.
- Tesseract OCR with English, Hindi, Kannada, and Gujarati language data for configured extraction paths, plus PyMuPDF, OpenCV, Pillow, and NumPy.
- Durable media storage for downloaded PDFs, page artifacts, and notice crops. All application instances and workers that process the same document need consistent access to that storage.
- An outbound network policy that permits approved newspaper/PDF sources and, only after approval, the configured WhatsApp provider.

## Configuration and security work required first

The code uses environment-based configuration and safe production defaults. Supply these values through a secret manager or deployment environment:

- `DJANGO_SECRET_KEY` and at least one `DJANGO_ALLOWED_HOSTS` entry are required when `DJANGO_DEBUG=false`; `DJANGO_DEBUG` defaults to false. Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` as comma-separated exact host/origin lists.
- `CORS_ALLOWED_ORIGINS` accepts comma-separated exact origins; wildcard origins are rejected. Credentialed CORS allows only the configured methods and headers.
- `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_SESSION_COOKIE_SECURE`, and `DJANGO_CSRF_COOKIE_SECURE` default to true with DEBUG off. Set `DJANGO_SESSION_COOKIE_SAMESITE` and `DJANGO_CSRF_COOKIE_SAMESITE` to match the portal deployment. Enable HSTS using `DJANGO_SECURE_HSTS_SECONDS` only after HTTPS is confirmed; subdomain/preload flags are explicit opt-ins.
- If TLS terminates at a trusted proxy, set `DJANGO_TRUST_X_FORWARDED_PROTO=true` only when the proxy strips untrusted forwarded headers and sets the trusted protocol header.
- Configure database credentials (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`) from a secret/configuration service. Do not commit `.env` or secrets.
- Configure both `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` for the production Redis/service; settings fail at startup if either is absent when DEBUG is false. Development defaults point to local Redis only. Use network ACLs, authentication/TLS as supported by the Redis deployment, and separate credentials from application secrets.
- Configure a production media root or object-storage adapter with private access, backups, capacity monitoring, and retention policy. Do not expose the media directory as a public static path.
- Review administrator account lifecycle, customer session lifetime, API throttling, request size limits, upload size limits, and database backup/restore procedures.

The WhatsApp provider variables are `WHATSAPP_DELIVERY_ENABLED`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_TEMPLATE_NAME`, `WHATSAPP_TEMPLATE_LANGUAGE`, `WHATSAPP_API_VERSION`, `WHATSAPP_APP_SECRET`, and `WHATSAPP_WEBHOOK_VERIFY_TOKEN`. Real delivery defaults off; `WHATSAPP_USE_MOCK_PROVIDER` is intended for isolated tests only. Do not enable real delivery until the canonical match, administrator verification, subscription consent/verification, approved template, and signed webhook have been exercised in staging. Redact provider errors, phone numbers, access tokens, webhook tokens/signatures, and request bodies from logs.

## Database migration sequence

The integrated branch adds no Ismail migration files. It preserves the existing migration history and adds the collection dispatch/recovery series (`collection.0003` through `collection.0009`), notification retry state (`notifications.0003`), saved-search matches (`searches.0002`), and property-match verification state/history (`searches.0003`). Documents and notices retain their existing migrations, including the nonempty SHA256 uniqueness constraint.

Before a production change window, operators should:

1. Restore a recent backup to a disposable PostgreSQL instance and run the complete migration graph there.
2. Check `python manage.py makemigrations --check --dry-run`, `python manage.py migrate --plan`, and the application’s Django system checks using the target release configuration.
3. Review generated SQL, lock duration, index/constraint behavior, disk capacity, backup status, and rollback strategy.
4. Run the full regression and representative API/worker smoke tests against staging.
5. Apply reviewed migrations through the approved production change process; this integration work did not apply any production migration.

The migration graph was applied successfully to a fresh temporary PostgreSQL database and upgraded successfully from a seeded common-ancestor state. Existing synthetic collection, document, notice/entity, and saved-search rows survived the upgrade. The nonempty-document-hash, active-collection-dispatch, and unique saved-search/notice constraints were present after upgrade.

## Worker and schedule operations

The configured Beat entry checks scheduled collection sources every minute; the schedule records determine whether a collection is due. Use one managed Beat instance per schedule database to avoid duplicate publishers. Run workers as supervised service processes with least-privilege database, Redis, file-storage, and outbound-network access. Keep worker queues and concurrency aligned with OCR memory/CPU needs.

Persistent collection dispatches and document processing dispatches support retry and recovery. The management commands below are dry-run unless `--apply` is given:

- `python manage.py recover_collection_dispatches --dry-run`
- `python manage.py recover_interrupted_dispatches --dry-run`
- `python manage.py recover_dispatches --dry-run`
- `python manage.py recover_submitted_dispatches --dry-run`
- `python manage.py recover_abandoned_collections --dry-run`
- `python manage.py recover_abandoned_jobs --dry-run`
- `python manage.py recover_notification_deliveries --dry-run`

Inspect each report before applying recovery. Keep abandoned execution recovery in dry-run until operators have staging evidence, alerting, ownership/heartbeat monitoring, and a documented incident procedure. Never add a crontab entry for recovery; use a reviewed scheduler/service if automation is later approved.

The isolated validation started only test-specific PostgreSQL/Redis services and a worker restricted to test queues. It did not start a production worker or change crontab.

## Release and rollback

- Build immutable application and worker artifacts from the integration commit after it is reviewed and pushed.
- Install the same backend dependency set on web, worker, and Beat hosts. Install matching Tesseract language data and native libraries.
- Deploy API and worker processes with shared PostgreSQL, Redis, and media configuration. Use TLS at the edge and secure session/CSRF cookies.
- Verify health checks, admin/customer authentication, scheduled source configuration, queue depth, worker heartbeats, media access, and provider callbacks in staging.
- Keep `WHATSAPP_DELIVERY_ENABLED=false` until the staging review and provider setup are approved. The code requires canonical exact identifier/location evidence, per-match verified identity, current approval, active saved search/customer, consent, verified subscription, and no opt-out before queueing and again immediately before provider submission.
- Roll back application code and worker images using the release process. Treat schema rollback separately; migration reversal must be reviewed against persisted dispatch and match data rather than assumed safe.

## Known deployment limits

- Only the current Indupaper/Hindustan Times Delhi collector is configured.
- Phone verification is administrator-managed; no OTP service exists.
- Property identity verification is internal notice-to-property identity review, not government certification of ownership, title, or absence of disputes.
- Production host/origin, HTTPS/HSTS, trusted proxy, Redis, media, and WhatsApp settings must be populated and validated for the actual environment. Defaults deliberately do not invent credentials or enable external services.
- The WhatsApp provider adapter, credentials, approved provider template, and production callback setup were not exercised; integration tests used a mock provider.
