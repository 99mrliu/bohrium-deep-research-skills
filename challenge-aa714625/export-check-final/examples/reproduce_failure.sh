#!/bin/sh
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(dirname "$HERE")
OUT=${OUT_DIR:-"$ROOT/../../outputs/failure-reproduction"}
rm -rf "$OUT"
mkdir -p "$OUT"
set +e
PYTHONDONTWRITEBYTECODE=1 python3 -X utf8 "$ROOT/export_artwork.py" "$HERE/requirements_B.json" "$HERE/fig_hazards.py" "$OUT" >"$OUT/stdout.log" 2>"$OUT/stderr.log"
STATUS=$?
set -e
if [ "${1:-}" = "--expect-fail" ]; then
  [ "$STATUS" -ne 0 ] || { echo "UNEXPECTED SUCCESS" >&2; exit 1; }
  echo "EXPECTED NONZERO: exporter absent or rejected input; see logs"
else
  [ "$STATUS" -eq 2 ] || { echo "Expected honest dpi rejection (exit 2), got $STATUS" >&2; exit 1; }
  echo "EXPECTED HONEST REJECTION: low-resolution bitmap fails dpi; see logs"
fi
