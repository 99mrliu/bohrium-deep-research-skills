#!/usr/bin/env bash
# Synthetic example only; does not access official cases or external services.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IN="$ROOT/examples/input"
OUT="$ROOT/examples/output"
mkdir -p "$OUT"

python3 "$ROOT/scripts/evidence_audit.py" init-result \
  --case "$IN/case.json" --out "$OUT/result_skeleton.tmp.json"
mv "$OUT/result_skeleton.tmp.json" "$OUT/result_skeleton.json"

python3 "$ROOT/scripts/case_inventory.py" \
  --input-dir "$IN/materials" --case "$IN/case.json" \
  --work-dir "$OUT/inventory_work" --out "$OUT/inventory" \
  > "$OUT/inventory_run.json"

python3 "$ROOT/scripts/evidence_audit.py" audit \
  --ledger "$IN/evidence.json" --material-root "$IN" --case "$IN/case.json" \
  --out "$OUT/good_audit" > "$OUT/good_run.json"

cp "$IN/result_draft.json" "$OUT/result.json"
python3 "$ROOT/scripts/evidence_audit.py" check-result \
  --case "$IN/case.json" --result "$OUT/result.json" \
  --out "$OUT/result_validation.json" > "$OUT/result_check_run.json"

if python3 "$ROOT/scripts/evidence_audit.py" audit \
  --ledger "$IN/evidence_bad.json" --material-root "$IN" --case "$IN/case.json" \
  --out "$OUT/bad_audit" > "$OUT/bad_run.json"; then
  echo "invalid fixture unexpectedly passed" >&2
  exit 1
else
  test "$?" -eq 1
fi

if python3 "$ROOT/scripts/evidence_audit.py" audit \
  --ledger "$IN/evidence_bad_protocol.json" --material-root "$IN" --case "$IN/case.json" \
  --out "$OUT/bad_protocol_audit" > "$OUT/bad_protocol_run.json"; then
  echo "invalid prospective protocol unexpectedly passed" >&2
  exit 1
else
  test "$?" -eq 1
fi

python3 - "$OUT" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
good = json.loads((out / "good_audit/audit.json").read_text())
bad = json.loads((out / "bad_audit/audit.json").read_text())
protocol_bad = json.loads((out / "bad_protocol_audit/audit.json").read_text())
inventory = json.loads((out / "inventory/inventory.json").read_text())
check = json.loads((out / "result_validation.json").read_text())
assert inventory["status"] == "success" and inventory["counts"]["ready"] == 2
assert good["status"] == "success" and good["counts"]["passages"] == 3
assert good["question_coverage"]["missing_fields"] == []
assert good["decision_coverage"]["missing_core_areas"] == []
novelty = next(row for row in good["claim_coverage"] if "novelty" in row["decision_area"])
assert novelty["nearest_work"]["source_id"] == "S-A"
assert novelty["nearest_work"]["status"] == "residual_difference_in_scope"
assert {row["artifact_sha256"] for row in inventory["records"]} == {row["text_sha256"] for row in good["source_ledger"]}
assert all(row["exact_quote_match"] for row in good["passage_checks"])
assert good["conflicts"] == [{"claim_id": "C1", "resolved": True}]
assert bad["status"] == "failed" and len(bad["errors"]) >= 2
assert protocol_bad["status"] == "failed"
assert any("planned query cannot report hits_observed" in error for error in protocol_bad["errors"])
assert any("planned query cannot report date_executed" in error for error in protocol_bad["errors"])
assert any("planned query cannot report results_summary" in error for error in protocol_bad["errors"])
assert any("prospective search cannot contain executed entries" in error for error in protocol_bad["errors"])
assert check["ok"] is True
PY

printf '%s\n' "Synthetic example completed: inventory passed, evidence/protocol audits passed, invalid quote and planned-hit pollution rejected, result contract passed."
