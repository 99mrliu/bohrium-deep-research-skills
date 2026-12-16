#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "usage: bash run_example.sh NEW_DEMO_ROOT" >&2
  exit 2
fi
DEMO_ROOT="$1"
EXAMPLE_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILL_DIR="$(cd "$EXAMPLE_DIR/.." && pwd)"
EXECUTOR="$SKILL_DIR/scripts/repair_transaction.py"
ROOT_ARGS=(--source-root "$DEMO_ROOT/input" --work-root "$DEMO_ROOT/work" --target-root "$DEMO_ROOT/output")
PLAN="$DEMO_ROOT/work/plan.json"
JOURNAL="$DEMO_ROOT/output/transaction-journal.json"

python3 "$EXAMPLE_DIR/make_fixture.py" "$DEMO_ROOT"
python3 "$EXECUTOR" bootstrap --case "$DEMO_ROOT/input/case.json" --result "$DEMO_ROOT/output/result.json" --source-root "$DEMO_ROOT/input" --target-root "$DEMO_ROOT/output" > "$DEMO_ROOT/work/bootstrap.json"

INITIAL_TREE="$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")"
python3 "$EXECUTOR" preflight --plan "$PLAN" "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/preflight.json"
AFTER_PREFLIGHT="$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")"
[[ "$INITIAL_TREE" == "$AFTER_PREFLIGHT" ]]

python3 "$EXECUTOR" apply --plan "$PLAN" --journal "$JOURNAL" --backup-root "$DEMO_ROOT/output/backups" --confirm APPLY "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/apply.json"
python3 "$EXECUTOR" verify --plan "$PLAN" --journal "$JOURNAL" --update-journal "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/verify.json"
APPLIED_TREE="$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")"

python3 "$EXECUTOR" apply --plan "$PLAN" --journal "$JOURNAL" --backup-root "$DEMO_ROOT/output/backups" --confirm APPLY "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/reapply.json"
python3 "$EXAMPLE_DIR/check_example.py" assert-reapply "$DEMO_ROOT" "$DEMO_ROOT/work/reapply.json"
[[ "$APPLIED_TREE" == "$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")" ]]

python3 "$EXECUTOR" rollback --plan "$PLAN" --journal "$JOURNAL" --confirm ROLLBACK "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/rollback.json"
python3 "$EXAMPLE_DIR/check_example.py" assert-rollback "$DEMO_ROOT" "$DEMO_ROOT/work/rollback.json"
[[ "$INITIAL_TREE" == "$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")" ]]

python3 "$EXECUTOR" apply --plan "$PLAN" --journal "$JOURNAL" --backup-root "$DEMO_ROOT/output/backups" --confirm APPLY "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/final-apply.json"
python3 "$EXECUTOR" verify --plan "$PLAN" --journal "$JOURNAL" --update-journal "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/final-verify.json"
[[ "$APPLIED_TREE" == "$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")" ]]
python3 "$EXECUTOR" finalize --case "$DEMO_ROOT/input/case.json" --draft "$DEMO_ROOT/work/draft.json" --journal "$JOURNAL" --result "$DEMO_ROOT/output/result.json" "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/finalize.json"
python3 "$EXAMPLE_DIR/check_example.py" assert-final "$DEMO_ROOT"

MISMATCH_PLAN="$DEMO_ROOT/work/mismatch_plan.json"
MISMATCH_JOURNAL="$DEMO_ROOT/output/mismatch-journal.json"
set +e
python3 "$EXECUTOR" preflight --plan "$MISMATCH_PLAN" "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/mismatch-preflight.json"
PREFLIGHT_CODE=$?
python3 "$EXECUTOR" apply --plan "$MISMATCH_PLAN" --journal "$MISMATCH_JOURNAL" --backup-root "$DEMO_ROOT/output/mismatch-backups" --confirm APPLY "${ROOT_ARGS[@]}" > "$DEMO_ROOT/work/mismatch-apply.json"
APPLY_CODE=$?
set -e
[[ $PREFLIGHT_CODE -eq 3 && $APPLY_CODE -eq 3 ]]
python3 "$EXAMPLE_DIR/check_example.py" assert-mismatch "$DEMO_ROOT" "$DEMO_ROOT/work/mismatch-apply.json"
[[ "$APPLIED_TREE" == "$(python3 "$EXAMPLE_DIR/check_example.py" tree-hash "$DEMO_ROOT")" ]]

printf 'PASS complete lifecycle; synthetic artifacts: %s\n' "$DEMO_ROOT"
