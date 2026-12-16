#!/usr/bin/env bash
# Run SYNTHETIC success/violation, missing-formula, and malformed-input branches.
set -euo pipefail

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
PYTHON=${PYTHON:-python3}
export PYTHONDONTWRITEBYTECODE=1
TMP_BASE=${TMPDIR:-/tmp}
TEST_DIR=$(mktemp -d "$TMP_BASE/derivation-recompute-lab.XXXXXX")
cleanup() {
  if [[ ${SYNTHETIC_KEEP:-0} != 1 ]]; then
    rm -rf -- "$TEST_DIR"
  else
    printf 'SYNTHETIC outputs retained at %s\n' "$TEST_DIR"
  fi
}
trap cleanup EXIT

CASE="$SCRIPT_DIR/fixture/input/case.json"
TASK="$SCRIPT_DIR/fixture/input/task.md"
DERIVATION="$SCRIPT_DIR/fixture/derivation.json"

"$PYTHON" "$SKILL_DIR/scripts/bootstrap.py" \
  --case "$CASE" --task "$TASK" \
  --work "$TEST_DIR/work" --output "$TEST_DIR/output"
"$PYTHON" "$SKILL_DIR/scripts/check_derivation.py" \
  --case "$CASE" --task "$TASK" --derivation "$DERIVATION" \
  --work "$TEST_DIR/work" --output "$TEST_DIR/output"

"$PYTHON" - "$CASE" "$TEST_DIR/output" <<'PY'
import json
import pathlib
import sys

case = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
out = pathlib.Path(sys.argv[2])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
check = json.loads((out / "derivation_check.json").read_text(encoding="utf-8"))
required = case["output_contract"]["required_fields"]
assert all(field in result for field in required), (required, result.keys())
assert result["case_id"] == case["case_id"]
assert result["status"] in case["output_contract"]["status_enum"]
assert result["status"] == "partial", result["status"]
assert check["verdict_counts"] == {
    "exact_verified": 4,
    "numeric_witness": 2,
    "blocked": 0,
    "violated": 1,
}, check["verdict_counts"]
by_id = {step["id"]: step for step in check["steps"]}
assert by_id["s3"]["verdict"] == "exact_verified"
assert by_id["s4"]["samples"][0]["value"] == "0"
assert by_id["bad_rewrite"]["verdict"] == "violated"
assert by_id["approx_high_S"]["verdict"] == "numeric_witness"
assert by_id["limit_S_0"]["verdict"] == "numeric_witness"
report = (out / "derivation_report.md").read_text(encoding="utf-8")
assert "SYNTHETIC" in report and "VIOLATED" in report
print("synthetic mixed branch: output_contract and all expected verdicts OK")
PY

# Fully exact branch: retain only the source, multiply, expand, and substitution steps.
"$PYTHON" - "$DERIVATION" "$TEST_DIR/exact.json" <<'PY'
import json
import pathlib
import sys

data = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
data["steps"] = data["steps"][:4]
data["assumptions"] = data["assumptions"][:1]
pathlib.Path(sys.argv[2]).write_text(json.dumps(data), encoding="utf-8")
PY
"$PYTHON" "$SKILL_DIR/scripts/check_derivation.py" \
  --case "$CASE" --task "$TASK" --derivation "$TEST_DIR/exact.json" \
  --work "$TEST_DIR/exact-work" --output "$TEST_DIR/exact-output"
"$PYTHON" - "$CASE" "$TEST_DIR/exact-output" <<'PY'
import json
import pathlib
import sys

case = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
out = pathlib.Path(sys.argv[2])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
check = json.loads((out / "derivation_check.json").read_text(encoding="utf-8"))
assert result["status"] == "complete" and check["overall_status"] == "complete"
assert check["verdict_counts"] == {
    "exact_verified": 4, "numeric_witness": 0, "blocked": 0, "violated": 0
}
assert all(field in result for field in case["output_contract"]["required_fields"])
assert result["outputs"]["derivation_report"] == "derivation_report.md"
print("fully exact branch: complete status and output paths OK")
PY

# Missing-formula branch: no derivation is supplied and no value is inferred.
mkdir -p "$TEST_DIR/missing-input"
"$PYTHON" - "$CASE" "$TASK" "$TEST_DIR/missing-input" <<'PY'
import json
import pathlib
import shutil
import sys

source = pathlib.Path(sys.argv[1])
target = pathlib.Path(sys.argv[3])
case = json.loads(source.read_text(encoding="utf-8"))
case["case_id"] = "SYNTHETIC-7c37626c-MISSING"
case["artifacts"] = []
(target / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
shutil.copyfile(sys.argv[2], target / "task.md")
PY
"$PYTHON" "$SKILL_DIR/scripts/bootstrap.py" \
  --case "$TEST_DIR/missing-input/case.json" --task "$TEST_DIR/missing-input/task.md" \
  --work "$TEST_DIR/missing-work" --output "$TEST_DIR/missing-output"
"$PYTHON" - "$TEST_DIR/missing-input/case.json" "$TEST_DIR/missing-output/result.json" <<'PY'
import json
import pathlib
import sys

case = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
result = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
assert result["status"] == "insufficient_evidence", result
assert result["sources"] == []
assert all(field in result for field in case["output_contract"]["required_fields"])
assert "never zero" in " ".join(result["uncertainty"])
print("missing-formula branch: insufficient_evidence, no backfill OK")
PY

# Malformed derivation is a tool/input failure and therefore must exit non-zero.
"$PYTHON" - "$DERIVATION" "$TEST_DIR/malformed.json" <<'PY'
import json
import pathlib
import sys

data = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
del data["case_id"]
pathlib.Path(sys.argv[2]).write_text(json.dumps(data), encoding="utf-8")
PY
if "$PYTHON" "$SKILL_DIR/scripts/check_derivation.py" \
  --case "$CASE" --task "$TASK" --derivation "$TEST_DIR/malformed.json" \
  --work "$TEST_DIR/error-work" --output "$TEST_DIR/error-output"; then
  echo "ERROR: malformed derivation unexpectedly exited zero" >&2
  exit 1
fi
"$PYTHON" - "$CASE" "$TEST_DIR/error-output/result.json" <<'PY'
import json
import pathlib
import sys

case = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
result = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
assert result["status"] == "failed", result
assert all(field in result for field in case["output_contract"]["required_fields"])
assert result["change_records"][-1]["error"]
print("malformed-input branch: non-zero exit and honest failed result OK")
PY

printf 'ALL SYNTHETIC TESTS PASSED\n'
