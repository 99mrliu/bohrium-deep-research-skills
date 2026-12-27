#!/bin/sh
set -eu
SKILL=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
WORK=${1:?usage: run_stress_synthetic.sh WORK OUTPUT}
OUTPUT=${2:?usage: run_stress_synthetic.sh WORK OUTPUT}
CASE="$SKILL/examples/stress_case/input/case.json"
DRAFT="$SKILL/examples/stress_case/input/materials/discussion.md"
python3 "$SKILL/scripts/defense_diagnostics.py" scan --case "$CASE" --draft "$DRAFT" --out "$WORK/scan.json"
python3 "$SKILL/scripts/defense_diagnostics.py" finalize --case "$CASE" --draft "$DRAFT" --scan "$WORK/scan.json" --revision "$SKILL/examples/stress_case/revision.json" --output "$OUTPUT"
