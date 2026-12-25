# EstateGuard Deployment Templates

Status: preparation only; not approved for production.

## Proposed installation paths

Application: /opt/estateguard
Backend: /opt/estateguard/backend
Virtual environment: /opt/estateguard/backend/.venv
Frontend build: /opt/estateguard/frontend/dist
Environment: /etc/estateguard/production.env
Private media: /var/lib/estateguard/media
Static files: /var/lib/estateguard/static
Scheduler state: /var/lib/estateguard/celery
Backups: /var/backups/estateguard

## Service requirements

- Dedicated non-root estateguard service account.
- Approved Gunicorn installation.
- PostgreSQL and authenticated Redis.
- Required Tesseract OCR language packages.
- Persistent writable media and scheduler directories.
- Read-only application source for service processes.
- Environment file protected with mode 0600.
- Frontend build and Django static files readable by Nginx.
- Private media must not be publicly accessible.

## Reverse proxy requirements

Replace the example domain and certificate paths.

After confirming Nginx overwrites forwarded protocol headers
and Gunicorn is accessible only through loopback, configure:

DJANGO_TRUST_X_FORWARDED_PROTO=true

Enable HSTS only after HTTPS validation.

## Automation safety

Do not enable Beat until staging acceptance is completed.
Use exactly one Beat instance per deployment.

Real WhatsApp and email delivery remain disabled.
Production mock delivery remains disabled.
Automatic recovery remains disabled.

## Resource configuration

Initial proposed configuration:

- Gunicorn: 2 workers, 2 threads.
- Celery: 2 worker processes.
- Celery queue: estateguard.
- Worker graceful shutdown allowance: 30 minutes.
- Nginx request body limit: 100 MB.

Review resource limits and application upload restrictions
against the actual hosting environment.

## Release blockers

- Reconcile missing combined-branch authorization safeguards.
- Restore populated end-to-end regression coverage.
- Complete integrated staging acceptance.
- Validate all service templates on the target Linux server.
- Validate database and media backup restoration.
- Obtain joint release approval.

Do not install or activate these templates before approval.
