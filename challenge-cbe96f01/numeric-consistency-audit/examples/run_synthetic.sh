#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
WORKSPACE=$(CDPATH= cd -- "$SKILL_DIR/.." && pwd)
INPUT_DIR="$WORKSPACE/inputs"
OUTPUT_DIR=${1:-"$WORKSPACE/outputs/final/example_run"}

mkdir -p "$INPUT_DIR" "$OUTPUT_DIR"
cp "$SCRIPT_DIR/synthetic/manuscript.txt" "$INPUT_DIR/manuscript.txt"
cp "$SCRIPT_DIR/synthetic/case.json" "$INPUT_DIR/case.json"
cp "$SCRIPT_DIR/synthetic/task.md" "$INPUT_DIR/task.md"
cp "$SCRIPT_DIR/synthetic/ledger.json" "$INPUT_DIR/ledger.json"

export PYTHONDONTWRITEBYTECODE=1
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --input-dir "$INPUT_DIR" \
  --work-dir "$OUTPUT_DIR" \
  --output-dir "$OUTPUT_DIR" \
  --force

# This copy models the agent writing its full-text-derived ledger into /app/work.
cp "$INPUT_DIR/ledger.json" "$OUTPUT_DIR/ledger.json"
python3 "$SKILL_DIR/scripts/recompute_audit.py" \
  --input-dir "$INPUT_DIR" \
  --work-dir "$OUTPUT_DIR" \
  --output-dir "$OUTPUT_DIR" \
  --resume

python3 - "$OUTPUT_DIR" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
qc = json.loads((out / "qc.json").read_text(encoding="utf-8"))
checkpoint = json.loads((out / "checkpoint.json").read_text(encoding="utf-8"))
checks = result["numeric_recompute"]["checks"]

assert result["case_id"] == "challenge-cbe96f01-synthetic"
assert result["status"] == "complete", result["status"]
assert qc["overall_pass"] is True
assert set(result["output_contract"]) <= set(result)
assert result["reviewer_note"].startswith("SYNTHETIC:")
assert set(result["coverage"]) == {"fact_checking", "citation_support", "methods_design", "statistical_reporting", "argument_chain", "academic_integrity"}
assert all(entry["status"] in {"covered", "not_applicable"} for entry in result["coverage"].values())
assert all("issue_type" in finding and "suggestion" in finding for finding in result["findings"])
assert not qc["duplicate_findings"]
assert not qc["unverified_evidence"]

def check(check_id):
    return next(item for item in checks if item["check_id"] == check_id)

assert check("derive:response_table")["status"] == "fail"
assert check("derive:response_rounded")["status"] == "pass"
assert check("derive:response_proportion")["status"] == "pass"
assert check("significance:primary_significance")["status"] == "fail"
assert check("interval:response_ci")["status"] == "fail"
assert check("sum:adverse_event_sum")["status"] == "fail"
assert check("cross:sample_abstract:sample_results")["status"] == "fail"
assert all(all(key in item for key in ("formula", "inputs", "tolerance", "rounding")) for item in checks)
assert checkpoint["result_sha256"] == hashlib.sha256((out / "result.json").read_bytes()).hexdigest()
print(f"Verified synthetic outputs: {len(checks)} checks, {len(result['findings'])} findings, six facets, QC pass")
PY

printf '%s\n' "Synthetic audit outputs: $OUTPUT_DIR"
