#!/bin/sh
# SYNTHETIC example runner; no network or third-party packages.
set -eu
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
EXAMPLE="$SKILL_DIR/examples/synthetic"
INPUT="$EXAMPLE/input"
GENERATED="$EXAMPLE/generated"
SCRIPT="$SCRIPT_DIR/evidence_graph.py"
MODE="${1:-all}"

prepare_case() {
  work="$1"
  output="$2"
  mkdir -p "$work" "$output"
  python3 "$SCRIPT" prepare --input-dir "$INPUT" --work-dir "$work" --output-dir "$output"
}

run_success() {
  work="$GENERATED/work"
  output="$GENERATED/output"
  prepare_case "$work" "$output"
  cp "$EXAMPLE/agent_graph.json" "$work/graph.json"
  cp "$EXAMPLE/agent_queries.json" "$work/queries.json"
  python3 "$SCRIPT" finalize --input-dir "$INPUT" --work-dir "$work" --output-dir "$output"
  printf '%s\n' "SYNTHETIC success outputs: $output"
}

run_bad_quote() {
  work="$GENERATED/bad_quote_work"
  output="$GENERATED/bad_quote_output"
  prepare_case "$work" "$output"
  cp "$EXAMPLE/agent_queries.json" "$work/queries.json"
  GRAPH="$EXAMPLE/agent_graph.json" BAD_GRAPH="$work/graph.json" python3 - <<'PY'
import json
import os
from pathlib import Path
source = Path(os.environ["GRAPH"])
target = Path(os.environ["BAD_GRAPH"])
graph = json.loads(source.read_text(encoding="utf-8"))
graph["nodes"][0]["evidence"][0]["quote"] = "THIS BAD QUOTE IS NOT IN THE CITED PARAGRAPH"
target.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
  set +e
  python3 "$SCRIPT" finalize --input-dir "$INPUT" --work-dir "$work" --output-dir "$output"
  code=$?
  set -e
  printf '%s\n' "Expected bad-quote finalize exit code: $code"
  if [ "$code" -eq 0 ]; then
    printf '%s\n' "ERROR: bad quote unexpectedly passed" >&2
    exit 1
  fi
  VALIDATION="$output/validation.json" python3 - <<'PY'
import json
import os
from pathlib import Path
report = json.loads(Path(os.environ["VALIDATION"]).read_text(encoding="utf-8"))
assert report["status"] == "partial"
assert any(error["code"] == "bad_quote" for error in report["errors"]), report
result_path = Path(os.environ["VALIDATION"]).with_name("result.json")
result = json.loads(result_path.read_text(encoding="utf-8"))
assert result["status"] == "partial"
print("Bad quote retained artifacts and produced validation.errors code=bad_quote.")
PY
}

case "$MODE" in
  all) run_success; run_bad_quote ;;
  --success-only) run_success ;;
  --bad-quote-only) run_bad_quote ;;
  *) printf '%s\n' "Usage: $0 [all|--success-only|--bad-quote-only]" >&2; exit 64 ;;
esac
