#!/bin/sh
set -eu
EXAMPLE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)
OUT=${1:-"${TMPDIR:-/tmp}/asset-fidelity-ledger-example"}
if [ -e "$OUT" ]; then
  printf 'Refusing to overwrite existing example output: %s\n' "$OUT" >&2
  exit 2
fi
mkdir -p -- "$OUT"
python3 "$SKILL_DIR/scripts/series_guard.py" init \
  --case "$EXAMPLE_DIR/synthetic_case.json" --output-dir "$OUT"
python3 "$EXAMPLE_DIR/render_synthetic.py" --out "$OUT"
python3 "$SKILL_DIR/scripts/series_guard.py" audit \
  --case "$EXAMPLE_DIR/synthetic_case.json" \
  --ledger "$EXAMPLE_DIR/asset_ledger.json" \
  --input-root "$EXAMPLE_DIR" --output-dir "$OUT" \
  --report "$OUT/verification_report.json"
python3 "$SKILL_DIR/scripts/series_guard.py" finalize \
  --case "$EXAMPLE_DIR/synthetic_case.json" --output-dir "$OUT" \
  --fields "$EXAMPLE_DIR/result_fields.json" \
  --report "$OUT/verification_report.json" --status complete \
  --source "synthetic fixture only; no scientific evidence"
printf 'Synthetic example complete: %s\n' "$OUT"
