#!/bin/sh
set -eu
SKILL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
ROOT=${1:-/tmp/c429b75d-deep-example}
mkdir -p "$ROOT/input" "$ROOT/work" "$ROOT/output"
python3 "$SKILL_DIR/examples/make_fixtures.py" --output "$ROOT/input" >/dev/null
for name in linear_lines log_lines normalized_lines negative_bars jpeg_lines nonuniform_log_ticks same_color_lines; do
  python3 "$SKILL_DIR/scripts/run_case.py" \
    --case "$ROOT/input/$name/case.json" --input-dir "$ROOT/input/$name" \
    --work "$ROOT/work/$name" --out "$ROOT/output/$name"
done
python3 "$SKILL_DIR/examples/verify_example.py" \
  --fixtures "$ROOT/input" --outputs "$ROOT/output" --report "$ROOT/verification.json"
