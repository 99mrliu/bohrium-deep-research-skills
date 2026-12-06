#!/bin/sh
# Run the explicitly SYNTHETIC example from any current working directory.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
WORKSPACE_ROOT=$(CDPATH= cd -- "$SKILL_ROOT/.." && pwd)
INPUT_DIR="$SCRIPT_DIR/synthetic"
OUTPUT_DIR=${1:-"$WORKSPACE_ROOT/outputs/final/example_run"}
WORK_DIR=${2:-"$WORKSPACE_ROOT/_inbox/cbe96f01-citation-evidence-graph/example_run/work"}
PYTHON_BIN=${PYTHON_BIN:-python3}

mkdir -p "$OUTPUT_DIR" "$WORK_DIR"
"$PYTHON_BIN" -B "$SKILL_ROOT/scripts/prepare_case.py" \
  --input "$INPUT_DIR" --work "$WORK_DIR" --output "$OUTPUT_DIR"

# This file represents the semantic review an agent writes after reading the
# manuscript and full sources. The Python scripts do not generate it.
cp "$INPUT_DIR/graph.json" "$WORK_DIR/graph.json"

"$PYTHON_BIN" -B "$SKILL_ROOT/scripts/validate_graph.py" \
  --input "$INPUT_DIR" --work "$WORK_DIR" --output "$OUTPUT_DIR" \
  --result-overrides "$INPUT_DIR/result_overrides.json"

printf 'SYNTHETIC example completed. Final artifacts: %s\n' "$OUTPUT_DIR"
