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
for script in 04_reconcile_crm 06_reconcile_products 10_reconcile_orders; do
    echo "Running $script"
    "$python_bin" "scripts/verification/$script.py"
done
for dataset in order_items payments; do
    "$python_bin" -m reconciliation.run_reconciliation --dataset "$dataset"
done
"$python_bin" -m validation.runner --dataset order_items
"$python_bin" -m validation.runner --dataset payments --source stored
docker compose -f compose.test.yaml up -d --wait
"$python_bin" -m pytest tests/ -q
"$python_bin" -m pytest integration_tests/ -q
git diff --check
git diff --cached --check
git status --short --untracked-files=all
echo "PASS | Source checks and regression suites completed."
