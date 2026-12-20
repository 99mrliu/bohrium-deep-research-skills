#!/usr/bin/env bash
# Synthetic example only; does not access official cases or external services.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
IN="examples/input"
OUT="examples/output"
mkdir -p "$OUT"

python3 "$ROOT/scripts/evidence_audit.py" init-result \
  --case "$IN/case.json" --out "$OUT/result_skeleton.tmp.json"
mv "$OUT/result_skeleton.tmp.json" "$OUT/result_skeleton.json"

python3 "$ROOT/scripts/evidence_audit.py" audit \
  --ledger "$IN/evidence.json" --material-root "$IN" --case "$IN/case.json" \
  --out "$OUT/good_audit" > "$OUT/good_run.json"

cp "$IN/result_draft.json" "$OUT/result.json"
python3 "$ROOT/scripts/evidence_audit.py" check-result \
  --case "$IN/case.json" --result "$OUT/result.json" \
  --audit "$OUT/good_audit/audit.json" --ledger "$IN/evidence.json" \
  --out "$OUT/result_validation.json" > "$OUT/result_check_run.json"

if python3 "$ROOT/scripts/evidence_audit.py" audit \
  --ledger "$IN/evidence_bad.json" --material-root "$IN" --case "$IN/case.json" \
  --out "$OUT/bad_audit" > "$OUT/bad_run.json"; then
  echo "invalid fixture unexpectedly passed" >&2
  exit 1
else
  test "$?" -eq 1
fi

python3 "$ROOT/examples/regression_tests.py" > "$OUT/regression_run.txt"

python3 - "$OUT" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
good = json.loads((out / "good_audit/audit.json").read_text())
bad = json.loads((out / "bad_audit/audit.json").read_text())
check = json.loads((out / "result_validation.json").read_text())
regression = json.loads((out / "regression/summary.json").read_text())
assert good["status"] == "success" and good["counts"]["passages"] == 3
assert good["counts"]["claims"] == 4 and good["counts"]["comparisons"] == 1
assert good["ledger_sha256"] == "22acd77e5ef27a6c5618b5156e928644f414f311a4960151550698d73bae4eac"
assert {"prior_work", "novelty", "feasibility", "research_gap"} <= set(good["decision_coverage"])
assert all(row["exact_quote_match"] for row in good["passage_checks"])
assert good["conflicts"] == [{"claim_id": "C1", "resolved": True}]
assert bad["status"] == "failed" and len(bad["errors"]) >= 2
assert check["ok"] is True and check["audit_cross_check"] is True
assert check["ledger_cross_check"] is True
assert regression["ok"] is True and regression["checks"] == 53
PY

printf '%s\n' "Synthetic example completed: graph audit, 53 regressions, ledger-bound result validation, and deterministic reruns passed."
