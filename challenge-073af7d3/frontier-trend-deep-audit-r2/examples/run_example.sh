#!/usr/bin/env sh
# 好例应成功（status=partial 是诚实缺失标记）；坏例应以 2 失败。
set -eu
export PYTHONDONTWRITEBYTECODE=1
EXAMPLE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)
CASE_DIR="$EXAMPLE_DIR/synthetic_case"
GOOD_OUT="$EXAMPLE_DIR/example_output"
BAD_OUT="$EXAMPLE_DIR/broken_output"

python3 "$SKILL_DIR/scripts/temporal_audit.py" \
  --case "$CASE_DIR/case.json" \
  --records "$CASE_DIR/records.json" \
  --analysis "$CASE_DIR/analysis.json" \
  --outdir "$GOOD_OUT"

python3 - "$GOOD_OUT/result.json" "$GOOD_OUT/audit.json" <<'PY'
import json
import sys
from pathlib import Path
result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
audit = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
case = json.loads(Path(sys.argv[1]).parent.parent.joinpath("synthetic_case/case.json").read_text(encoding="utf-8"))
assert result["case_id"] == "synthetic-frontier-evidence-audit-v1"
assert result["status"] == "partial"  # unknown year 与缺失引用数不得被隐藏
assert result["raw_record_count"] == 18
assert result["canonical_record_count"] == 17
assert result["unknown_year_record_ids"] == ["r012"]
assert result["research_protocol"]["research_question"]
assert audit["research_protocol_audit"]["missing_fields"] == []
assert len(result["annual_counts"]) == 7
assert result["annual_counts"][-1]["right_truncation_flag"] is True
assert [p["candidate_year"] for p in result["breakpoint_candidates"]] == [2020]
assert len(result["phases"]) == 3
assert all(len(p["representative_works"]) == 3 for p in result["phases"])
assert len(result["evidence_matrix"]) == 8
assert sum(row["conclusion_type"] == "frontier_candidate" for row in result["evidence_matrix"]) == 2
assert len(result["topic_trajectories"]) == 4
assert all(len(t["counts_by_year"]) == 7 for t in result["topic_trajectories"])
assert len(result["evolution_events"]) == 2
assert all(e["when"] and e["why"] for e in result["evolution_events"])
assert len(result["frontier_screen"]) == 2
assert all(f["screening_status"] == "insufficient_recent_activity_evidence" for f in result["frontier_screen"])
assert all(f["screen_checks"]["near_miss_references_resolved"] for f in result["frontier_screen"])
assert all(e["topic_endpoint_evidence"] and e["evidence_by_year"] for e in result["evolution_events"])
assert len(result["date_basis_sensitivity"]) == 7
row2017 = next(row for row in result["date_basis_sensitivity"] if row["year"] == 2017)
assert (row2017["online_count"], row2017["preprint_count"], row2017["first_public_count"]) == (0, 1, 1)
assert all(v["evidence_id_coverage"] == 1.0 for v in result["evidence_coverage"]["coverage_by_product"].values())
assert all(g["status"] == "bounded_absence_supported" for g in result["gap_evidence_audit"])
assert audit["deduplication"]["exact_duplicate_count"] == 1
assert len(audit["deduplication"]["near_duplicate_candidates"]) == 1
assert set(case["output_contract"]) <= set(result)
print("synthetic good-example assertions: PASS")
PY

set +e
python3 "$SKILL_DIR/scripts/temporal_audit.py" \
  --case "$CASE_DIR/case.json" \
  --records "$CASE_DIR/records.json" \
  --analysis "$CASE_DIR/analysis_broken.json" \
  --outdir "$BAD_OUT"
BAD_CODE=$?
set -e
if [ "$BAD_CODE" -ne 2 ]; then
  echo "expected broken evidence to exit 2, got $BAD_CODE" >&2
  exit 1
fi
python3 - "$BAD_OUT/result.json" <<'PY'
import json
import sys
from pathlib import Path
result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert result["status"] == "blocked"
assert result["error"]["type"] == "input_or_evidence_validation"
assert "record-does-not-exist" in result["error"]["message"]
print("synthetic broken-evidence assertions: PASS (expected exit 2)")
PY
