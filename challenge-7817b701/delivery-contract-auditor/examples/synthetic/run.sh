#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
SCRIPTS="$ROOT/../../scripts"
execute_transaction() {
  local case_file="$1"
  local transaction_file="$2"
  local turn_name="$3"
  local work="$ROOT/generated/$turn_name/work"
  local output="$ROOT/generated/$turn_name/output"
  mkdir -p "$work" "$output"
  python3 "$SCRIPTS/freeze_inputs.py" --case "$ROOT/$case_file" --work "$work" --output "$output"
  python3 "$SCRIPTS/apply_guard.py" --register "$work/source-register.json" --transaction "$ROOT/$transaction_file" --output "$output"
}
execute_transaction edit-turn.json edit-transaction.json T01
execute_transaction version-turn.json version-transaction.json T02
printf 'Synthetic delivery transactions completed: %s\n' "$ROOT/generated"
