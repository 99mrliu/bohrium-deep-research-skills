#!/usr/bin/env bash
# SYNTHETIC / 合成端到端示例；可从任意 cwd 运行，不访问网络或其他案例。
set -u -o pipefail
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
SYN="$SKILL_DIR/examples/synthetic"
GEN="$SYN/generated"
ENGINE="$SKILL_DIR/scripts/release_engine.py"
PYTHON="${PYTHON:-python3}"

# Only remove this example's own generated directory.
if [ -d "$GEN" ]; then
  "$PYTHON" -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$GEN"
fi
mkdir -p "$GEN/good/work" "$GEN/good/output" "$GEN/bad/work" "$GEN/bad/output"

set -e
"$PYTHON" "$ENGINE" init --input-dir "$SYN/input" --work-dir "$GEN/good/work" --output-dir "$GEN/good/output"
cp "$SYN/agent/base_graph.json" "$SYN/agent/incoming.json" "$SYN/agent/decisions.json" "$SYN/agent/queries.json" "$GEN/good/work/"
"$PYTHON" "$ENGINE" release --work-dir "$GEN/good/work" --output-dir "$GEN/good/output"

"$PYTHON" "$ENGINE" init --input-dir "$SYN/input" --work-dir "$GEN/bad/work" --output-dir "$GEN/bad/output"
cp "$SYN/agent/base_graph.json" "$SYN/agent/incoming.json" "$SYN/agent/queries.json" "$GEN/bad/work/"
cp "$SYN/bad_decisions.json" "$GEN/bad/work/decisions.json"
set +e
"$PYTHON" "$ENGINE" release --work-dir "$GEN/bad/work" --output-dir "$GEN/bad/output"
BAD_CODE=$?
set -e
if [ "$BAD_CODE" -eq 0 ]; then
  printf '%s\n' 'ERROR: deliberately bad merge unexpectedly passed its release gate.' >&2
  exit 1
fi
"$PYTHON" - "$GEN" "$BAD_CODE" <<'PY'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
bad_code = int(sys.argv[2])
good = json.loads((root / "good/output/result.json").read_text(encoding="utf-8"))
bad = json.loads((root / "bad/output/result.json").read_text(encoding="utf-8"))
gates = json.loads((root / "good/output/quality_gates.json").read_text(encoding="utf-8"))
assert good["status"] == "complete" and gates["all_passed"] is True
assert bad["status"] == "partial" and bad_code != 0
assert len(good["release_graph"]["conflicts"]) >= 1
assert len(good["query_results"]) >= 3
print(json.dumps({
    "notice": "SYNTHETIC / 合成示例，非正式答案",
    "good_release_exit": 0,
    "bad_release_exit": bad_code,
    "good_status": good["status"],
    "bad_status": bad["status"],
    "good_queries": len(good["query_results"]),
    "good_conflicts": len(good["release_graph"]["conflicts"]),
    "generated": str(root)
}, ensure_ascii=False, indent=2))
PY
