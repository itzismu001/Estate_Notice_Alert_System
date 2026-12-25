#!/usr/bin/env bash

set -euo pipefail
umask 077

: "${PGHOST:?Set PGHOST}"
: "${PGPORT:?Set PGPORT}"
: "${PGUSER:?Set PGUSER}"
: "${PGDATABASE:?Set PGDATABASE}"

if [[ "${1:-}" != "--maintenance-confirmed" ]]; then
    echo "Stop web, Beat and workers before backup."
    echo "Run with --maintenance-confirmed after verification."
    exit 1
fi

MEDIA_ROOT="${ESTATEGUARD_MEDIA_ROOT:-/var/lib/estateguard/media}"
BACKUP_ROOT="${ESTATEGUARD_BACKUP_ROOT:-/var/backups/estateguard}"

[[ -d "$MEDIA_ROOT" ]] || {
    echo "Media directory not found."
    exit 1
}

mkdir -p "$BACKUP_ROOT"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$BACKUP_ROOT/$STAMP"

mkdir -m 0700 "$DEST"

trap 'echo "Backup incomplete. Do not restore from $DEST"' ERR

pg_dump \
    --format=custom \
    --no-owner \
    --no-privileges \
    --no-password \
    --file="$DEST/database.dump"

tar -czf "$DEST/media.tar.gz" \
    -C "$MEDIA_ROOT" .

pg_restore --list "$DEST/database.dump" >/dev/null

tar -tzf "$DEST/media.tar.gz" >/dev/null

(
    cd "$DEST"
    sha256sum database.dump media.tar.gz > SHA256SUMS
    sha256sum -c SHA256SUMS
)

date -u > "$DEST/COMPLETED"

echo "Backup completed: $DEST"
