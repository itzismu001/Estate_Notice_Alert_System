#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "$0")/../.."

if [[ "${DJANGO_SETTINGS_MODULE:-}" != "config.settings_production" ]]; then
    echo "ERROR: Approved production settings are required."
    exit 1
fi

for cmd in python psql redis-cli tesseract; do
    command -v "$cmd" >/dev/null || {
        echo "Missing dependency: $cmd"
        exit 1
    }
done

python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan

python manage.py shell <<'PY'
from django.conf import settings
from django.db import connection
from redis import Redis

assert not settings.DEBUG
assert not settings.WHATSAPP_DELIVERY_ENABLED
assert not settings.WHATSAPP_USE_MOCK_PROVIDER
assert not settings.MONITORING_AUTOMATIC_RECOVERY_ENABLED

with connection.cursor() as cursor:
    cursor.execute("SELECT 1")
    assert cursor.fetchone()[0] == 1

print("PostgreSQL: OK")

for name in ("CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"):
    client = Redis.from_url(
        getattr(settings, name),
        socket_connect_timeout=5,
        socket_timeout=5,
    )
    assert client.ping()
    client.close()
    print(name, ": OK")

print("Production safety checks: OK")
PY

echo "Preflight checks completed."
