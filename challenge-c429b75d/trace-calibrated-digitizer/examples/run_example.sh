#!/bin/sh
set -eu
SKILL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DEST=${1:-"$SKILL_DIR/../outputs/final/synthetic-example"}
mkdir -p "$DEST/input" "$DEST/work" "$DEST/output"
cp "$SKILL_DIR/examples/input/case.json" "$DEST/input/case.json"
cp "$SKILL_DIR/examples/input/meta.json" "$DEST/input/meta.json"
python3 "$SKILL_DIR/examples/generate_synthetic.py" --image "$DEST/input/chart.png" --truth "$DEST/truth.csv"
set +e
python3 "$SKILL_DIR/scripts/run_case.py" --case "$DEST/input/case.json" --input-dir "$DEST/input" --work "$DEST/work" --out "$DEST/output"
CODE=$?
set -e
if [ "$CODE" -ne 0 ]; then
  echo "Synthetic digitization returned $CODE; inspect result.json and recovery_qc.json" >&2
  exit "$CODE"
fi
python3 "$SKILL_DIR/examples/verify_example.py" --truth "$DEST/truth.csv" --output "$DEST/output"
