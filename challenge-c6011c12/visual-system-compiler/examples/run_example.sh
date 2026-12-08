#!/bin/sh
set -eu
EXAMPLE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)
OUT=${1:-"${TMPDIR:-/tmp}/visual-system-compiler-example"}
if [ -e "$OUT" ]; then
  printf 'Refusing to overwrite existing example output: %s\n' "$OUT" >&2
  exit 2
fi
mkdir -p -- "$OUT/figures"
python3 "$SKILL_DIR/scripts/result_contract.py" \
  --case "$EXAMPLE_DIR/synthetic_case.json" --output-dir "$OUT" \
  --status partial --note "synthetic intake scaffold"
python3 "$SKILL_DIR/scripts/visual_system.py" board \
  --spec "$EXAMPLE_DIR/visual_system.json" --asset-root "$EXAMPLE_DIR" --output-dir "$OUT"
python3 "$SKILL_DIR/scripts/visual_system.py" compile \
  --spec "$EXAMPLE_DIR/visual_system.json" --asset-root "$EXAMPLE_DIR" --output-dir "$OUT"
python3 "$SKILL_DIR/scripts/visual_system.py" verify \
  --spec "$EXAMPLE_DIR/visual_system.json" --case "$EXAMPLE_DIR/synthetic_case.json" \
  --output-dir "$OUT" --report "$OUT/style_verification.json"
python3 "$SKILL_DIR/scripts/export_png.py" \
  --input-dir "$OUT" --width 1600 --report "$OUT/export_report.json"
python3 "$SKILL_DIR/scripts/result_contract.py" \
  --case "$EXAMPLE_DIR/synthetic_case.json" --output-dir "$OUT" \
  --values "$EXAMPLE_DIR/result_values.json" \
  --verification "$OUT/style_verification.json" --verification "$OUT/export_report.json" \
  --status complete --note "synthetic example compiled, exported; inspect PNGs before use"
printf 'Synthetic example complete: %s\n' "$OUT"
