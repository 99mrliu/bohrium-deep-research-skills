#!/usr/bin/env bash
set -euo pipefail
EXAMPLES="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT="$(CDPATH= cd -- "$EXAMPLES/.." && pwd)"
WORK="${1:-$EXAMPLES/run}"
mkdir -p "$WORK"
python3 "$ROOT/scripts/screening_audit.py" scaffold --case "$EXAMPLES/input/case.json" --task "$EXAMPLES/input/task.md" --out "$WORK/scaffold.result.json"
python3 "$ROOT/scripts/screening_audit.py" lock --protocol "$EXAMPLES/input/protocol.json" --out "$WORK/protocol_lock.json"
python3 "$ROOT/scripts/screening_audit.py" audit --protocol "$EXAMPLES/input/protocol.json" --lock "$WORK/protocol_lock.json" --decisions "$EXAMPLES/input/decisions.jsonl" --adjudications "$EXAMPLES/input/adjudications.jsonl" --appraisals "$EXAMPLES/input/quality_appraisals.json" --out-dir "$WORK/screening-audit"
python3 "$ROOT/scripts/screening_audit.py" change-audit --changes "$EXAMPLES/input/changes.json" --decisions "$EXAMPLES/input/decisions_with_change.jsonl" --out "$WORK/change_audit.json"
python3 "$ROOT/scripts/screening_audit.py" check-result --case "$EXAMPLES/input/case.json" --result "$EXAMPLES/input/result.json" --audit "$WORK/screening-audit/screening_audit.json"
if python3 "$ROOT/scripts/screening_audit.py" audit --protocol "$EXAMPLES/invalid/protocol_changed.json" --lock "$WORK/protocol_lock.json" --decisions "$EXAMPLES/input/decisions.jsonl" --adjudications "$EXAMPLES/input/adjudications.jsonl" --appraisals "$EXAMPLES/input/quality_appraisals.json" --out-dir "$WORK/invalid-audit" 2>"$WORK/invalid.stderr"; then
  echo "changed protocol unexpectedly passed the old lock" >&2
  exit 1
fi
printf 'synthetic example complete: %s\n' "$WORK"
printf 'changed protocol rejected as expected; see invalid.stderr\n'
