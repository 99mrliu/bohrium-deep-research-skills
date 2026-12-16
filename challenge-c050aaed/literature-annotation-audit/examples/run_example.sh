#!/bin/sh
# Synthetic/non-official example. No absolute path or third-party dependency.
set -eu
EXAMPLE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)
OUT_DIR=${OUT_DIR:-"$EXAMPLE_DIR/out"}
WORK_DIR=${WORK_DIR:-"$EXAMPLE_DIR/work"}
INPUT_DIR=${INPUT_DIR:-"$EXAMPLE_DIR/input"}
TOOL="$SKILL_DIR/scripts/audit_library.py"
mkdir -p "$OUT_DIR" "$WORK_DIR"

python3 "$TOOL" inventory --input "$INPUT_DIR" --output "$OUT_DIR/inventory.json"
# Save an honest partial before attempting any mutation.
python3 "$TOOL" result --input "$INPUT_DIR" --inventory "$OUT_DIR/inventory.json" --output "$OUT_DIR/result.json"
python3 "$TOOL" plan --input "$INPUT_DIR" --inventory "$OUT_DIR/inventory.json" --plan "$EXAMPLE_DIR/plan.json" --output "$OUT_DIR/plan.validated.json"
python3 "$TOOL" apply --input "$INPUT_DIR" --work "$WORK_DIR" --plan "$OUT_DIR/plan.validated.json" --output-dir "$OUT_DIR"
python3 "$TOOL" verify --input "$INPUT_DIR" --work "$WORK_DIR" --inventory "$OUT_DIR/inventory.json" --apply-report "$OUT_DIR/apply_report.json" --output "$OUT_DIR/verification.json"
python3 "$TOOL" deliver --input "$INPUT_DIR" --work "$WORK_DIR" --apply-report "$OUT_DIR/apply_report.json" --verification "$OUT_DIR/verification.json" --output-dir "$OUT_DIR"
python3 "$TOOL" result --input "$INPUT_DIR" --inventory "$OUT_DIR/inventory.json" --plan "$OUT_DIR/plan.validated.json" --apply-report "$OUT_DIR/apply_report.json" --verification "$OUT_DIR/verification.json" --recovery "$OUT_DIR/recovery_manifest.json" --delivery "$OUT_DIR/delivery.json" --output "$OUT_DIR/result.json"
python3 "$TOOL" contract --input "$INPUT_DIR" --result "$OUT_DIR/result.json" --output "$OUT_DIR/contract_check.json"
python3 - "$OUT_DIR" <<'PY'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
for name in ("inventory.json", "plan.validated.json", "apply_report.json", "recovery_manifest.json", "verification.json", "delivery.json", "result.json", "contract_check.json"):
    with (root / name).open(encoding="utf-8") as handle:
        json.load(handle)
with (root / "change_records.jsonl").open(encoding="utf-8") as handle:
    for line in handle:
        if line.strip():
            json.loads(line)
print("Example JSON and JSONL parse checks passed.")
PY
