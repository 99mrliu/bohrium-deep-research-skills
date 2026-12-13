#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  echo "usage: $0 TEMP_RUN_ROOT" >&2
  exit 2
fi
EXAMPLE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_ROOT=$(CDPATH= cd -- "$EXAMPLE_DIR/../.." && pwd)
RUN_ROOT=$1
mkdir -p "$RUN_ROOT/work" "$RUN_ROOT/output"
cp "$EXAMPLE_DIR/input/curated.json" "$RUN_ROOT/work/curated.json"
PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL_ROOT/scripts/recovery_search_indexer.py" \
  --input "$EXAMPLE_DIR/input" --work "$RUN_ROOT/work" --output "$RUN_ROOT/output" \
  --curated "$RUN_ROOT/work/curated.json"
PYTHONDONTWRITEBYTECODE=1 python3 - "$RUN_ROOT/output" <<'PY'
import json
import pathlib
import sys
root = pathlib.Path(sys.argv[1])
result = json.loads((root / "result.json").read_text(encoding="utf-8"))
assert result["case_id"] == "synthetic-library-001"
assert result["status"] == "complete", result
assert result["verification"]["ok"]
assert len(result["documents"]) == 3
assert len(result["searches"]) == 2
assert all(item["answer"] for item in result["searches"])
assert (root / "index.html").is_file()
print("Synthetic example verified: 3 documents, 2 grounded answers, all artifact checks passed.")
PY
