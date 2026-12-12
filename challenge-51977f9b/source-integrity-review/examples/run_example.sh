#!/usr/bin/env bash
set -euo pipefail
EXAMPLES="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT="$(CDPATH= cd -- "$EXAMPLES/.." && pwd)"
WORK="${1:-$EXAMPLES/run}"
mkdir -p "$WORK"
python3 "$ROOT/scripts/source_audit.py" scaffold --case "$EXAMPLES/input/case.json" --task "$EXAMPLES/input/task.md" --out "$WORK/scaffold.result.json"
python3 "$ROOT/scripts/source_audit.py" freeze --registry "$EXAMPLES/input/source_registry.input.json" --out "$WORK/source_registry.json"
python3 "$ROOT/scripts/source_audit.py" audit --registry "$WORK/source_registry.json" --evidence "$EXAMPLES/input/evidence.json" --claims "$EXAMPLES/input/claims.json" --out "$WORK/source_audit.json"
python3 "$ROOT/scripts/source_audit.py" export --registry "$WORK/source_registry.json" --evidence "$EXAMPLES/input/evidence.json" --claims "$EXAMPLES/input/claims.json" --out-dir "$WORK"
python3 "$ROOT/scripts/source_audit.py" check-result --case "$EXAMPLES/input/case.json" --audit "$WORK/source_audit.json" --result "$EXAMPLES/input/result.json"
if python3 "$ROOT/scripts/source_audit.py" audit --registry "$WORK/source_registry.json" --evidence "$EXAMPLES/input/evidence.invalid.json" --claims "$EXAMPLES/input/claims.json" --out "$WORK/invalid_audit.json" 2>"$WORK/invalid.stderr"; then
  echo "negative example unexpectedly passed" >&2
  exit 1
fi
printf 'synthetic example complete: %s\n' "$WORK"
printf 'negative example rejected as expected; see invalid.stderr\n'
