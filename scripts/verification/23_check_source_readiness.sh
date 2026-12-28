#!/usr/bin/env bash
# Run from WSL. Only the isolated Compose test databases receive test fixtures.
set -euo pipefail
cd "$(dirname "$0")/../.."
python_bin=.venv/bin/python
export PYTHONPATH="$PWD/src"
unset PYTHONOPTIMIZE
docker compose config --quiet
docker compose -f compose.test.yaml config --quiet
"$python_bin" -m pip check
"$python_bin" scripts/verification/21_verify_source_schemas.py
"$python_bin" scripts/verification/22_verify_source_access.py
# Keep successful checks short. Show the failing command's complete diagnostics.
run_check() {
    local module="$1" dataset="$2" output code
    if output=$("$python_bin" -m "$module" --dataset "$dataset" 2>&1); then
        printf 'PASS | %s | %s\n' "$dataset" "$module"
        printf '%s\n' "$output" | sed -n '/^Report: /p; /^Data Docs: /p'
    else
        code=$?
        printf '%s\n' "$output" >&2
        return "$code"
    fi
}

for dataset in customers customer_addresses products orders order_items payments; do
    run_check reconciliation.run_reconciliation "$dataset"
    run_check validation.runner "$dataset"
done
docker compose -f compose.test.yaml up -d --wait
"$python_bin" -m pytest tests/ -q
"$python_bin" -m pytest integration_tests/ -q
git diff --check
git diff --cached --check
git status --short --untracked-files=all
echo "PASS | Source checks and regression suites completed."
