#!/usr/bin/env bash
set -eu
if [ "$#" -ne 1 ]; then
  echo "usage: run_example.sh TEMP_ROOT" >&2
  exit 2
fi
ROOT="$1"
SKILL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
TOOL="$SKILL_DIR/scripts/adjudicator.py"
python3 "$SKILL_DIR/examples/make_fixture.py" "$ROOT"
python3 "$TOOL" inspect --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output"
python3 "$TOOL" search --work "$ROOT/work" --query "10.5555" --limit 10
python3 "$TOOL" validate --input "$ROOT/input" --work "$ROOT/work" --decisions "$ROOT/decisions.json"
python3 "$TOOL" execute --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
python3 "$TOOL" verify --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
python3 "$TOOL" certify --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
python3 "$TOOL" finalize --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
if python3 "$TOOL" validate --input "$ROOT/input" --work "$ROOT/work" --decisions "$ROOT/bad_decisions.json" --report "$ROOT/work/bad_validation.json"; then
  echo "error: unsupported DOI was not rejected" >&2
  exit 1
fi
cp "$ROOT/output/result.json" "$ROOT/work/result.first.json"
python3 "$SKILL_DIR/examples/make_fixture.py" "$ROOT"
python3 "$TOOL" inspect --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output"
python3 "$TOOL" search --work "$ROOT/work" --query "10.5555" --limit 10
python3 "$TOOL" validate --input "$ROOT/input" --work "$ROOT/work" --decisions "$ROOT/decisions.json"
python3 "$TOOL" execute --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
python3 "$TOOL" verify --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
python3 "$TOOL" certify --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
python3 "$TOOL" finalize --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output" --decisions "$ROOT/decisions.json"
if ! cmp -s "$ROOT/work/result.first.json" "$ROOT/output/result.json"; then
  echo "error: full synthetic rerun changed result.json" >&2
  exit 1
fi
python3 - "$ROOT" "$SKILL_DIR" <<'PY'
import json
from pathlib import Path
import sys
root, skill = Path(sys.argv[1]), Path(sys.argv[2])
actual = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
expected = json.loads((skill / "examples/expected_result.synthetic.json").read_text(encoding="utf-8"))
if actual != expected:
    raise SystemExit("synthetic result differs from expected_result.synthetic.json")
bad = json.loads((root / "work/bad_validation.json").read_text(encoding="utf-8"))
if bad.get("valid") or not any("value is not present" in error for error in bad.get("errors", [])):
    raise SystemExit("meaningful unsupported-evidence rejection was not recorded")
for relative in ("recovered/published.txt", "organized/draft-copy.txt", "index.json"):
    if not (root / "output" / relative).is_file():
        raise SystemExit("missing requested output: " + relative)
print(json.dumps({"synthetic_example": "passed", "status": actual["adjudication"]["status"], "rejection_test": "passed", "deterministic_rerun": "byte_identical"}, ensure_ascii=False))
PY
