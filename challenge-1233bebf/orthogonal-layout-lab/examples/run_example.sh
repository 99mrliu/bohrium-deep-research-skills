#!/bin/sh
# Synthetic end-to-end example; run from this examples directory.
set -eu
WORK="${1:-example_run}"
PIXEL_FLAG="${2:-}"
if [ -n "$PIXEL_FLAG" ] && [ "$PIXEL_FLAG" != "--pixel-inspected" ]; then
  printf '%s\n' "usage: sh run_example.sh [work_dir] [--pixel-inspected]" >&2
  exit 2
fi
mkdir -p "$WORK"
python3 ../scripts/route_layout.py --spec synthetic_spec.json \
  --svg "$WORK/figure.svg" --report "$WORK/layout_report.json"
python3 ../scripts/render_preview.py --svg "$WORK/figure.svg" \
  --png "$WORK/corrected.png" --report "$WORK/render_report.json"
python3 ../scripts/write_result.py --case synthetic_case.json \
  --spec synthetic_spec.json --layout-report "$WORK/layout_report.json" \
  --render-report "$WORK/render_report.json" --image "$WORK/corrected.png" \
  --output-dir "$WORK" --allow-partial $PIXEL_FLAG
printf '%s\n' "Synthetic example generated in $WORK; inspect corrected.png before accepting it."
