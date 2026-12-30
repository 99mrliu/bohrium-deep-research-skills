#!/bin/sh
# SYNTHETIC end-to-end test. Python 3.9+ stdlib only; no network or external package.
set -eu
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
TMP_BASE=${TMPDIR:-"$SCRIPT_DIR"}
mkdir -p "$TMP_BASE"
RUN_ROOT=$(mktemp -d "${TMP_BASE%/}/formula-source-forensics.XXXXXX")
KEEP_SYNTHETIC_OUTPUT=${KEEP_SYNTHETIC_OUTPUT:-1}
cleanup() {
  if [ "$KEEP_SYNTHETIC_OUTPUT" != "1" ]; then
    case "$RUN_ROOT" in
      "$TMP_BASE"/formula-source-forensics.*) rm -rf -- "$RUN_ROOT" ;;
      *) printf '%s\n' "Refusing unsafe cleanup: $RUN_ROOT" >&2 ;;
    esac
  fi
}
trap cleanup EXIT HUP INT TERM
export PYTHONDONTWRITEBYTECODE=1
PYTHON=${PYTHON:-python3}
FIXTURE="$SCRIPT_DIR/fixture"
mkdir -p "$RUN_ROOT/main" "$RUN_ROOT/malformed" "$RUN_ROOT/missing"
cp -R "$FIXTURE/input" "$RUN_ROOT/main/input"
cp "$FIXTURE/analysis.json" "$RUN_ROOT/main/analysis.json"

printf '%s\n' "=== SYNTHETIC main: bootstrap -> extract -> scaffold -> finalize ==="
"$PYTHON" -B "$SKILL_DIR/scripts/bootstrap.py" --input-dir "$RUN_ROOT/main/input" --work-dir "$RUN_ROOT/main/work" --output-dir "$RUN_ROOT/main/output"
"$PYTHON" -B "$SKILL_DIR/scripts/mathml_forensics.py" --manifest "$RUN_ROOT/main/work/bootstrap_manifest.json"
"$PYTHON" -B "$SKILL_DIR/scripts/scaffold_analysis.py" --manifest "$RUN_ROOT/main/work/bootstrap_manifest.json" --catalog "$RUN_ROOT/main/work/formula_catalog.json" --output "$RUN_ROOT/main/analysis_skeleton.json"
"$PYTHON" -B "$SKILL_DIR/scripts/finalize.py" --manifest "$RUN_ROOT/main/work/bootstrap_manifest.json" --catalog "$RUN_ROOT/main/work/formula_catalog.json" --analysis "$RUN_ROOT/main/analysis.json"
"$PYTHON" -B - "$RUN_ROOT/main" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
result = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
case = json.loads((root / "input/case.json").read_text(encoding="utf-8"))
catalog = json.loads((root / "output/formula_catalog.json").read_text(encoding="utf-8"))
required = set(case["output_contract"]["required_fields"])
assert required <= set(result), required - set(result)
assert result["case_id"] == case["case_id"] and result["status"] == "success"
assert result["synthetic"] is True and catalog["synthetic"] is True
assert catalog["formula_count"] == 5  # three publisher nodes + two derived nodes
publisher = catalog["publisher_file_index"]
derived = catalog["derived_file_index"]
assert catalog["source_files"][publisher]["formula_count"] == 3
assert catalog["source_files"][derived]["formula_count"] == 2
missing = catalog["comparison"]["missing_from_source_formulas"]
assert [x["publisher"]["source_id"] for x in missing] == ["eq-energy"]
assert not catalog["comparison"]["orphan_source_formulas"]
assert not catalog["comparison"]["duplicate_groups"]
energy = next(x for x in catalog["formulas"] if x["file_index"] == publisher and x["source_id"] == "eq-energy")
assert "\\frac" in energy["latex"] and "\\sqrt" in energy["latex"]
assert "_{" in energy["latex"] and "}^{" in energy["latex"]
assert "\\operatorname{InvisibleTimes}" in energy["latex"]
assert energy["formula_number"] == "(1)"
assert energy["source_locator"]["xpath"].endswith("/disp-formula[1]/math[1]")
assert any(t.get("invisible_operator") == "invisible_times" for t in energy["tokens"])
assert energy["structured_tree"]["tag"] == "math"
delta = next(x for x in result["variable_definitions"] if x["symbol"] == "δ")
assert delta["origin"] == "not_reported" and delta["definition"] == "not_reported"
report = (root / "output/formula_report.md").read_text(encoding="utf-8")
assert report.startswith("# SYNTHETIC") and "MISSING / PUBLISHER ONLY" in report
assert "## Derivations and recomputation" in report and "EXACT_VERIFIED" in report
assert "No derivation was claimed" not in report
assert pathlib.Path(result["provenance_ledger"]).is_file()
assert result["recomputation"]["overall_status"] == "complete"
assert result["recomputation"]["verdict_counts"] == {"exact_verified": 4, "numeric_witness": 0, "blocked": 0, "violated": 0}
assert result["recomputation"]["steps"][-1]["samples"][0]["value"] == "0"
assert result["numeric_verification"]["status"] == "complete"
assert result["numeric_verification"]["checks"][0]["status"] == "verified"
assert result["numeric_verification"]["checks"][0]["exact_value"] == "1/2"
assert pathlib.Path(result["derivation_check"]).is_file()
assert pathlib.Path(result["numeric_check"]).is_file()
workplan = json.loads((root / "work/workplan.json").read_text(encoding="utf-8"))
skeleton = json.loads((root / "analysis_skeleton.json").read_text(encoding="utf-8"))
assert workplan["formula_count"] == 5 and len(skeleton["formula_explanations"]) == 3
print("CONTRACT_ASSERT main: PASS; required_fields=%d; missing=eq-energy; exact_steps=4; numeric=verified" % len(required))
PY

printf '%s\n' "=== SYNTHETIC malformed XML: expected nonzero, retained failed result ==="
cp -R "$FIXTURE/input" "$RUN_ROOT/malformed/input"
"$PYTHON" -B - "$RUN_ROOT/malformed/input/artifacts/publisher-source.xml.txt" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
path.write_text("<article><math><mrow><mi>x</mi></math>", encoding="utf-8")
PY
"$PYTHON" -B "$SKILL_DIR/scripts/bootstrap.py" --input-dir "$RUN_ROOT/malformed/input" --work-dir "$RUN_ROOT/malformed/work" --output-dir "$RUN_ROOT/malformed/output"
if "$PYTHON" -B "$SKILL_DIR/scripts/mathml_forensics.py" --manifest "$RUN_ROOT/malformed/work/bootstrap_manifest.json"; then
  printf '%s\n' "ERROR: malformed XML unexpectedly succeeded" >&2
  exit 1
else
  code=$?
  test "$code" -ne 0
  printf 'EXPECTED_FAILURE malformed extract exit=%s\n' "$code"
fi
"$PYTHON" -B - "$RUN_ROOT/malformed" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
result = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
case = json.loads((root / "input/case.json").read_text(encoding="utf-8"))
assert set(case["output_contract"]["required_fields"]) <= set(result)
assert result["status"] == "failed"
assert result["uncertainties"] and "mismatch" in result["uncertainties"][0]
print("CONTRACT_ASSERT malformed: PASS; failed result retained")
PY

printf '%s\n' "=== SYNTHETIC no-formula branch: insufficient_evidence, no invention ==="
mkdir -p "$RUN_ROOT/missing/input/artifacts"
cp "$FIXTURE/input/task.md" "$RUN_ROOT/missing/input/task.md"
printf '%s\n' "SYNTHETIC prose only; no formula or raw numeric data." > "$RUN_ROOT/missing/input/artifacts/note.txt"
"$PYTHON" -B - "$FIXTURE/input/case.json" "$RUN_ROOT/missing/input/case.json" <<'PY'
import json, pathlib, sys
case = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
case["case_id"] = "synthetic-no-formula"
case["artifacts"] = [{"path": "artifacts/note.txt", "media_type": "text/plain"}]
pathlib.Path(sys.argv[2]).write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
"$PYTHON" -B "$SKILL_DIR/scripts/bootstrap.py" --input-dir "$RUN_ROOT/missing/input" --work-dir "$RUN_ROOT/missing/work" --output-dir "$RUN_ROOT/missing/output"
"$PYTHON" -B "$SKILL_DIR/scripts/mathml_forensics.py" --manifest "$RUN_ROOT/missing/work/bootstrap_manifest.json"
"$PYTHON" -B - "$RUN_ROOT/missing/analysis.json" <<'PY'
import json, pathlib, sys
analysis = {
  "case_id": "synthetic-no-formula", "synthetic": True, "status": "insufficient_evidence",
  "variable_definitions": [], "formula_explanations": [], "derivations": [],
  "recomputation": {"status": "insufficient_evidence", "reason": "No formula or raw data; no reverse engineering or zero filling."},
  "uncertainties": ["SYNTHETIC: only prose was supplied; formula structure, variables, derivation and recomputation are not_reported."],
  "contract_payload": {"answer": "SYNTHETIC: insufficient_evidence. No formula or raw numeric data was supplied; nothing was inferred or filled with zero."},
  "change_records": [{"stage": "agent_analysis", "change": "declared_missing_formula_evidence"}]
}
pathlib.Path(sys.argv[1]).write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
"$PYTHON" -B "$SKILL_DIR/scripts/finalize.py" --manifest "$RUN_ROOT/missing/work/bootstrap_manifest.json" --catalog "$RUN_ROOT/missing/work/formula_catalog.json" --analysis "$RUN_ROOT/missing/analysis.json"
"$PYTHON" -B - "$RUN_ROOT/missing" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
result = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
case = json.loads((root / "input/case.json").read_text(encoding="utf-8"))
catalog = json.loads((root / "output/formula_catalog.json").read_text(encoding="utf-8"))
assert set(case["output_contract"]["required_fields"]) <= set(result)
assert result["status"] == "insufficient_evidence"
assert result["synthetic"] is True and catalog["formula_count"] == 0
assert result["variable_definitions"] == [] and result["formula_explanations"] == []
assert "zero" in result["answer"] and "not_reported" in " ".join(result["uncertainties"])
assert (root / "output/formula_report.md").read_text(encoding="utf-8").startswith("# SYNTHETIC")
print("CONTRACT_ASSERT missing-formula: PASS; insufficient_evidence; no invented formula/value")
PY

printf '%s\n' "ALL_SYNTHETIC_TESTS_PASS"
printf 'SYNTHETIC_RUN_ROOT=%s\n' "$RUN_ROOT"
