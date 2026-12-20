#!/usr/bin/env python3
"""Synthetic end-to-end regressions for the evidence audit and result contract."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
IN = ROOT / "examples" / "input"
OUT = ROOT / "examples" / "output" / "regression"
SCRIPT = ROOT / "scripts" / "evidence_audit.py"
if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)

records = []


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def invoke(name, arguments, expected=0, report=None, predicate=None):
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), *arguments],
        text=True, capture_output=True, check=False,
    )
    errors = []
    if completed.returncode != expected:
        errors.append(f"exit={completed.returncode}, expected={expected}")
    payload = None
    if report is not None:
        try:
            payload = load(report)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"structured report unavailable: {exc}")
    if predicate is not None and payload is not None:
        try:
            predicate(payload)
        except AssertionError as exc:
            errors.append(str(exc))
    records.append({
        "name": name,
        "ok": not errors,
        "exit_code": completed.returncode,
        "errors": errors,
        "stderr": completed.stderr.strip() if errors else "",
    })


def audit(name, ledger, expected=0, predicate=None):
    ledger_path = OUT / f"{name}.json"
    report_path = OUT / f"{name}_audit" / "audit.json"
    save(ledger_path, ledger)
    invoke(name, [
        "audit", "--ledger", str(ledger_path), "--material-root", str(IN),
        "--case", str(IN / "case.json"), "--out", str(report_path.parent),
    ], expected, report_path, predicate)
    return report_path


good = load(IN / "evidence.json")
good_report = audit("valid", good, predicate=lambda report: (
    None if report.get("status") == "success" else (_ for _ in ()).throw(
        AssertionError(f"valid ledger status={report.get('status')}"))))

# A direct field map may legitimately use names that are annotations in JSON Schema.
contract_case = {
    "case_id": "synthetic-contract-collision",
    "output_contract": {
        "title": "Paper title", "description": "Summary",
        "type": "Review type", "research_product": "Synthesis",
    },
}
contract_path = OUT / "contract_case.json"
skeleton_path = OUT / "contract_skeleton.json"
save(contract_path, contract_case)
invoke("direct_contract_annotations_are_fields", [
    "init-result", "--case", str(contract_path), "--out", str(skeleton_path),
], report=skeleton_path, predicate=lambda result: (
    None if all(key in result for key in contract_case["output_contract"])
    else (_ for _ in ()).throw(AssertionError("direct contract fields were dropped"))))

schema_case = {
    "case_id": "synthetic-schema-metadata",
    "output_contract": {
        "$id": "urn:synthetic:case", "type": "object", "minProperties": 2,
        "properties": {
            "research_product": {"type": "object"},
            "evidence_matrix": {"type": "array"},
        },
        "required": ["research_product"],
    },
}
schema_path = OUT / "schema_case.json"
schema_skeleton = OUT / "schema_skeleton.json"
save(schema_path, schema_case)
invoke("schema_metadata_preserves_all_properties", [
    "init-result", "--case", str(schema_path), "--out", str(schema_skeleton),
], report=schema_skeleton, predicate=lambda result: (
    None if all(key in result for key in ("research_product", "evidence_matrix"))
    else (_ for _ in ()).throw(AssertionError("schema properties were dropped"))))

planned = copy.deepcopy(good)
planned["search"] = {
    "mode": "prospective",
    "entries": [{
        "source": "Synthetic database", "status": "planned", "query": "Method M",
        "hits_observed": 0, "executed_at": "2026-01-01",
        "result_summary": "No work exists",
    }],
}
audit("planned_search_result_pollution", planned, 1, lambda report: (
    None if any("planned" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("planned pollution was not identified"))))

planned_aliases = copy.deepcopy(good)
planned_aliases["search"]["mode"] = "prospective"
planned_aliases["search"]["entries"][0].update({
    "status": "planned", "hits_observed": None,
    "date_executed": "2026-01-01", "zero_results": True,
    "records_retrieved": 0, "retrieved_titles": ["Synthetic record"],
})
audit("planned_search_alias_pollution", planned_aliases, 1, lambda report: (
    None if any("planned" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("aliased planned pollution was not identified"))))

missing_question = copy.deepcopy(good)
missing_question.pop("question", None)
audit("missing_question_definition", missing_question, 1, lambda report: (
    None if any("question" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing question was not identified"))))

missing_decisions = copy.deepcopy(good)
for claim in missing_decisions["claims"]:
    claim.pop("decision_areas", None)
audit("missing_decision_coverage", missing_decisions, 1, lambda report: (
    None if any("decision" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing decision coverage was not identified"))))

empty = copy.deepcopy(good)
empty.update({"sources": [], "passages": [], "claims": []})
audit("empty_graph_is_not_success", empty, 1, lambda report: (
    None if report.get("status") == "failed" and report.get("errors")
    else (_ for _ in ()).throw(AssertionError("empty graph did not fail"))))

blank_locator = copy.deepcopy(good)
blank_locator["passages"][0]["locator"] = {"page": None}
audit("empty_locator_is_rejected", blank_locator, 1, lambda report: (
    None if any("locator" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("empty locator was not identified"))))

malformed = copy.deepcopy(good)
malformed["search"]["mode"] = []
audit("malformed_search_mode", malformed, 1, lambda report: (
    None if report.get("status") == "failed" and report.get("errors")
    else (_ for _ in ()).throw(AssertionError("malformed search mode lacked structured errors"))))

for field, value in (("kind", []),):
    malformed = copy.deepcopy(good)
    malformed["claims"][0][field] = value
    audit("malformed_claim_kind", malformed, 1, lambda report: (
        None if report.get("status") == "failed" and report.get("errors")
        else (_ for _ in ()).throw(AssertionError("malformed kind lacked structured errors"))))
malformed = copy.deepcopy(good)
malformed["claims"][0]["evidence"][0]["role"] = []
audit("malformed_evidence_role", malformed, 1, lambda report: (
    None if report.get("status") == "failed" and report.get("errors")
    else (_ for _ in ()).throw(AssertionError("malformed role lacked structured errors"))))

result = load(IN / "result_draft.json")
malformed_result = copy.deepcopy(result)
malformed_result["status"] = []
malformed_result_path = OUT / "malformed_result.json"
malformed_result_report = OUT / "malformed_result_validation.json"
save(malformed_result_path, malformed_result)
invoke("malformed_result_status", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(malformed_result_path),
    "--out", str(malformed_result_report),
], 1, malformed_result_report, lambda report: (
    None if report.get("errors")
    else (_ for _ in ()).throw(AssertionError("malformed status lacked structured errors"))))

bad_report = audit("known_failed", load(IN / "evidence_bad.json"), 1)
invoke("success_cannot_use_failed_audit", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(IN / "result_draft.json"),
    "--audit", str(bad_report), "--out", str(OUT / "failed_audit_result.json"),
], 1, OUT / "failed_audit_result.json", lambda report: (
    None if any("audit" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("failed audit did not block success"))))

unknown_refs = copy.deepcopy(result)
unknown_refs["evidence_matrix"] = [{
    "claim_id": "C404", "passage_id": "P404", "source_id": "S404",
}]
unknown_refs_path = OUT / "unknown_refs.json"
save(unknown_refs_path, unknown_refs)
invoke("unknown_result_graph_references", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(unknown_refs_path),
    "--audit", str(good_report), "--out", str(OUT / "unknown_refs_validation.json"),
], 1, OUT / "unknown_refs_validation.json", lambda report: (
    None if any("unknown" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("unknown graph references were accepted"))))

unknown_nearest = copy.deepcopy(result)
unknown_nearest["novelty_assessment"]["nearest_source_id"] = "S404"
unknown_nearest_path = OUT / "unknown_nearest.json"
save(unknown_nearest_path, unknown_nearest)
invoke("unknown_nearest_source_reference", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(unknown_nearest_path),
    "--audit", str(good_report), "--out", str(OUT / "unknown_nearest_validation.json"),
], 1, OUT / "unknown_nearest_validation.json", lambda report: (
    None if any("S404" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("unknown nearest source was accepted"))))

missing_case_audit = copy.deepcopy(load(good_report))
missing_case_audit.pop("case_id", None)
missing_case_audit_path = OUT / "missing_case_audit.json"
save(missing_case_audit_path, missing_case_audit)
invoke("audit_requires_matching_case_id", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(IN / "result_draft.json"),
    "--audit", str(missing_case_audit_path), "--out", str(OUT / "missing_case_validation.json"),
], 1, OUT / "missing_case_validation.json", lambda report: (
    None if any("case_id" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("audit without case_id was accepted"))))

incomplete = copy.deepcopy(result)
incomplete["evidence_matrix"] = [row for row in incomplete["evidence_matrix"]
                                  if row.get("claim_id") == "C1"]
incomplete["research_product"] = {"conflicts": [{"claim_id": "C1"}]}
incomplete["novelty_assessment"] = "Novelty text without its audited claim link."
incomplete["feasibility"] = "Feasibility text without its audited claim link."
incomplete_path = OUT / "incomplete_decisions.json"
save(incomplete_path, incomplete)
invoke("decision_claims_must_reach_result", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(incomplete_path),
    "--audit", str(good_report), "--out", str(OUT / "incomplete_decisions_validation.json"),
], 1, OUT / "incomplete_decisions_validation.json", lambda report: (
    None if any("decision" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing delivered decision claims were accepted"))))

# A valid final result must pass with the valid audit, then reproduce byte for byte.
for suffix in ("a", "b"):
    invoke(f"valid_result_{suffix}", [
        "check-result", "--case", str(IN / "case.json"), "--result", str(IN / "result_draft.json"),
        "--audit", str(good_report), "--out", str(OUT / f"valid_result_{suffix}.json"),
    ], 0, OUT / f"valid_result_{suffix}.json", lambda report: (
        None if report.get("ok") is True
        else (_ for _ in ()).throw(AssertionError("valid result/audit pair was rejected"))))

det_a = audit("deterministic_a", good)
det_b = audit("deterministic_b", good)
for filename in ("audit.json", "audit.md"):
    same = (det_a.parent / filename).read_bytes() == (det_b.parent / filename).read_bytes()
    records.append({"name": f"deterministic_{filename}", "ok": same,
                    "exit_code": 0, "errors": [] if same else ["outputs differ"], "stderr": ""})
result_outputs = [OUT / "valid_result_a.json", OUT / "valid_result_b.json"]
if not all(path.is_file() for path in result_outputs):
    records.append({"name": "deterministic_result_validation", "ok": False,
                    "exit_code": 0, "errors": ["validation output missing"], "stderr": ""})
elif result_outputs[0].read_bytes() != result_outputs[1].read_bytes():
    records.append({"name": "deterministic_result_validation", "ok": False,
                    "exit_code": 0, "errors": ["outputs differ"], "stderr": ""})
else:
    records.append({"name": "deterministic_result_validation", "ok": True,
                    "exit_code": 0, "errors": [], "stderr": ""})

failures = [record["name"] for record in records if not record["ok"]]
summary = {"example_kind": "synthetic", "ok": not failures,
           "checks": len(records), "failures": failures, "results": records}
save(OUT / "summary.json", summary)
# Keep the reusable bundle small; all intermediate fixtures were executed above.
for path in OUT.iterdir():
    if path.name == "summary.json":
        continue
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
for record in records:
    print(("PASS" if record["ok"] else "FAIL") + " " + record["name"] +
          (": " + "; ".join(record["errors"]) if record["errors"] else ""))
print(json.dumps({"ok": not failures, "checks": len(records), "failures": failures}, ensure_ascii=False))
sys.exit(1 if failures else 0)
