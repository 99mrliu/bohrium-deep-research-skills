#!/bin/sh
# 合成示例 / synthetic, illustrative；不代表真实研究结论。
set -eu

if [ "$#" -ne 1 ]; then
  echo "Usage: $0 OUTPUT_DIR" >&2
  exit 64
fi

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SCRIPTS="$HERE/../scripts"
OUT=$1
PYTHON=${PYTHON:-python3}
export PYTHONDONTWRITEBYTECODE=1

mkdir -p "$OUT/positive" "$OUT/work" "$OUT/negative-missing-arbitration" "$OUT/negative-silent-protocol" "$OUT/negative-reason-conflict"

"$PYTHON" "$SCRIPTS/init_result.py" \
  --case "$HERE/case.json" --task "$HERE/task.md" \
  --work-dir "$OUT/work" --output-dir "$OUT/positive"

"$PYTHON" "$SCRIPTS/adjudicate.py" \
  --case "$HERE/case.json" --records "$HERE/records.jsonl" \
  --baseline-protocol "$HERE/protocol.frozen.json" \
  --protocol "$HERE/protocol.frozen.json" \
  --reviewer "reviewer_a=$HERE/reviewer_a.jsonl" \
  --reviewer "reviewer_b=$HERE/reviewer_b.jsonl" \
  --arbitrations "$HERE/arbitrations.jsonl" \
  --synthetic --output-dir "$OUT/positive"

"$PYTHON" "$SCRIPTS/finalize_result.py" \
  --case "$HERE/case.json" --output-dir "$OUT/positive" \
  --values "$HERE/result-values.json" \
  --quality "$HERE/quality_assessments.json" \
  --claims "$HERE/claims.json" \
  --evidence-matrix "$HERE/evidence_matrix.jsonl" \
  --search-strategy "$HERE/search_strategy.json"

"$PYTHON" "$HERE/regression_tests.py" "$OUT/positive" "$OUT/finalizer-regression"

set +e
"$PYTHON" "$SCRIPTS/adjudicate.py" \
  --case "$HERE/case.json" --records "$HERE/records.jsonl" \
  --baseline-protocol "$HERE/protocol.frozen.json" \
  --protocol "$HERE/protocol.frozen.json" \
  --reviewer "reviewer_a=$HERE/reviewer_a.jsonl" \
  --reviewer "reviewer_b=$HERE/reviewer_b.jsonl" \
  --arbitrations "$HERE/negative/arbitrations.missing-ft.jsonl" \
  --synthetic --output-dir "$OUT/negative-missing-arbitration" \
  >"$OUT/negative-missing-arbitration/stdout.log" \
  2>"$OUT/negative-missing-arbitration/stderr.log"
MISSING_CODE=$?

"$PYTHON" "$SCRIPTS/adjudicate.py" \
  --case "$HERE/case.json" --records "$HERE/records.jsonl" \
  --baseline-protocol "$HERE/protocol.frozen.json" \
  --protocol "$HERE/negative/protocol.silently-modified.json" \
  --reviewer "reviewer_a=$HERE/reviewer_a.jsonl" \
  --reviewer "reviewer_b=$HERE/reviewer_b.jsonl" \
  --arbitrations "$HERE/arbitrations.jsonl" \
  --synthetic --output-dir "$OUT/negative-silent-protocol" \
  >"$OUT/negative-silent-protocol/stdout.log" \
  2>"$OUT/negative-silent-protocol/stderr.log"
SILENT_CODE=$?

"$PYTHON" "$SCRIPTS/adjudicate.py" \
  --case "$HERE/case.json" --records "$HERE/records.jsonl" \
  --baseline-protocol "$HERE/protocol.frozen.json" \
  --protocol "$HERE/protocol.frozen.json" \
  --reviewer "reviewer_a=$HERE/reviewer_a.jsonl" \
  --reviewer "reviewer_b=$HERE/negative/reviewer_b.reason-conflict.jsonl" \
  --arbitrations "$HERE/arbitrations.jsonl" \
  --synthetic --output-dir "$OUT/negative-reason-conflict" \
  >"$OUT/negative-reason-conflict/stdout.log" \
  2>"$OUT/negative-reason-conflict/stderr.log"
REASON_CONFLICT_CODE=$?
set -e

if [ "$MISSING_CODE" -eq 0 ] || [ "$SILENT_CODE" -eq 0 ] || [ "$REASON_CONFLICT_CODE" -eq 0 ]; then
  echo "ERROR: an expected-failure negative case returned zero" >&2
  exit 1
fi

"$PYTHON" - "$OUT" "$MISSING_CODE" "$SILENT_CODE" "$REASON_CONFLICT_CODE" "$SCRIPTS" <<'PY'
import json
import math
import pathlib
import sys

out = pathlib.Path(sys.argv[1])
missing_code = int(sys.argv[2])
silent_code = int(sys.argv[3])
reason_conflict_code = int(sys.argv[4])
scripts_dir = pathlib.Path(sys.argv[5])
sys.path.insert(0, str(scripts_dir))
from adjudicate import kappa_metric
from init_result import extract_contract_fields, initial_result
positive = out / "positive"
result = json.loads((positive / "result.json").read_text(encoding="utf-8"))
finals = [json.loads(x) for x in (positive / "final_decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
disagreements = [json.loads(x) for x in (positive / "disagreements.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
metrics = json.loads((positive / "agreement_metrics.json").read_text(encoding="utf-8"))
flow = json.loads((positive / "flow.json").read_text(encoding="utf-8"))
synthesis = (positive / "synthesis.md").read_text(encoding="utf-8")
regression = json.loads((out / "finalizer-regression" / "results.json").read_text(encoding="utf-8"))
by_stage = {row["stage"]: row for row in metrics["stages"]}
assert result["status"] == "complete" and result["case_id"] == "synthetic-screening-001"
assert result["custom_delivery"]["note"] and result["custom_delivery"]["audit_scope"]
assert result["sources"] and all(row.get("source_id") for row in result["evidence_matrix"])
assert "运行状态：**complete**" in synthesis
assert all(token in synthesis for token in ("C01", "E01", "SYNTHETIC-R01-FT", "研究空白", "冲突证据"))
assert regression["overall_status"] == "passed" and len(regression["checks"]) == 5
assert {r["record_id"] for r in finals if r["stage"] == "FT" and r["decision"] == "include"} == {"R01", "R03"}
assert {(r["record_id"], r["stage"]) for r in disagreements} == {("R02", "TA"), ("R03", "FT")}
assert all(r["arbitration"]["arbitrator_id"] == "arbitrator_x" for r in disagreements)
assert math.isclose(by_stage["TA"]["kappa"], 4 / 7, abs_tol=1e-12)
assert math.isclose(by_stage["FT"]["kappa"], 0.4, abs_tol=1e-12)
assert flow["prisma_counts"]["studies_included"] == 2
assert flow["prisma_counts"]["reports_not_retrieved"] == 1
assert not any(r["record_id"] == "R02" and r["stage"] == "FT" for r in finals)
assert not any(r["record_id"] == "R05" and r["stage"] == "FT" for r in finals)
assert missing_code != 0 and silent_code != 0 and reason_conflict_code != 0
flat_pairs = [({"decision": "include"}, {"decision": "include"}) for _ in range(4)]
flat_metric = kappa_metric(flat_pairs, "TA")
assert flat_metric["kappa"] is None and flat_metric["expected_agreement"] == 1
assert flat_metric["observed_agreement"] == 1 and flat_metric["explanation"]
assert extract_contract_fields([{"name": "review"}, {"path": "nested.note"}]) == ["review", "nested.note"]
nested_partial, nested_fields = initial_result(
    {"case_id": "nested-contract", "output_contract": [{"path": "review.note"}]}, "task.md")
assert nested_fields == ["review.note"] and nested_partial["review"]["note"] == "__PENDING__"
assert nested_partial["status"] == "partial"
checks = {
    "synthetic_notice": "合成示例 / synthetic, illustrative；正负例均为合成流程测试，不代表真实研究结论。",
    "positive": {
        "status": "passed",
        "result_status": result["status"],
        "final_decision_rows": len(finals),
        "disagreements": [[r["record_id"], r["stage"]] for r in disagreements],
        "ta_kappa": by_stage["TA"]["kappa"],
        "ft_kappa": by_stage["FT"]["kappa"],
        "prisma_counts": flow["prisma_counts"],
        "custom_contract_coverage": "passed"
    },
    "negative_missing_ft_arbitration": {
        "expected": "nonzero", "actual_exit_code": missing_code, "status": "passed",
        "stderr_log": "negative-missing-arbitration/stderr.log"
    },
    "negative_silent_protocol_modification": {
        "expected": "nonzero", "actual_exit_code": silent_code, "status": "passed",
        "stderr_log": "negative-silent-protocol/stderr.log"
    },
    "negative_exclusion_reason_conflict": {
        "expected": "nonzero", "actual_exit_code": reason_conflict_code, "status": "passed",
        "stderr_log": "negative-reason-conflict/stderr.log"
    },
    "kappa_zero_marginal_variance": {
        "status": "passed", "observed_agreement": flat_metric["observed_agreement"],
        "expected_agreement": flat_metric["expected_agreement"], "kappa": flat_metric["kappa"]
    },
    "dynamic_nested_contract_and_partial": {"status": "passed", "fields": nested_fields},
    "finalizer_source_and_recomputation_regressions": {
        "status": regression["overall_status"],
        "cases": [row["case"] for row in regression["checks"]],
        "report": "finalizer-regression/results.json"
    },
    "readable_synthesis": {
        "status": "passed", "artifact": "positive/synthesis.md",
        "contains_claim_evidence_and_source_links": True
    },
    "overall_status": "passed"
}
(out / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"overall_status": "passed", "checks": str(out / "checks.json")}, ensure_ascii=False))
PY
