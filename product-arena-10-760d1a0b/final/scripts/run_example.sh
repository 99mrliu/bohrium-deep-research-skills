#!/usr/bin/env bash
# SYNTHETIC / 合成端到端回归；可从任意 cwd 运行，不访问网络或其他案例。
set -euo pipefail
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
mkdir -p "$GEN"

prepare_case() {
  local name="$1" decisions="$2" queries="$3"
  mkdir -p "$GEN/$name/work" "$GEN/$name/output"
  "$PYTHON" "$ENGINE" init --input-dir "$SYN/input" --work-dir "$GEN/$name/work" --output-dir "$GEN/$name/output"
  cp "$SYN/agent/base_graph.json" "$SYN/agent/incoming.json" "$GEN/$name/work/"
  cp "$decisions" "$GEN/$name/work/decisions.json"
  cp "$queries" "$GEN/$name/work/queries.json"
}

prepare_case good "$SYN/agent/decisions.json" "$SYN/agent/queries.json"
"$PYTHON" "$ENGINE" release --work-dir "$GEN/good/work" --output-dir "$GEN/good/output"

# A second independent run must be byte-identical in every final output file.
prepare_case good_repeat "$SYN/agent/decisions.json" "$SYN/agent/queries.json"
"$PYTHON" "$ENGINE" release --work-dir "$GEN/good_repeat/work" --output-dir "$GEN/good_repeat/output"

prepare_case bad_merge "$SYN/bad_decisions.json" "$SYN/agent/queries.json"
prepare_case bad_keep_distinct "$SYN/bad_keep_distinct.json" "$SYN/agent/queries.json"
prepare_case bad_empty_queries "$SYN/agent/decisions.json" "$SYN/bad_empty_queries.json"

set +e
"$PYTHON" "$ENGINE" release --work-dir "$GEN/bad_merge/work" --output-dir "$GEN/bad_merge/output"
BAD_MERGE_CODE=$?
"$PYTHON" "$ENGINE" release --work-dir "$GEN/bad_keep_distinct/work" --output-dir "$GEN/bad_keep_distinct/output"
BAD_KEEP_CODE=$?
"$PYTHON" "$ENGINE" release --work-dir "$GEN/bad_empty_queries/work" --output-dir "$GEN/bad_empty_queries/output"
BAD_EMPTY_CODE=$?
set -e

"$PYTHON" - "$GEN" "$BAD_MERGE_CODE" "$BAD_KEEP_CODE" "$BAD_EMPTY_CODE" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
bad_codes = [int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])]

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def failed_gates(result):
    return [check["id"] for check in result["quality_gates"]["checks"] if not check["passed"]]

good = load(root / "good/output/result.json")
good_gates = load(root / "good/output/quality_gates.json")
good_queries = load(root / "good/output/query_results.json")
good_report = (root / "good/output/release_report.md").read_text(encoding="utf-8")
assert good["status"] == "complete" and good_gates["all_passed"] is True
assert all(item["passed"] for item in good_gates["evidence_coverage"])
assert all(item["passed"] for item in good_gates["decision_evidence"])
keep = next(item for item in good_gates["decision_evidence"] if item["incoming_node_id"] == "I_SAMPLE_ABX")
assert keep["action"] == "keep_distinct" and keep["comparison_node_id"] == "B_SAMPLE_ABX"
assert keep["expected_sources"] == ["SYN-PAPER-A", "SYN-PAPER-B"]
assert len(good_queries) >= 3
assert sum(bool(q["after"]["subgraph"]["evidence"]) for q in good_queries) >= 3
assert all(q.get("result_ids") and q.get("diff") and q.get("readable_summary") for q in good_queries)
assert "## Evidence coverage" in good_report
assert "## Cross-paper decisions" in good_report
assert "release evidence:" in good_report
assert len(good["release_graph"]["conflicts"]) >= 1

bad_specs = [
    ("bad_merge", bad_codes[0], "evidence_complete_exact"),
    ("bad_keep_distinct", bad_codes[1], "cross_paper_decisions_evidenced"),
    ("bad_empty_queries", bad_codes[2], "at_least_3_evidenced_query_results"),
]
bad_summary = {}
for name, code, required_failed_gate in bad_specs:
    result = load(root / name / "output/result.json")
    assert code == 2, (name, code)
    assert result["status"] == "partial", (name, result["status"])
    assert required_failed_gate in failed_gates(result), (name, failed_gates(result))
    bad_summary[name] = {"exit": code, "status": result["status"], "failed_gates": failed_gates(result)}

def tree_hashes(directory):
    return {
        str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*")) if path.is_file()
    }

first = tree_hashes(root / "good/output")
second = tree_hashes(root / "good_repeat/output")
assert first == second, "Determinism failure: repeated good output trees differ"
tree_digest = hashlib.sha256("\n".join(f"{name}:{digest}" for name, digest in first.items()).encode("utf-8")).hexdigest()

print(json.dumps({
    "notice": "SYNTHETIC / 合成示例，非正式答案",
    "good_release_exit": 0,
    "good_status": good["status"],
    "quality_gates": len(good_gates["checks"]),
    "evidence_objects": len(good_gates["evidence_coverage"]),
    "cross_paper_decisions": len(good_gates["decision_evidence"]),
    "good_queries": len(good_queries),
    "evidenced_queries": sum(bool(q["after"]["subgraph"]["evidence"]) for q in good_queries),
    "good_conflicts": len(good["release_graph"]["conflicts"]),
    "deterministic_output_tree_sha256": tree_digest,
    "bad": bad_summary,
    "generated": str(root),
}, ensure_ascii=False, indent=2))
PY
