#!/usr/bin/env bash
# Entirely synthetic local example; no official input or network is used.
set -euo pipefail
BASE="$(cd "$(dirname "$0")/.." && pwd)"
INPUT="$BASE/examples/input"
OUTPUT="$BASE/examples/output"
mkdir -p "$OUTPUT"

python3 "$BASE/scripts/decision_gate.py" assess \
  --model "$INPUT/decision.json" --out "$OUTPUT/conditional" \
  > "$OUTPUT/conditional_run.json"
python3 "$BASE/scripts/decision_gate.py" assess \
  --model "$INPUT/decision_no_go.json" --out "$OUTPUT/no_go" \
  > "$OUTPUT/no_go_run.json"

if python3 "$BASE/scripts/decision_gate.py" assess \
  --model "$INPUT/decision_bad.json" --out "$OUTPUT/invalid" \
  > "$OUTPUT/invalid_run.json"; then
  echo "invalid relation unexpectedly passed" >&2
  exit 1
else
  test "$?" -eq 1
fi

python3 - "$OUTPUT" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
normal = json.loads((out / "conditional/assessment.json").read_text())
blocked = json.loads((out / "no_go/assessment.json").read_text())
invalid = json.loads((out / "invalid/assessment.json").read_text())
assert normal["decision_gate"] == "conditional_go"
assert normal["novelty_assessments"][0]["nearest_work_comparisons"][0]["pairwise_judgment"] == "context_transfer_not_method"
assert normal["novelty_assessments"][1]["overall_judgment"] == "residual_difference_in_scope"
assert blocked["decision_gate"] == "no_go_as_designed"
assert blocked["status"] == "success"
assert invalid["status"] == "failed"
PY

cp "$INPUT/result_draft.json" "$OUTPUT/result.json"
python3 "$BASE/scripts/decision_gate.py" verify-result \
  --case "$INPUT/case.json" --result "$OUTPUT/result.json" \
  --report "$OUTPUT/result_check.json" > "$OUTPUT/verify_run.json"

printf '%s\n' "Synthetic example completed: context-transfer correction, conditional/no-go gates, invalid relation rejection, and result verification."
