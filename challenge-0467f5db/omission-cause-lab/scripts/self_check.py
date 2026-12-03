#!/usr/bin/env python3
"""Executable regression checks; standard library only, offline."""
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts" / "counterfactual_audit.py"
EXAMPLE_INPUT = SKILL / "examples" / "input"
EXPECTED = {
    "result.json", "coverage_report.md", "omission_attributions.json",
    "repair_trials.json", "repair_evaluation.json", "query_evidence.csv",
}


def read_json_array(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, list), path
    return value


def invoke(input_dir, root, expected):
    work, output = root / "work", root / "output"
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(input_dir), "--work", str(work), "--output", str(output)], check=False)
    assert proc.returncode == expected, (proc.returncode, expected, input_dir)
    assert {p.name for p in output.iterdir()} == EXPECTED
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    expected_status = {0: "complete", 2: "partial", 3: "fatal"}[expected]
    assert result["status"] == expected_status, (result["status"], expected_status, input_dir)
    assert result["exit_code"] == expected, (result["exit_code"], expected, input_dir)
    return result, output, work


def synthetic_check(root):
    result, output, work = invoke(EXAMPLE_INPUT, root, 0)
    assert result["example_notice"] == "合成示例，非正式案例结果"
    assert result["status"] == "complete" and result["exit_code"] == 0
    assert result["output_contract"]["properties"]["status"]["type"] == "string"
    assert result["baseline_coverage"]["reference_count"] == 8
    assert result["baseline_coverage"]["covered_count"] == 1
    assert result["baseline_coverage"]["coverage_rate"] == 0.125
    evaluation = json.loads((output / "repair_evaluation.json").read_text(encoding="utf-8"))
    assert evaluation["after"]["coverage_rate"] == 0.875
    assert evaluation["residual_omissions"] == ["R04"]
    assert evaluation["accepted_probe_count"] >= 1 and evaluation["rejected_probe_count"] >= 1
    assert evaluation["unique_repaired_reference_count"] == 6
    omissions = read_json_array(output / "omission_attributions.json")
    assert len(omissions) == 7
    assert all(len(x["query_attributions"]) == 8 for x in omissions)
    causes = {c["label"] for x in omissions for a in x["query_attributions"] for c in a["causes"]}
    assert {"record_identity_anomaly", "source_absent", "time_window", "field_scope", "terminology", "result_truncation", "unknown"} <= causes
    r01 = next(x for x in omissions if x["reference_id"] == "R01")
    expected_primary = {"R01": ("Q01", "time_window"), "R02": ("Q02", "field_scope"),
                        "R03": ("Q03", "terminology"), "R04": ("Q04", "source_absent"),
                        "R05": ("Q05", "result_truncation"), "R06": ("Q06", "unknown"),
                        "R07": ("Q07", "record_identity_anomaly")}
    for rid, (qid, label) in expected_primary.items():
        item = next(x for x in omissions if x["reference_id"] == rid)
        attr = next(a for a in item["query_attributions"] if a["query_id"] == qid)
        assert attr["primary_cause"] == label, (rid, qid, attr["primary_cause"])
        assert item["locator"]["source_file"] and item["locator"]["json_path"]
    assert "R07" in result["baseline_coverage"]["omitted_reference_ids"]
    assert next(a for a in r01["query_attributions"] if a["query_id"] == "Q01")["evidence_strength"] == "observed"
    r06 = next(x for x in omissions if x["reference_id"] == "R06")
    assert next(a for a in r06["query_attributions"] if a["query_id"] == "Q06")["primary_cause"] == "unknown"
    trials = read_json_array(output / "repair_trials.json")
    assert all(x["validation_scope"] == "organizer_local_snapshot" and not x["live_remote_retrieval"] for x in trials)
    assert any(x["accepted"] and x["matched_local_record_ids"] for x in trials)
    assert any(x["accepted"] and x["probe_type"] == "expanded_fields" and x["target_ref"]["reference_id"] == "R02" for x in trials)
    assert any(x["accepted"] and x["probe_type"] == "expanded_time_window" and x["target_ref"]["reference_id"] == "R01" for x in trials)
    assert any(x["rejected"] and x["inconclusive"] and x["target_ref"]["reference_id"] == "R04" for x in trials)
    assert any(x["rejected"] for x in trials)
    assert all(x.get("example_notice") == result["example_notice"] for x in omissions + trials)
    with (output / "query_evidence.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 56 and all(x["example_notice"] == result["example_notice"] for x in rows)
    manifest = json.loads((work / "input_snapshot_manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["canonical_references"] == 8
    assert manifest["counts"]["raw_reference_records"] == 8
    print("PASS synthetic: complete/0, baseline 1/8, local after 7/8, seven cause labels, accepted+rejected probes")


def no_snapshot_csv_jsonl_check(root):
    inputs = root / "inputs"
    (inputs / "nested").mkdir(parents=True)
    (inputs / "references.csv").write_text(
        "record_type,reference_id,doi,title,authors,year,abstract\n"
        "known_reference,R1,10.5555/synthetic.nosnapshot,Synthetic no snapshot alpha,Synthetic Author,2019,Synthetic alpha abstract\n",
        encoding="utf-8")
    (inputs / "nested" / "queries.jsonl").write_text(json.dumps({
        "query_id": "Q1", "source": "Crossref", "query_string": "alpha", "hits": [],
        "returned_count": 0, "total_results": 0
    }) + "\n", encoding="utf-8")
    (inputs / "contract.json").write_text(json.dumps({
        "case_id": "synthetic-no-snapshot",
        "output_contract": {"required_fields": ["case_id", "status", "exit_code", "baseline_coverage", "omissions", "sources", "uncertainty", "change_log"]}
    }), encoding="utf-8")
    result, output, _ = invoke(inputs, root / "run", 2)
    assert result["status"] == "partial" and result["exit_code"] == 2
    assert result["baseline_coverage"]["coverage_rate"] == 0.0
    for name in result["output_contract"]["required_fields"]:
        assert name in result and result[name] is not None
    omission = read_json_array(output / "omission_attributions.json")[0]
    causes = {c["label"] for a in omission["query_attributions"] for c in a["causes"]}
    assert "source_absent" not in causes
    assert causes == {"unknown"}
    assert json.loads((output / "repair_evaluation.json").read_text(encoding="utf-8"))["repair_unvalidated"] is True
    print("PASS recursive CSV+JSONL/no snapshot: no source_absent, baseline retained, partial/2")


def time_and_contract_check(root):
    base = {
        "case_id": "synthetic-window-contract",
        "known_reference_set": [{"reference_id": "R1", "doi": "10.5555/synthetic.window", "title": "Synthetic alpha window", "publication_date": "2018-01-01", "abstract": "alpha"}],
        "query_observations": [{"query_id": "Q1", "source": "Crossref", "query_string": "after:2020-01-01 alpha", "hits": [], "returned_count": 0, "total_results": 0}],
        "source_snapshots": [{"snapshot_id": "local", "source": "Crossref", "records": [{"local_record_id": "L1", "reference_id": "R1", "doi": "10.5555/synthetic.window", "title": "Synthetic alpha window", "publication_date": "2018-01-01", "abstract": "alpha"}]}],
    }
    contracts = [
        ({"properties": {"case_id": {}, "status": {}, "exit_code": {}, "baseline_coverage": {}}, "required": ["case_id", "status", "exit_code", "baseline_coverage"]}, 0, []),
        (["case_id", "status", "exit_code", "baseline_coverage"], 0, []),
        ({"case_id": "string", "coverage_rate": "number", "status": "string", "exit_code": "integer"}, 0, []),
        ({"fields": [{"name": "case_id"}, {"name": "coverage_rate"}, {"name": "unmapped_custom", "required": True}], "required_fields": ["status", "exit_code"]}, 2, ["unmapped_custom"]),
    ]
    for index, (contract, expected, null_fields) in enumerate(contracts):
        case = dict(base)
        case["output_contract"] = contract
        inputs = root / ("input_%d" % index)
        inputs.mkdir(parents=True)
        (inputs / "material.json").write_text(json.dumps(case), encoding="utf-8")
        result, output, _ = invoke(inputs, root / ("run_%d" % index), expected)
        omission = read_json_array(output / "omission_attributions.json")[0]
        attr = omission["query_attributions"][0]
        assert attr["primary_cause"] == "time_window" and attr["evidence_strength"] == "observed"
        specs = []
        if isinstance(contract, list):
            specs = contract
        elif "properties" in contract:
            specs = list(contract["properties"])
        elif "fields" in contract:
            specs = [x["name"] for x in contract["fields"]] + contract["required_fields"]
        else:
            specs = list(contract)
        for name in set(specs):
            assert name in result
            if name in null_fields:
                assert result[name] is None
            else:
                assert result[name] is not None
    print("PASS date-window exclusion and string status/numeric exit_code across contract forms")


def missing_reference_set_check(root):
    inputs = root / "inputs"
    inputs.mkdir(parents=True)
    (inputs / "material.json").write_text(json.dumps({
        "case_id": "synthetic-missing-reference-set",
        "query_observations": [],
        "output_contract": {"required_fields": ["case_id", "status", "exit_code", "baseline_coverage", "uncertainty"]},
    }), encoding="utf-8")
    result, _, _ = invoke(inputs, root / "run", 2)
    assert result["status"] == "partial" and result["exit_code"] == 2
    assert result["baseline_coverage"]["reference_count"] == 0
    assert result["baseline_coverage"]["coverage_rate"] is None
    assert any(x["kind"] == "reference_set_missing" for x in result["uncertainty"])
    assert not any(x["kind"].startswith("fatal") for x in result["uncertainty"])
    print("PASS missing explicit reference set: material absence remains partial/2, not fatal/3")


def identity_conflict_check(root):
    inputs = root / "inputs"
    inputs.mkdir(parents=True)
    case = {
        "case_id": "synthetic-shared-doi-title-conflict",
        "known_reference_set": [
            {"reference_id": "R1", "doi": "10.5555/synthetic.conflict", "title": "Synthetic title alpha", "year": 2022},
            {"reference_id": "R2", "doi": "10.5555/synthetic.conflict", "title": "Synthetic title beta", "year": 2022},
        ],
        "query_observations": [{"query_id": "Q1", "source": "Crossref", "query_string": "synthetic",
                                "hits": [{"doi": "10.5555/synthetic.conflict", "title": "Synthetic title alpha"}],
                                "returned_count": 1, "total_results": 1}],
        "source_snapshots": [{"snapshot_id": "local", "source": "Crossref", "records": [
            {"local_record_id": "L1", "reference_id": "R1", "doi": "10.5555/synthetic.conflict", "title": "Synthetic title alpha", "year": 2022}
        ]}],
        "output_contract": {"required_fields": ["case_id", "status", "exit_code", "baseline_coverage", "candidates", "uncertainty"]},
    }
    (inputs / "case.json").write_text(json.dumps(case), encoding="utf-8")
    result, output, work = invoke(inputs, root / "run", 2)
    assert result["status"] == "partial" and result["exit_code"] == 2
    coverage = result["baseline_coverage"]
    assert coverage["reference_count"] == 1 and coverage["covered_count"] == 0
    assert coverage["coverage_rate"] == 0.0 and coverage["omitted_reference_ids"] == ["R1"]
    canonical = result["known_reference_set"][0]
    conflict = next(x for x in canonical["identity_conflicts"] if x["kind"] == "shared_strong_identifier_with_inconsistent_titles")
    assert len(conflict["constituent_locators"]) == 2
    assert {x["normalized_title"] for x in conflict["constituent_titles"]} == {"synthetic title alpha", "synthetic title beta"}
    candidate = result["candidates"][0]
    assert candidate["matched_reference_ids"] == [] and candidate["identity_conflict_reference_ids"] == ["R1"]
    assert candidate["identity_review_only"] is True
    omissions = read_json_array(output / "omission_attributions.json")
    assert len(omissions) == 1 and omissions[0]["identity_review_required"] is True
    evaluation = json.loads((output / "repair_evaluation.json").read_text(encoding="utf-8"))
    assert evaluation["after"]["covered_count"] == 0 and evaluation["accepted_probe_count"] == 0
    assert evaluation["unique_repaired_reference_count"] == 0
    trials = read_json_array(output / "repair_trials.json")
    assert trials and all(x["rejected"] and not x["matched_local_record_ids"] for x in trials)
    manifest = json.loads((work / "input_snapshot_manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["raw_reference_records"] == 2 and manifest["counts"]["canonical_references"] == 1
    print("PASS shared DOI/different titles: conflict disclosed, strict hits blocked, coverage stays 0, partial/2")


def pdf_registration_check(root):
    inputs = root / "inputs"
    inputs.mkdir(parents=True)
    case = {
        "case_id": "synthetic-pdf-provenance",
        "known_reference_set": [{"reference_id": "R1", "doi": "10.5555/synthetic.pdf", "title": "Synthetic alpha", "year": 2022, "abstract": "alpha"}],
        "query_observations": [{"query_id": "Q1", "source": "Crossref", "query_string": "alpha", "hits": [], "returned_count": 0, "total_results": 0}],
        "source_snapshots": [{"snapshot_id": "local", "source": "Crossref", "records": [
            {"local_record_id": "L1", "reference_id": "R1", "doi": "10.5555/synthetic.pdf", "title": "Synthetic alpha", "year": 2022, "abstract": "alpha"}
        ]}],
    }
    pdf_bytes = b"%PDF-1.4\n% synthetic registration-only input\n"
    task_text = "Synthetic task notes; not structured evidence.\n"
    (inputs / "case.json").write_text(json.dumps(case), encoding="utf-8")
    (inputs / "attachment.pdf").write_bytes(pdf_bytes)
    (inputs / "task.md").write_text(task_text, encoding="utf-8")
    result, _, work = invoke(inputs, root / "run", 0)
    assert result["status"] == "complete" and result["exit_code"] == 0
    pdf = next(x for x in result["sources"] if x["path"] == "attachment.pdf")
    assert pdf["format"] == "pdf" and pdf["parse_status"] == "not_parsed"
    assert pdf["bytes"] == len(pdf_bytes) and pdf["sha256"] == hashlib.sha256(pdf_bytes).hexdigest()
    task = next(x for x in result["sources"] if x["path"] == "task.md")
    assert task["sha256"] == hashlib.sha256(task_text.encode("utf-8")).hexdigest()
    assert any(x["kind"] == "pdf_full_text_not_read" and "未读取 PDF 全文" in x["message"] for x in result["uncertainty"])
    manifest = json.loads((work / "input_snapshot_manifest.json").read_text(encoding="utf-8"))
    assert {x["path"] for x in manifest["input_files"]} == {"case.json", "attachment.pdf", "task.md"}
    assert result["candidates"] == []
    print("PASS PDF/task registration: hashes and not_parsed provenance, PDF uncertainty, ordinary case complete/0")


def early_checkpoint_check(root):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("counterfactual_audit_self_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    work, output = root / "work", root / "output"
    work.mkdir(parents=True)
    output.mkdir(parents=True)
    documents, errors = module.load_documents(EXAMPLE_INPUT)
    case_id, contract, notice = module.identify_case(documents)
    module.write_early_outputs(work, output, case_id, contract, notice, documents, errors)
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["exit_code"] == 2
    assert result["output_contract"] == contract and result["case_id"] == case_id
    assert result["baseline_coverage"] is None
    assert any("尚未完成" in x["message"] for x in result["uncertainty"])
    assert {p.name for p in output.iterdir()} == EXPECTED
    assert read_json_array(output / "omission_attributions.json") == []
    assert read_json_array(output / "repair_trials.json") == []
    early_eval = json.loads((output / "repair_evaluation.json").read_text(encoding="utf-8"))
    assert early_eval["processing_incomplete"] is True
    manifest = json.loads((work / "input_snapshot_manifest.json").read_text(encoding="utf-8"))
    assert manifest["early_checkpoint"] is True and manifest["counts"]["canonical_references"] is None
    exit_code = module.run(str(EXAMPLE_INPUT), str(work), str(output))
    final = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert exit_code == 0 and final["status"] == "complete" and final["exit_code"] == 0
    assert final["baseline_coverage"]["covered_count"] == 1
    print("PASS early checkpoint: contract-shaped partial/2 files precede extraction and complete/0 overwrites them")


def fatal_handler_check(root):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("counterfactual_audit_fatal_self_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def synthetic_uncaught_exception(*args, **kwargs):
        raise RuntimeError("synthetic uncaught runtime exception for fatal handler check")

    module.run = synthetic_uncaught_exception
    work, output = root / "work", root / "output"
    with contextlib.redirect_stderr(io.StringIO()):
        exit_code = module.main(["--input", str(EXAMPLE_INPUT), "--work", str(work), "--output", str(output)])
    assert exit_code == 3
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "fatal" and result["exit_code"] == 3
    assert result["output_contract"]["properties"]["status"]["type"] == "string"
    assert result["uncertainty"][0]["kind"] == "fatal_runtime_error"
    assert result["baseline_coverage"] is None and result["omissions"] is None
    assert {p.name for p in output.iterdir()} == EXPECTED
    manifest = json.loads((work / "input_snapshot_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "fatal" and manifest["exit_code"] == 3
    print("PASS fatal handler: synthetic uncaught exception maps to fatal/3 and string contract status")


def main():
    with tempfile.TemporaryDirectory(prefix=".self_check_", dir=str(SKILL)) as temp:
        root = Path(temp)
        synthetic_check(root / "synthetic")
        no_snapshot_csv_jsonl_check(root / "no_snapshot")
        time_and_contract_check(root / "contracts")
        missing_reference_set_check(root / "missing_references")
        identity_conflict_check(root / "identity_conflict")
        pdf_registration_check(root / "pdf_registration")
        early_checkpoint_check(root / "early_checkpoint")
        fatal_handler_check(root / "fatal_handler")
    print("SELF_CHECK_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
