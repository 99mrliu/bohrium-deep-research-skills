#!/usr/bin/env bash
# SMALL SYNTHETIC EXAMPLE only; never an organizer benchmark run.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
EXAMPLE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
BUNDLE_DIR="$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)"
SCRIPT="$BUNDLE_DIR/scripts/evidence_plan.py"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/provenance-constraint-lab-example.XXXXXX")"
if [[ "${KEEP_EXAMPLE_TMP:-0}" == "1" ]]; then
  echo "SYNTHETIC temporary directory retained: $TMP_ROOT"
else
  trap 'rm -rf -- "$TMP_ROOT"' EXIT
fi
WORK="$TMP_ROOT/work"
OUT="$TMP_ROOT/output"
SPEC="$TMP_ROOT/plan_spec.json"
CASE="$EXAMPLE_DIR/synthetic_case.json"
TASK="$EXAMPLE_DIR/task.md"
MATERIALS="$EXAMPLE_DIR/materials"

python3 "$SCRIPT" bootstrap \
  --case "$CASE" --task "$TASK" --materials "$MATERIALS" \
  --work "$WORK" --output "$OUT" --spec "$SPEC"
cp "$EXAMPLE_DIR/plan_spec.json" "$SPEC"
python3 - "$OUT/result.json" "$WORK/source_catalog.json" <<'PY'
import json, sys
result = json.load(open(sys.argv[1], encoding="utf-8"))
catalog = json.load(open(sys.argv[2], encoding="utf-8"))
assert result["case_id"] == "synthetic-provenance-grid-001"
assert result["status"] == "partial"
assert result["validation"]["status"] == "not_run"
assert len(catalog["sources"]) == 1
assert catalog["sources"][0]["source_id"] == "SRC_10CED20F4C84"
assert catalog["sources"][0]["status"] == "extracted_utf8"
assert len(catalog["sources"][0]["sha256"]) == 64
print("PASS early partial + real material catalog")
PY

python3 "$SCRIPT" compile \
  --case "$CASE" --task "$TASK" --materials "$MATERIALS" \
  --work "$WORK" --output "$OUT" --spec "$SPEC"
python3 - "$OUT" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
audit = json.loads((out / "candidate_audit.json").read_text(encoding="utf-8"))
matrix = json.loads((out / "evidence_matrix.json").read_text(encoding="utf-8"))
validation = json.loads((out / "validation.json").read_text(encoding="utf-8"))
plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
required = result["output_contract"]["required_fields"]
assert all(field in result for field in required)
assert result["case_id"] == "synthetic-provenance-grid-001"
assert result["synthetic_example"] is True
assert result["artifact_label"].startswith("SMALL SYNTHETIC EXAMPLE")
assert result["status"] == "complete"
assert result["output_contract"]["unknown_fields"] == []
assert result["scientific_or_safety_approval"] is False
assert validation["status"] == "pass" and validation["errors"] == []
assert matrix["summary"]["verified_material_quotes"] == 5
assert matrix["summary"]["rejected_material_quotes"] == 0
assert matrix["summary"]["verified_case_pointers"] == 18
assert matrix["summary"]["explicit_assumptions"] == 9
assert len(matrix["declared_sources"]) == 3
assert sorted(i for s in matrix["declared_sources"] for i in s["evidence_ids"]) == sorted(e["id"] for e in matrix["entries"])
assert all(e.get("verified") for e in matrix["entries"] if e["type"] != "explicit_assumption")
q_temp = next(e for e in matrix["entries"] if e["id"] == "Q_TEMP")
assert q_temp["locator"]["line_start"] == 5
assert q_temp["locator"]["raw_start"] >= 0
assert q_temp["locator"]["normalized_start"] >= 0
c1, c2, c3 = audit["candidates"]
assert c1["recomputed_total_cost"] == "16.4"
assert [c["to"] for c in c1["arithmetic_corrections"]] == ["1.9", "16.4"]
assert c2["parameter_repairs"][0]["from"] == "32.5"
assert c2["parameter_repairs"][0]["to"] == "30"
assert c2["parameter_repairs"][0]["absolute_distance"] == "2.5"
assert c3["recomputed_total_cost"] == "90"
assert {i["code"] for i in c3["issues"]} == {
    "parameter_out_of_range", "total_cost_arithmetic_error", "over_budget", "over_deadline"
}
assert [r["to"] for r in c3["parameter_repairs"]] == ["40", "30"]
assert c3["repair_proposal"]["remaining_blocking_issue_codes_after_mechanical_repair"] == ["over_budget", "over_deadline"]
assert c3["repair_proposal"]["prices_or_quantities_changed"] is False
assert c3["repair_proposal"]["est_days_changed"] is False
assert plan["recomputed_total_cost"] == "16.4"
assert plan["recomputed_serial_est_days"] == "0.05"
assert [d["action"] for d in plan["candidate_revision_decisions"]] == [
    "exact_arithmetic_correction", "nearest_valid_grid_repair", "reject"
]
png = (out / "candidate_evidence_comparison.png").read_bytes()
assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) > 1000
assert (out / "candidate_evidence_comparison.svg").read_text(encoding="utf-8").startswith("<?xml")
print("PASS complete status, dynamic fields, 5 quotes, 18 pointers, exact costs/grid/violations, real PNG")
PY

# Positive whitespace variant: whitespace may normalize, but the verbatim non-whitespace content may not change.
python3 - "$SPEC" "$TMP_ROOT/whitespace_quote.json" <<'PY'
import json, sys
spec = json.load(open(sys.argv[1], encoding="utf-8"))
spec["evidence"]["material_quotes"][0]["quote"] = "Synthetic planning sentence S1:\n  For this synthetic exercise only,\tthe reaction temperature setting is 30 degC."
json.dump(spec, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
python3 "$SCRIPT" compile --case "$CASE" --task "$TASK" --materials "$MATERIALS" \
  --work "$WORK" --output "$TMP_ROOT/whitespace_output" --spec "$TMP_ROOT/whitespace_quote.json"
python3 - "$TMP_ROOT/whitespace_output" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
matrix = json.loads((out / "evidence_matrix.json").read_text(encoding="utf-8"))
quote = next(e for e in matrix["entries"] if e["id"] == "Q_TEMP")
assert result["status"] == "complete"
assert quote["verified"] is True and quote["match_count"] == 1
assert quote["locator"]["line_start"] == 5
assert quote["normalized_quote"].startswith("Synthetic planning sentence S1: For this")
print("PASS normalized-whitespace quote with actual raw locator")
PY

# Negative 1: a non-verbatim quote must be rejected with nonzero exit and partial result.
python3 - "$SPEC" "$TMP_ROOT/bad_quote.json" <<'PY'
import json, sys
spec = json.load(open(sys.argv[1], encoding="utf-8"))
spec["evidence"]["material_quotes"][0]["quote"] = "This sentence is not present in the synthetic material."
json.dump(spec, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
set +e
python3 "$SCRIPT" compile --case "$CASE" --task "$TASK" --materials "$MATERIALS" \
  --work "$WORK" --output "$TMP_ROOT/negative_quote" --spec "$TMP_ROOT/bad_quote.json"
QUOTE_RC=$?
set -e
[[ "$QUOTE_RC" -ne 0 ]]
echo "negative bad quote exit=$QUOTE_RC"
python3 - "$TMP_ROOT/negative_quote" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
matrix = json.loads((out / "evidence_matrix.json").read_text(encoding="utf-8"))
assert result["status"] == "partial"
assert result["validation"]["status"] == "fail"
assert matrix["summary"]["rejected_material_quotes"] == 1
assert matrix["summary"]["verified_material_quotes"] == 4
assert not next(e for e in matrix["entries"] if e["id"] == "Q_TEMP")["verified"]
print("PASS negative bad quote: nonzero, partial, exact rejection")
PY

# Negative 2: an invalid case JSON pointer must be rejected without losing other candidates.
python3 - "$SPEC" "$TMP_ROOT/bad_pointer.json" <<'PY'
import json, sys
spec = json.load(open(sys.argv[1], encoding="utf-8"))
spec["evidence"]["case_pointers"][0]["pointer"] = "/does_not_exist"
json.dump(spec, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
set +e
python3 "$SCRIPT" compile --case "$CASE" --task "$TASK" --materials "$MATERIALS" \
  --work "$WORK" --output "$TMP_ROOT/negative_pointer" --spec "$TMP_ROOT/bad_pointer.json"
POINTER_RC=$?
set -e
[[ "$POINTER_RC" -ne 0 ]]
echo "negative invalid pointer exit=$POINTER_RC"
python3 - "$TMP_ROOT/negative_pointer" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
matrix = json.loads((out / "evidence_matrix.json").read_text(encoding="utf-8"))
assert result["status"] == "partial"
assert matrix["summary"]["rejected_case_pointers"] == 1
assert matrix["summary"]["verified_case_pointers"] == 17
print("PASS negative invalid JSON pointer: nonzero and partial")
PY

# Negative 3: one malformed candidate is isolated; peer forensic results remain available.
python3 - "$CASE" "$TMP_ROOT/malformed_case.json" <<'PY'
import json, sys
case = json.load(open(sys.argv[1], encoding="utf-8"))
case["candidate_plans"][1]["cost_items"] = [None]
json.dump(case, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
python3 "$SCRIPT" bootstrap --case "$TMP_ROOT/malformed_case.json" --task "$TASK" \
  --materials "$MATERIALS" --work "$TMP_ROOT/malformed_work" \
  --output "$TMP_ROOT/malformed_early" --spec "$TMP_ROOT/malformed_spec.json"
cp "$SPEC" "$TMP_ROOT/malformed_spec.json"
set +e
python3 "$SCRIPT" compile --case "$TMP_ROOT/malformed_case.json" --task "$TASK" \
  --materials "$MATERIALS" --work "$TMP_ROOT/malformed_work" \
  --output "$TMP_ROOT/malformed_output" --spec "$TMP_ROOT/malformed_spec.json"
MALFORMED_RC=$?
set -e
[[ "$MALFORMED_RC" -ne 0 ]]
echo "negative malformed candidate exit=$MALFORMED_RC"
python3 - "$TMP_ROOT/malformed_output" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
audit = json.loads((out / "candidate_audit.json").read_text(encoding="utf-8"))
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
assert len(audit["candidates"]) == 3
assert audit["candidates"][0]["recomputed_total_cost"] == "16.4"
assert audit["candidates"][1]["malformed"] is True
assert audit["candidates"][2]["recomputed_total_cost"] == "90"
assert result["status"] == "partial"
print("PASS malformed candidate isolation: peers C1=16.4 and C3=90 retained")
PY

# Dynamic contract: an unknown required field stays explicit partial and prevents complete.
python3 - "$CASE" "$TMP_ROOT/unknown_field_case.json" <<'PY'
import json, sys
case = json.load(open(sys.argv[1], encoding="utf-8"))
case["output_contract"]["required_fields"].append("organizer_novel_payload")
json.dump(case, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
python3 "$SCRIPT" bootstrap --case "$TMP_ROOT/unknown_field_case.json" --task "$TASK" \
  --materials "$MATERIALS" --work "$TMP_ROOT/unknown_field_work" \
  --output "$TMP_ROOT/unknown_field_early" --spec "$TMP_ROOT/unknown_field_spec.json"
cp "$SPEC" "$TMP_ROOT/unknown_field_spec.json"
python3 "$SCRIPT" compile --case "$TMP_ROOT/unknown_field_case.json" --task "$TASK" \
  --materials "$MATERIALS" --work "$TMP_ROOT/unknown_field_work" \
  --output "$TMP_ROOT/unknown_field_output" --spec "$TMP_ROOT/unknown_field_spec.json"
python3 - "$TMP_ROOT/unknown_field_output/result.json" <<'PY'
import json, sys
result = json.load(open(sys.argv[1], encoding="utf-8"))
assert result["validation"]["status"] == "pass"
assert result["status"] == "partial"
assert result["organizer_novel_payload"]["partial"] is True
assert result["output_contract"]["unknown_fields"] == ["organizer_novel_payload"]
assert result["output_contract"]["all_required_fields_present"] is True
print("PASS unknown dynamic field: present, explicit partial, no fabricated mapping")
PY

# Exact finite-grid arithmetic beyond the Decimal context's 40-digit precision.
python3 - "$SCRIPT" <<'PY'
import runpy, sys
from decimal import Decimal
module = runpy.run_path(sys.argv[1], run_name="evidence_plan_grid_regression")
large = "12345678901234567890123456789012345678901"
case = {"parameter_domains": {
    "fine": {"type":"range", "min":"0", "max":"1", "step":"0.1", "unit":"synthetic_unit"},
    "large": {"type":"range", "min":"0", "max":large, "step":"1", "unit":"synthetic_count"},
}}
domains, domain_issues = module["audit_domains"](case)
assert domain_issues == [], domain_issues
tiny_offset = Decimal("0.30000000000000000000000000000000000000001")
issues, repairs = module["check_parameters"](
    {"fine":tiny_offset, "large":Decimal(large)}, domains, "/candidate_plans/0/parameters")
assert len(issues) == 1 and issues[0]["code"] == "parameter_off_grid", issues
assert issues[0]["case_pointer"] == "/candidate_plans/0/parameters/fine"
nearest, distance, index = module["nearest_grid"](tiny_offset, domains["fine"])
assert nearest == Decimal("0.3") and distance == Decimal("1e-41") and index == 3
assert repairs[0]["to"] == "0.3"
print("PASS exact grid: 1e-41 offset rejected; 41-digit valid grid accepted; nearest distance exact")
PY

# Optional renderer failure, tested inside one Python process so a local launcher cannot
# reinterpret the intentionally blocked optional import as a missing Python runtime.
python3 - "$SCRIPT" "$CASE" "$TMP_ROOT/no_png_output" <<'PY'
import builtins, json, pathlib, runpy, sys
script, case_path, out_arg = sys.argv[1:]
out = pathlib.Path(out_arg)
out.mkdir(parents=True, exist_ok=True)
module = runpy.run_path(script, run_name="evidence_plan_example_test")
case = json.loads(pathlib.Path(case_path).read_text(encoding="utf-8"))
audit = module["audit_candidates"](case)
matrix = {"summary": {"verified_material_quotes": 5, "verified_case_pointers": 18, "explicit_assumptions": 9}}
original_import = builtins.__import__
def blocked_import(name, *args, **kwargs):
    if name == "matplotlib" or name.startswith("matplotlib."):
        raise ImportError("synthetic forced matplotlib absence")
    return original_import(name, *args, **kwargs)
builtins.__import__ = blocked_import
try:
    warnings, png_ready = module["render_comparison"](out, audit, matrix)
finally:
    builtins.__import__ = original_import
assert png_ready is False
assert not (out / "candidate_evidence_comparison.png").exists()
assert "text fallback" in (out / "candidate_evidence_comparison.svg").read_text(encoding="utf-8")
assert any("PNG preview missing" in w for w in warnings)
print("PASS forced matplotlib absence in render_comparison: fallback SVG, no fake PNG")
PY

# Retain only illustrative text outputs in the text-only source bundle.
mkdir -p "$EXAMPLE_DIR/output"
for name in plan.json plan.md evidence_matrix.json evidence_matrix.md candidate_audit.json \
            validation.json result.json candidate_evidence_comparison.svg; do
  cp "$OUT/$name" "$EXAMPLE_DIR/output/$name"
done
if [[ -n "${EXAMPLE_PREVIEW_COPY:-}" ]]; then
  cp "$OUT/candidate_evidence_comparison.png" "$EXAMPLE_PREVIEW_COPY"
  echo "SYNTHETIC PNG inspection copy: $EXAMPLE_PREVIEW_COPY"
fi
echo "ALL SYNTHETIC POSITIVE AND NEGATIVE TESTS PASSED"
