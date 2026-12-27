#!/usr/bin/env bash
# Synthetic local example only; never reads official cases or uses a network.
set -euo pipefail
EXAMPLE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)"
PACKAGE_DIR="$(CDPATH= cd -- "$SKILL_DIR/.." && pwd)"
OUT_DIR="${OUT_DIR:-$PACKAGE_DIR/outputs/example-run}"
WORK_DIR="${WORK_DIR:-$PACKAGE_DIR/outputs/example-work}"
export PYTHONDONTWRITEBYTECODE=1
python3 "$SKILL_DIR/scripts/workbench.py" build \
  --input-dir "$EXAMPLE_DIR" \
  --materials-dir "$EXAMPLE_DIR/materials" \
  --case-file "$EXAMPLE_DIR/case.json" \
  --questions "$EXAMPLE_DIR/questions.json" \
  --synonyms "$EXAMPLE_DIR/synonyms.json" \
  --relations "$EXAMPLE_DIR/relations.json" \
  --output-dir "$OUT_DIR" \
  --work-dir "$WORK_DIR" \
  --pdf-mode skip
# These are Agent-written synthetic answers based on the actual returned snippets.
# finalize rejects any citation not present as a visible hit in search_report.json.
python3 "$SKILL_DIR/scripts/workbench.py" finalize \
  --case-file "$EXAMPLE_DIR/case.json" \
  --answers "$EXAMPLE_DIR/agent_answers.json" \
  --result-draft "$EXAMPLE_DIR/result_draft.json" \
  --output-dir "$OUT_DIR"
printf 'Synthetic workbench: %s\n' "$OUT_DIR/workbench.html"
printf 'Structured result: %s\n' "$OUT_DIR/result.json"
