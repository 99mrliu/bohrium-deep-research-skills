#!/usr/bin/env bash
# SYNTHETIC / 合成端到端示例；可从任意 cwd 运行，不访问网络或其他案例。
set -u -o pipefail
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
SYN="$SKILL_DIR/examples/synthetic"
GEN="$SYN/generated"
ENGINE="$SKILL_DIR/scripts/release_engine.py"
PYTHON="${PYTHON:-python3}"
TMP=""

cleanup() {
  if [ -n "$TMP" ] && [ -d "$TMP" ]; then
    rm -rf -- "$TMP"
  fi
}
trap cleanup EXIT HUP INT TERM

# Only remove this example's own generated directory.
if [ -d "$GEN" ]; then
  "$PYTHON" -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$GEN"
fi
mkdir -p "$GEN/good/work" "$GEN/good/output" "$GEN/bad/work" "$GEN/bad/output"
TMP="$(mktemp -d)"

set -e
"$PYTHON" "$ENGINE" init --input-dir "$SYN/input" --work-dir "$GEN/good/work" --output-dir "$GEN/good/output"
cp "$SYN/agent/base_graph.json" "$SYN/agent/incoming.json" "$SYN/agent/decisions.json" "$SYN/agent/queries.json" "$GEN/good/work/"
"$PYTHON" "$ENGINE" release --work-dir "$GEN/good/work" --output-dir "$GEN/good/output"

# Persisted failure example: a same-name merge without evidence must be rejected.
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

# Regression 1: keep_distinct without its two-source decision evidence must not complete.
mkdir -p "$TMP/keep-work" "$TMP/keep-output"
cp -R "$GEN/good/work/." "$TMP/keep-work/"
"$PYTHON" - "$TMP/keep-work/decisions.json" <<'PY'
import json
from pathlib import Path
import sys
path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
decision = next(x for x in data["decisions"] if x["action"] == "keep_distinct")
decision["evidence"] = []
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
set +e
"$PYTHON" "$ENGINE" release --work-dir "$TMP/keep-work" --output-dir "$TMP/keep-output"
KEEP_CODE=$?
set -e

# Regression 2: three executed but empty queries are not three evidenced answers.
mkdir -p "$TMP/empty-work" "$TMP/empty-output"
cp -R "$GEN/good/work/." "$TMP/empty-work/"
"$PYTHON" - "$TMP/empty-work/queries.json" <<'PY'
import json
from pathlib import Path
import sys
path = Path(sys.argv[1])
data = {"schema_version": "1.0", "queries": [
    {"id": f"EMPTY_{i}", "type": "find", "description": "Deliberate empty regression.",
     "match": {"label_contains": f"ABSENT_{i}"}, "regression": True}
    for i in range(1, 4)
]}
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
set +e
"$PYTHON" "$ENGINE" release --work-dir "$TMP/empty-work" --output-dir "$TMP/empty-output"
EMPTY_CODE=$?
set -e

# Regression 3: a legitimate defer stays partial, while task-specific contract overrides still work.
mkdir -p "$TMP/defer-work" "$TMP/defer-output"
cp -R "$GEN/good/work/." "$TMP/defer-work/"
"$PYTHON" - "$TMP/defer-work/decisions.json" <<'PY'
import json
from pathlib import Path
import sys
path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
decision = next(x for x in data["decisions"] if x["action"] == "keep_distinct")
decision["action"] = "defer"
decision["rationale"] = "Deliberate unresolved identity regression; release must remain partial."
data["result_overrides"] = {"answer": {"review_note": "Synthetic contract override regression."}}
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
set +e
"$PYTHON" "$ENGINE" release --work-dir "$TMP/defer-work" --output-dir "$TMP/defer-output"
DEFER_CODE=$?
set -e

"$PYTHON" - "$GEN" "$BAD_CODE" "$KEEP_CODE" "$EMPTY_CODE" "$DEFER_CODE" "$TMP" <<'PY'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
bad_code, keep_code, empty_code, defer_code = map(int, sys.argv[2:6])
tmp = Path(sys.argv[6])
good = json.loads((root / "good/output/result.json").read_text(encoding="utf-8"))
bad = json.loads((root / "bad/output/result.json").read_text(encoding="utf-8"))
gates = json.loads((root / "good/output/quality_gates.json").read_text(encoding="utf-8"))
keep = json.loads((tmp / "keep-output/result.json").read_text(encoding="utf-8"))
empty = json.loads((tmp / "empty-output/result.json").read_text(encoding="utf-8"))
defer = json.loads((tmp / "defer-output/result.json").read_text(encoding="utf-8"))
assert good["status"] == "complete" and gates["all_passed"] is True
assert len(gates["checks"]) == 14
assert bad["status"] == "partial" and bad_code == 2
assert keep["status"] == "partial" and keep_code == 2
assert not next(x for x in keep["quality_gates"]["checks"] if x["id"] == "cross_paper_decision_evidence")["passed"]
assert empty["status"] == "partial" and empty_code == 2
assert not next(x for x in empty["quality_gates"]["checks"] if x["id"] == "at_least_3_evidenced_query_results")["passed"]
assert defer["status"] == "partial" and defer_code == 2
assert not next(x for x in defer["quality_gates"]["checks"] if x["id"] == "no_unresolved_deferrals")["passed"]
assert defer["answer"]["review_note"] == "Synthetic contract override regression."
assert len(good["release_graph"]["conflicts"]) >= 1
assert len(good["query_results"]) >= 3
assert all("diff" in q and "result_ids" in q and "readable_summary" in q for q in good["query_results"])
coverage = good["evidence_coverage"]
assert coverage["covered_objects"] == coverage["total_objects"] and coverage["object_coverage_ratio"] == 1.0
keep_decision = next(x for x in good["decision_audit"] if x["action"] == "keep_distinct")
assert keep_decision["baseline_target_id"] == "B_SAMPLE_ABX" and len(keep_decision["evidence"]) == 2
report = (root / "good/output/release_report.md").read_text(encoding="utf-8")
for text in ("## Node and edge evidence coverage", "## Cross-paper merge and keep_distinct decisions",
             "### Q2_NEIGHBORS_CALORX", "A-P3", "B-P3", "added nodes / edges", "exact decision evidence"):
    assert text in report, text
print(json.dumps({
    "notice": "SYNTHETIC / 合成示例，非正式答案",
    "good_release_exit": 0,
    "bad_release_exit": bad_code,
    "keep_distinct_without_evidence_exit": keep_code,
    "all_empty_queries_exit": empty_code,
    "valid_defer_exit": defer_code,
    "good_status": good["status"],
    "quality_gates_passed": f"{sum(x['passed'] for x in gates['checks'])}/{len(gates['checks'])}",
    "evidence_object_coverage": coverage["object_coverage_ratio"],
    "good_queries": len(good["query_results"]),
    "good_conflicts": len(good["release_graph"]["conflicts"]),
    "report_lines": len(report.splitlines()),
    "generated": str(root)
}, ensure_ascii=False, indent=2))
PY
