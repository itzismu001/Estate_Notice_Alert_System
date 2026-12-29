"""Local backup restoration validation only."""

import os
import re

from django.core.exceptions import ImproperlyConfigured

from .settings_phase1_secure import *


restore_name = os.environ.get(
    "ESTATE_RESTORE_DB", ""
)

if not re.fullmatch(
    r"estate_restore_\d{8}_\d{6}_\d{6}",
    restore_name,
):
    raise ImproperlyConfigured(
        "A valid isolated restoration database is required."
    )

DATABASES = {
    **DATABASES,
    "default": {
        **DATABASES["default"],
        "NAME": restore_name,
    },
}

if DATABASES["default"]["HOST"] != "127.0.0.1":
    raise ImproperlyConfigured(
        "Restoration requires local PostgreSQL."
    )

MEDIA_ROOT = os.environ["ESTATE_RESTORE_MEDIA"]

CELERY_BEAT_SCHEDULE = {}
CELERY_TASK_ALWAYS_EAGER = False

