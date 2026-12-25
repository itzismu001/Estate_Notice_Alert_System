#!/usr/bin/env bash

set -euo pipefail

BACKUP_DIR="${1:?Provide backup directory}"

cd "$BACKUP_DIR"

for file in COMPLETED database.dump media.tar.gz SHA256SUMS; do
    [[ -s "$file" ]] || {
        echo "Missing or empty file: $file"
        exit 1
    }
done

sha256sum -c SHA256SUMS

pg_restore --list database.dump >/dev/null

tar -tzf media.tar.gz >/dev/null

echo "Backup integrity verification passed."
echo "A disposable database restore is still required."
