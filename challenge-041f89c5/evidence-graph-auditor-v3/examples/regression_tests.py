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

direct_properties_case = {
    "case_id": "synthetic-direct-properties",
    "output_contract": {
        "title": "Paper title",
        "properties": {"research_product": "Synthesis"},
    },
}
direct_properties_path = OUT / "direct_properties_case.json"
direct_properties_skeleton = OUT / "direct_properties_skeleton.json"
save(direct_properties_path, direct_properties_case)
invoke("direct_properties_field_is_not_schema_wrapper", [
    "init-result", "--case", str(direct_properties_path), "--out", str(direct_properties_skeleton),
], report=direct_properties_skeleton, predicate=lambda result: (
    None if all(key in result for key in ("title", "properties"))
    else (_ for _ in ()).throw(AssertionError("direct title/properties fields were dropped"))))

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

planned_top = copy.deepcopy(good)
planned_top["search"]["mode"] = "prospective"
planned_top["search"]["entries"][0].update({"status": "planned", "hits_observed": None})
planned_top["search"]["executed_at"] = "2026-01-01"
planned_top["search"]["screening_results"] = []
audit("planned_top_level_result_pollution", planned_top, 1, lambda report: (
    None if any("prospective" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("top-level planned pollution was not identified"))))

missing_protocol = copy.deepcopy(good)
missing_protocol["search"].pop("protocol_id", None)
audit("missing_protocol_identity", missing_protocol, 1, lambda report: (
    None if any("protocol_id" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing protocol_id was not identified"))))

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

missing_comparisons = copy.deepcopy(good)
missing_comparisons.pop("comparisons", None)
audit("missing_nearest_comparisons", missing_comparisons, 1, lambda report: (
    None if any("comparison" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing comparisons were not identified"))))

missing_dimension = copy.deepcopy(good)
missing_dimension["comparisons"][0].pop("units", None)
audit("missing_comparison_dimension", missing_dimension, 1, lambda report: (
    None if any("units" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing comparison dimension was not identified"))))

wrong_comparison_passage = copy.deepcopy(good)
wrong_comparison_passage["comparisons"][0]["nearest_passage_id"] = "P-A1"
audit("comparison_passage_source_mismatch", wrong_comparison_passage, 1, lambda report: (
    None if any("nearest_passage" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("wrong comparison passage was not identified"))))

unknown_claim_comparison = copy.deepcopy(good)
unknown_claim_comparison["claims"][3]["comparison_id"] = "N404"
audit("unknown_novelty_comparison_link", unknown_claim_comparison, 1, lambda report: (
    None if any("comparison" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("unknown novelty comparison was not identified"))))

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


def bound_check(name, result_value, ledger_value=good, audit_value=None,
                expected=1, error_text=None):
    result_path = OUT / f"{name}_result.json"
    ledger_path = OUT / f"{name}_ledger.json"
    audit_path = OUT / f"{name}_audit.json"
    save(result_path, result_value)
    save(ledger_path, ledger_value)
    save(audit_path, load(good_report) if audit_value is None else audit_value)
    invoke(name, [
        "check-result", "--case", str(IN / "case.json"), "--result", str(result_path),
        "--audit", str(audit_path), "--ledger", str(ledger_path),
        "--out", str(OUT / f"{name}_validation.json"),
    ], expected, OUT / f"{name}_validation.json", lambda report: (
        None if error_text is None or any(error_text in error for error in report.get("errors", []))
        else (_ for _ in ()).throw(AssertionError(f"expected error containing {error_text!r}"))))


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

bad_report = audit("known_failed", load(IN / "evidence_bad.json"), 1, lambda report: (
    None if (any("substring" in error for error in report.get("errors", []))
             and any("lacks a verified supports" in error for error in report.get("errors", [])))
    else (_ for _ in ()).throw(AssertionError("bad example did not reach quote/support checks"))))
invoke("success_cannot_use_failed_audit", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(IN / "result_draft.json"),
    "--audit", str(bad_report), "--ledger", str(IN / "evidence.json"),
    "--out", str(OUT / "failed_audit_result.json"),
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
    "--audit", str(good_report), "--ledger", str(IN / "evidence.json"), "--out", str(OUT / "unknown_refs_validation.json"),
], 1, OUT / "unknown_refs_validation.json", lambda report: (
    None if any("unknown" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("unknown graph references were accepted"))))

unknown_nearest = copy.deepcopy(result)
unknown_nearest["novelty_assessment"]["nearest_source_id"] = "S404"
unknown_nearest_path = OUT / "unknown_nearest.json"
save(unknown_nearest_path, unknown_nearest)
invoke("unknown_nearest_source_reference", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(unknown_nearest_path),
    "--audit", str(good_report), "--ledger", str(IN / "evidence.json"), "--out", str(OUT / "unknown_nearest_validation.json"),
], 1, OUT / "unknown_nearest_validation.json", lambda report: (
    None if any("S404" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("unknown nearest source was accepted"))))

missing_case_audit = copy.deepcopy(load(good_report))
missing_case_audit.pop("case_id", None)
missing_case_audit_path = OUT / "missing_case_audit.json"
save(missing_case_audit_path, missing_case_audit)
invoke("audit_requires_matching_case_id", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(IN / "result_draft.json"),
    "--audit", str(missing_case_audit_path), "--ledger", str(IN / "evidence.json"),
    "--out", str(OUT / "missing_case_validation.json"),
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
    "--audit", str(good_report), "--ledger", str(IN / "evidence.json"), "--out", str(OUT / "incomplete_decisions_validation.json"),
], 1, OUT / "incomplete_decisions_validation.json", lambda report: (
    None if any("decision" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("missing delivered decision claims were accepted"))))

stale_ledger = copy.deepcopy(good)
stale_ledger["question"]["outcome"] = "A different outcome after the audit"
bound_check("stale_ledger_cannot_reuse_audit", result, stale_ledger, error_text="ledger")

wrong_hash = copy.deepcopy(result)
wrong_hash["evidence_sha256"] = "0" * 64
bound_check("result_ledger_hash_mismatch", wrong_hash, error_text="evidence_sha256")

missing_official_question = copy.deepcopy(result)
missing_official_question["research_product"].pop("question_definition", None)
bound_check("official_question_missing", missing_official_question, error_text="question_definition")

mismatched_official_question = copy.deepcopy(result)
mismatched_official_question["research_product"]["question_definition"]["comparator"] = "Different comparator"
bound_check("official_question_mismatch", mismatched_official_question, error_text="question_definition")

missing_official_search = copy.deepcopy(result)
missing_official_search["research_product"].pop("search_coverage", None)
bound_check("official_search_coverage_missing", missing_official_search, error_text="search_coverage")

mismatched_official_search = copy.deepcopy(result)
mismatched_official_search["research_product"]["search_coverage"]["protocol_id"] = "SP-OTHER"
bound_check("official_search_coverage_mismatch", mismatched_official_search, error_text="search_coverage")

missing_official_comparison = copy.deepcopy(result)
missing_official_comparison["novelty_assessment"].pop("comparison", None)
missing_official_comparison["novelty_assessment"].pop("comparison_id", None)
missing_official_comparison["evidence_matrix"][3].pop("comparison_id", None)
bound_check("official_comparison_missing", missing_official_comparison, error_text="comparison")

mismatched_official_comparison = copy.deepcopy(result)
mismatched_official_comparison["novelty_assessment"]["comparison"]["units"] = "Changed units"
bound_check("official_comparison_mismatch", mismatched_official_comparison, error_text="comparison")

unknown_result_comparison = copy.deepcopy(result)
unknown_result_comparison["novelty_assessment"]["comparison_id"] = "N404"
bound_check("unknown_result_comparison_reference", unknown_result_comparison, error_text="N404")

mismatched_novelty_status = copy.deepcopy(result)
mismatched_novelty_status["novelty_assessment"]["novelty_status"] = "residual_difference_in_scope"
bound_check("result_novelty_status_mismatch", mismatched_novelty_status, error_text="novelty_status")

conflicting_status_copies = copy.deepcopy(result)
conflicting_status_copies["novelty_assessment"]["novelty_status"] = "residual_difference_in_scope"
conflicting_status_copies["research_product"]["status_index"] = [
    {"claim_id": "C4", "novelty_status": "covered_in_scope"}
]
bound_check("correct_index_cannot_hide_wrong_novelty_status", conflicting_status_copies,
            error_text="novelty_status")

conflicting_comparison_copies = copy.deepcopy(result)
correct_comparison = copy.deepcopy(conflicting_comparison_copies["novelty_assessment"]["comparison"])
conflicting_comparison_copies["research_product"]["comparison_index"] = [correct_comparison]
conflicting_comparison_copies["novelty_assessment"]["comparison"]["units"] = "Changed units"
bound_check("correct_index_cannot_hide_wrong_comparison", conflicting_comparison_copies,
            error_text="comparison")

conflicting_question_copies = copy.deepcopy(result)
conflicting_question_copies["research_product"]["question_definition"]["outcome"] = "Wrong outcome"
conflicting_question_copies["research_product"]["question_index"] = [
    copy.deepcopy(result["research_product"]["question_definition"])
]
bound_check("correct_index_cannot_hide_wrong_question", conflicting_question_copies,
            error_text="question_definition")

conflicting_search_copies = copy.deepcopy(result)
conflicting_search_copies["research_product"]["search_coverage"]["protocol_id"] = "SP-WRONG"
conflicting_search_copies["research_product"]["search_index"] = [
    copy.deepcopy(result["research_product"]["search_coverage"])
]
bound_check("correct_index_cannot_hide_wrong_search", conflicting_search_copies,
            error_text="search_coverage")

boolean_ledger = copy.deepcopy(good)
boolean_ledger["search"]["entries"][0]["hits_observed"] = 1
boolean_report = audit("integer_hits_for_boolean_equality", boolean_ledger)
boolean_result = copy.deepcopy(result)
boolean_result["research_product"]["search_coverage"]["entries"][0]["hits_observed"] = True
boolean_result["evidence_sha256"] = load(boolean_report)["ledger_sha256"]
bound_check("json_boolean_is_not_integer", boolean_result, boolean_ledger,
            load(boolean_report), error_text="search_coverage")

unknown_novelty_ledger = copy.deepcopy(good)
unknown_novelty_ledger["claims"][3].update({
    "kind": "unknown", "reason": "Nearest-work scope remains unresolved",
    "novelty_status": "unresolved",
})
unknown_novelty_report = audit("unknown_novelty_is_partial", unknown_novelty_ledger,
                               predicate=lambda report: (
    None if report.get("status") == "partial"
    else (_ for _ in ()).throw(AssertionError("unknown novelty was not partial"))))
unknown_novelty_result = copy.deepcopy(result)
unknown_novelty_result["status"] = "partial"
unknown_novelty_result["novelty_assessment"]["novelty_status"] = "unresolved"
unknown_novelty_result["evidence_sha256"] = load(unknown_novelty_report)["ledger_sha256"]
bound_check("unknown_novelty_status_delivered", unknown_novelty_result, unknown_novelty_ledger,
            load(unknown_novelty_report), expected=0)
unknown_novelty_missing = copy.deepcopy(unknown_novelty_result)
unknown_novelty_missing["novelty_assessment"].pop("novelty_status", None)
bound_check("unknown_novelty_status_required", unknown_novelty_missing, unknown_novelty_ledger,
            load(unknown_novelty_report), error_text="novelty_status")

ledger_only_result = copy.deepcopy(result)
ledger_only_result["evidence_sha256"] = "0" * 64
ledger_only_path = OUT / "ledger_only_result.json"
save(ledger_only_path, ledger_only_result)
invoke("ledger_alone_is_not_a_cross_check", [
    "check-result", "--case", str(IN / "case.json"), "--result", str(ledger_only_path),
    "--ledger", str(IN / "evidence.json"), "--out", str(OUT / "ledger_only_validation.json"),
], 1, OUT / "ledger_only_validation.json", lambda report: (
    None if any("--audit" in error for error in report.get("errors", []))
    else (_ for _ in ()).throw(AssertionError("ledger-only invocation was accepted"))))

# A valid final result must pass with the valid audit, then reproduce byte for byte.
for suffix in ("a", "b"):
    invoke(f"valid_result_{suffix}", [
        "check-result", "--case", str(IN / "case.json"), "--result", str(IN / "result_draft.json"),
        "--audit", str(good_report), "--ledger", str(IN / "evidence.json"), "--out", str(OUT / f"valid_result_{suffix}.json"),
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
