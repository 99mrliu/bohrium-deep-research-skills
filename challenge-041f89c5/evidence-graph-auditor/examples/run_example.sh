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

python3 - "$OUT" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
good = json.loads((out / "good_audit/audit.json").read_text())
bad = json.loads((out / "bad_audit/audit.json").read_text())
check = json.loads((out / "result_validation.json").read_text())
assert good["status"] == "success" and good["counts"]["passages"] == 3
assert all(row["exact_quote_match"] for row in good["passage_checks"])
assert good["conflicts"] == [{"claim_id": "C1", "resolved": True}]
assert bad["status"] == "failed" and len(bad["errors"]) >= 2
assert check["ok"] is True
PY

printf '%s\n' "Synthetic example completed: good audit passed, invalid quote rejected, result contract passed."
