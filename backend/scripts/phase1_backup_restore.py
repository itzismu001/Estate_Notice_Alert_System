"""Local Phase 1 backup and isolated restoration validation."""

import hashlib
import json
import os
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import django

os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    "config.settings_phase1_monitoring",
)

django.setup()

from django.conf import settings
from django.db import connection

os.umask(0o077)

db = settings.DATABASES["default"]
source_db = str(db["NAME"])

if source_db != "estate_notice_phase1_monitoring":
    raise RuntimeError("Unexpected source database.")

if str(db["HOST"]) != "127.0.0.1":
    raise RuntimeError("Only local PostgreSQL is supported.")

if settings.CELERY_BEAT_SCHEDULE:
    raise RuntimeError("Beat configuration must be empty.")

stamp = datetime.now(timezone.utc).strftime(
    "%Y%m%d_%H%M%S_%f"
)

restore_db = f"estate_restore_{stamp}"

root = (
    Path.home()
    / ".local/share/estate-phase1-backups"
)

root.mkdir(mode=0o700, parents=True, exist_ok=True)
root.chmod(0o700)

backup = root / stamp
backup.mkdir(mode=0o700)

dump = backup / "database.dump"
media_archive = backup / "media.tar.gz"

media_root = Path(settings.MEDIA_ROOT).resolve()

if not media_root.is_dir():
    raise RuntimeError("Media directory does not exist.")

env = os.environ.copy()

env.update({
    "PGHOST": str(db["HOST"]),
    "PGPORT": str(db["PORT"] or 5432),
    "PGUSER": str(db["USER"]),
    "PGPASSWORD": str(db["PASSWORD"]),
    "PGCONNECT_TIMEOUT": "10",
})

def run(*args):
    subprocess.run(
        args,
        env=env,
        check=True,
    )

def query(database, sql):
    return subprocess.check_output(
        [
            "psql", "-X", "-w",
            "-v", "ON_ERROR_STOP=1",
            "-d", database,
            "-At", "-c", sql,
        ],
        env=env,
        text=True,
    ).strip()

def sha256(path):
    digest = hashlib.sha256()

    with path.open("rb") as stream:
        for block in iter(
            lambda: stream.read(1024 * 1024),
            b"",
        ):
            digest.update(block)

    return digest.hexdigest()

def database_counts(database):
    tables = query(
        database,
        """
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'public'
        ORDER BY tablename
        """,
    ).splitlines()

    counts = {}

    for table in tables:
        quoted = '"' + table.replace('"', '""') + '"'

        counts[table] = int(query(
            database,
            f"SELECT COUNT(*) FROM public.{quoted}",
        ))

    return counts

print("Source database:", source_db)

with connection.cursor() as cursor:
    cursor.execute("SELECT current_database()")
    assert cursor.fetchone()[0] == source_db

before = database_counts(source_db)

# Database backup.
run(
    "pg_dump",
    "-w",
    "--format=custom",
    "--no-owner",
    "--no-acl",
    "--file", str(dump),
    "--dbname", source_db,
)

print("Database backup completed.")

# Media backup.
media_manifest = {}

with tarfile.open(media_archive, "w:gz") as archive:
    for path in sorted(media_root.rglob("*")):
        if path.is_symlink():
            raise RuntimeError(
                "Unexpected media symbolic link."
            )

        if path.is_file():
            relative = str(path.relative_to(media_root))

            media_manifest[relative] = sha256(path)

            archive.add(
                path,
                arcname=relative,
                recursive=False,
            )

print("Media backup completed.")

checksums = {
    dump.name: sha256(dump),
    media_archive.name: sha256(media_archive),
}

(backup / "SHA256SUMS").write_text(
    "".join(
        f"{digest}  {name}\n"
        for name, digest in checksums.items()
    )
)

for name, digest in checksums.items():
    assert sha256(backup / name) == digest

print("Backup checksum verification passed.")

# Restore into a newly created database only.
assert restore_db != source_db

run("createdb", "-w", restore_db)

print("Restore database:", restore_db)

run(
    "pg_restore",
    "-w",
    "--exit-on-error",
    "--single-transaction",
    "--no-owner",
    "--no-acl",
    "--dbname", restore_db,
    str(dump),
)

restored = database_counts(restore_db)
after = database_counts(source_db)

assert before == after, "Source row counts changed."
assert before == restored, "Restored row counts differ."

print("Database table and row-count comparison passed.")

# Restore media into a separate protected directory.
restored_media = backup / "restored_media"
restored_media.mkdir(mode=0o700)

with tarfile.open(media_archive, "r:gz") as archive:
    archive.extractall(
        restored_media,
        filter="data",
    )

restored_manifest = {
    str(path.relative_to(restored_media)): sha256(path)
    for path in restored_media.rglob("*")
    if path.is_file()
}

assert media_manifest == restored_manifest

print("Media restoration checksum comparison passed.")

report = {
    "status": "PASSED",
    "source_database": source_db,
    "restore_database": restore_db,
    "tables_verified": len(before),
    "rows_verified": sum(before.values()),
    "media_files_verified": len(media_manifest),
    "database_backup_bytes": dump.stat().st_size,
    "media_backup_bytes": media_archive.stat().st_size,
    "checksums_verified": True,
    "backup_directory": str(backup),
    "encrypted": False,
    "external_delivery": False,
}

(backup / "validation.json").write_text(
    json.dumps(report, indent=2)
)

print(json.dumps(report, indent=2))
