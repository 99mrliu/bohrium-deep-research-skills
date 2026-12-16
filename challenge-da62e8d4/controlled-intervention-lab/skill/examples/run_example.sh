#!/usr/bin/env bash
set -euo pipefail
if [ "$#" -ne 2 ]; then
  printf 'usage: %s OUTPUT_DIR WORK_DIR\n' "$0" >&2
  exit 64
fi
EXAMPLE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$EXAMPLE_DIR/../scripts/intervention_lab.py" run \
  --plan "$EXAMPLE_DIR/experiment.json" \
  --output-dir "$1" \
  --work-dir "$2"
