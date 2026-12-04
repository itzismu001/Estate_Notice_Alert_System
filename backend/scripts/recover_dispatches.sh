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

FAILED=0

run_recovery() {
    local command="$1"

    echo "Running recovery stage: $command"

    if "$PYTHON" manage.py "$command" "$MODE"; then
        echo "Recovery stage completed: $command"
    else
        local status=$?
        echo "Recovery stage failed: $command (exit=$status)" >&2
        FAILED=1
    fi
}

run_recovery recover_abandoned_jobs
run_recovery recover_abandoned_collections
run_recovery recover_interrupted_dispatches
run_recovery recover_dispatches
run_recovery recover_collection_dispatches
run_recovery recover_notification_deliveries

echo "Recovery finished: $(date -Is) | exit=$FAILED"

exit "$FAILED"
