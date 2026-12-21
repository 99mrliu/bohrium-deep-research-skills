#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
  echo "Usage: bash examples/run_minimal.sh NEW_RUNTIME_DIRECTORY" >&2
  exit 2
fi
ROOT="$1"
if [[ -e "$ROOT" ]]; then
  echo "Refusing to overwrite existing path: $ROOT" >&2
  exit 2
fi
S="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
python3 "$S/scripts/make_synthetic.py" generate --root "$ROOT"
python3 "$S/scripts/claim_compiler.py" prepare --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output"
python3 "$S/scripts/make_synthetic.py" fill --root "$ROOT" --skill-root "$S"
python3 "$S/scripts/claim_compiler.py" finish --input "$ROOT/input" --work "$ROOT/work" --output "$ROOT/output"
echo "Synthetic example complete; inspect $ROOT/output and every rendered PNG."
