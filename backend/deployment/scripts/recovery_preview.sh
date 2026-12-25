#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "$0")/../.."

if [[ "${DJANGO_SETTINGS_MODULE:-}" != "config.settings_production" ]]; then
    echo "Approved deployment settings required."
    exit 1
fi

python manage.py shell <<'PY'
from django.conf import settings

assert not settings.WHATSAPP_DELIVERY_ENABLED
assert not settings.MONITORING_AUTOMATIC_RECOVERY_ENABLED
PY

python manage.py recover_collection_dispatches --dry-run
python manage.py recover_interrupted_dispatches --dry-run
python manage.py recover_dispatches --dry-run
python manage.py recover_submitted_dispatches --dry-run
python manage.py recover_abandoned_collections --dry-run
python manage.py recover_abandoned_jobs --dry-run
python manage.py recover_notification_deliveries --dry-run
python manage.py recover_company_deliveries
python manage.py recover_reevaluations

echo "Recovery preview completed."
