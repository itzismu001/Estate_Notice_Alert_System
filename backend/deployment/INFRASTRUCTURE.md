# EstateGuard Infrastructure Setup

These instructions are for an approved dedicated Linux
deployment server, not the current development machine.

## Required system packages

    sudo apt update
    sudo apt install postgresql postgresql-client redis-server \
        nginx tesseract-ocr tesseract-ocr-eng \
        tesseract-ocr-hin tesseract-ocr-kan \
        tesseract-ocr-guj python3-venv

Install the validated Python and Node.js versions separately
if the operating system packages differ.

## Application account and directories

    sudo useradd --system --user-group \
        --home-dir /var/lib/estateguard \
        --shell /usr/sbin/nologin estateguard

    sudo install -d -m 0750 -o estateguard -g estateguard \
        /var/lib/estateguard \
        /var/lib/estateguard/media \
        /var/lib/estateguard/celery

    sudo install -d -m 0755 /opt/estateguard
    sudo install -d -m 0755 /var/lib/estateguard/static
    sudo install -d -m 0700 /etc/estateguard
    sudo install -d -m 0700 /var/backups/estateguard

Application source and installed browser binaries must be
readable but not writable by runtime service accounts.

## PostgreSQL configuration

Open PostgreSQL administration:

    sudo -u postgres psql

Create a dedicated restricted application role:

    CREATE ROLE estateguard_app LOGIN
        NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;

Set its password interactively:

    \password estateguard_app

Create the database:

    CREATE DATABASE estateguard_production
        OWNER estateguard_app;

    \q

Restrict PostgreSQL to trusted local/private interfaces.
Use SCRAM-SHA-256 authentication.
Do not expose port 5432 publicly.

Verify connectivity interactively:

    psql -h 127.0.0.1 -U estateguard_app \
        -d estateguard_production -W

## Redis configuration

Use a dedicated Redis instance for EstateGuard.

Required configuration:

- Bind to loopback or an approved private interface.
- Enable protected mode.
- Configure strong authentication using Redis ACLs
  or an approved password configuration.
- Do not expose port 6379 publicly.
- Use noeviction for Celery broker reliability.
- Enable and monitor persistence according to the
  approved durability requirements.
- Configure memory limits based on staging measurements.

Use Redis database 0 for the Celery broker and
database 1 for the result backend.

Redis database numbers are not security boundaries.
Do not share this instance with unrelated applications.

Store authenticated Redis URLs in the protected
production environment file. URL-encode credentials.

Never commit Redis passwords or print them in logs.

## Backend dependencies

From the approved application release:

    cd /opt/estateguard/backend
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

Install the approved Gunicorn version before release.
Record the resolved dependency versions.

Install Playwright system dependencies and Chromium:

    sudo .venv/bin/python -m playwright install-deps chromium

    sudo env PLAYWRIGHT_BROWSERS_PATH=/opt/estateguard/browsers \
        .venv/bin/python -m playwright install chromium

Ensure browser binaries are readable and executable
by the application service account.

## Environment configuration

Copy the example template to:

    /etc/estateguard/production.env

Replace all placeholders with approved values.
Protect the file using root ownership and mode 0600.

Do not copy production credentials into the repository.

## Service activation

Only after deployment approval:

- Validate Nginx configuration.
- Validate systemd service files.
- Validate database and Redis connectivity.
- Validate Playwright and Tesseract execution.
- Apply reviewed migrations.
- Collect static files with suitable read permissions.
- Start the web and worker services.
- Start Beat only after scheduler approval.

Keep real notifications and automatic recovery disabled.
