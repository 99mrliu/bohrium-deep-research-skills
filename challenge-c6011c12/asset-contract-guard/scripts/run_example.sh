#!/usr/bin/env bash
# SYNTHETIC model-free verification fixture; this script makes no model call.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_ROOT="$(dirname -- "$SCRIPT_DIR")"
PROJECT_ROOT="$(dirname -- "$(dirname -- "$SKILL_ROOT")")"
INPUT_DIR="$SKILL_ROOT/examples/input"
OUTPUT_DIR="${1:-$PROJECT_ROOT/outputs/final}"
python3 "$SCRIPT_DIR/freeze.py" --case "$INPUT_DIR/case.json" --task "$INPUT_DIR/task.md" --annotations "$INPUT_DIR/agent_annotations.json" --output "$OUTPUT_DIR/frozen_contract.json"
python3 "$SCRIPT_DIR/packets.py" --contract "$OUTPUT_DIR/frozen_contract.json" --output-dir "$OUTPUT_DIR/instruction_packets"
python3 "$SCRIPT_DIR/demo.py" --contract "$OUTPUT_DIR/frozen_contract.json" --output-dir "$OUTPUT_DIR"
# Pending visual inspection is a partial result, not a claim of visual correctness.
python3 "$SCRIPT_DIR/audit.py" --contract "$OUTPUT_DIR/frozen_contract.json" --ledger "$OUTPUT_DIR/placement_ledger.json" --result "$OUTPUT_DIR/result.json" --output-dir "$OUTPUT_DIR" --report "$OUTPUT_DIR/audit_report.json" --allow-visual-pending
printf '%s\n' "Synthetic outputs: $OUTPUT_DIR" "Next: inspect both PNGs, supply visual_review.json, set result status, and rerun audit without --allow-visual-pending."
