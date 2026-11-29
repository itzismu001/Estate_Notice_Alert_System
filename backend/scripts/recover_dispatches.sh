#!/usr/bin/env bash

set -euo pipefail

BACKEND="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON_BIN:-$BACKEND/.venv/bin/python}"

cd "$BACKEND"

MODE="${1:---dry-run}"

case "$MODE" in
    --dry-run|--apply) ;;
    *)
        echo "Invalid recovery mode"
        exit 1
        ;;
esac

echo "Recovery started: $(date -Is)"

"$PYTHON" manage.py recover_interrupted_dispatches "$MODE"
"$PYTHON" manage.py recover_dispatches "$MODE"

echo "Recovery finished: $(date -Is)"
