#!/bin/sh
# Runs the explicitly labelled synthetic example; never writes into the bundle.
set -eu

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 WORK OUTPUT" >&2
    exit 64
fi

WORK=$1
OUTPUT=$2
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
CASE=$SCRIPT_DIR/synthetic_case.json
DRAFT=$SCRIPT_DIR/materials/discussion.md
REVISION=$SCRIPT_DIR/revision.json
SCRIPT=$SKILL_DIR/scripts/defense_diagnostics.py

mkdir -p "$WORK" "$OUTPUT"
python3 "$SCRIPT" scan --case "$CASE" --draft "$DRAFT" --out "$WORK/scan.json"
python3 "$SCRIPT" finalize --case "$CASE" --draft "$DRAFT" --scan "$WORK/scan.json" --revision "$REVISION" --output "$OUTPUT"
printf '%s\n' "Synthetic run complete. Scan: $WORK/scan.json; results: $OUTPUT"
