#!/usr/bin/env python3
"""Execute the pipeline on synthetic success/partial/failure cases and save text outputs."""

import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXAMPLES_DIR = Path(__file__).resolve().parent
SKILL_DIR = EXAMPLES_DIR.parent
PIPELINE = SKILL_DIR / "scripts" / "provenance_pipeline.py"
GENERATOR = EXAMPLES_DIR / "make_synthetic.py"
EXAMPLE_OUTPUT = EXAMPLES_DIR / "example_output"


def execute(arguments, expected_codes):
    completed = subprocess.run(arguments, text=True, capture_output=True)
    if completed.returncode not in expected_codes:
        raise AssertionError(
            "Command failed unexpectedly (%s): %s\nstdout:\n%s\nstderr:\n%s" % (
                completed.returncode, " ".join(str(value) for value in arguments),
                completed.stdout, completed.stderr,
            )
        )
    return completed


def generate(root):
    execute([sys.executable, str(GENERATOR), "--output-dir", str(root)], {0})
    return root / "input"


def run_pipeline(input_dir, root, name, expected_codes):
    work = root / (name + "_work")
    output = root / (name + "_output")
    execute([
        sys.executable, str(PIPELINE), "--input-dir", str(input_dir),
        "--work-dir", str(work), "--output-dir", str(output),
    ], expected_codes)
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert (work / "run_state.json").is_file(), "work checkpoint missing"
    return result, output


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_success(result, output, input_dir):
    assert result["case_id"] == "synthetic-provenance-001"
    assert result["status"] == "complete", result
    required = json.loads((input_dir / "case.json").read_text(encoding="utf-8"))["output_contract"]["required_fields"]
    assert all(field in result for field in required)
    assert len(result["sources"]) == 2
    assert all(item["sha256"] and len(item["sha256"]) == 64 for item in result["sources"])
    csv_source = next(item for item in result["sources"] if item["path"].endswith("measurements.csv"))
    assert csv_source["sha256"] == sha256(input_dir / "measurements.csv")
    sqlite_source = next(item for item in result["sources"] if item["path"].endswith("measurements.sqlite"))
    assert sqlite_source["sha256"] == sha256(input_dir / "measurements.sqlite"), "read-only access must not mutate DB"
    table = next(item for item in sqlite_source["schema"] if item["name"] == "measurements")
    assert next(column for column in table["columns"] if column["name"] == "value")["declared_type"] == "TEXT"

    primary = next(item for item in result["datasets"] if item["is_primary"])
    assert primary["raw_row_count"] == 6
    assert primary["analyzed_row_count"] == 6, "duplicates must be retained by default"
    duplicates = result["cleaning"]["exact_duplicates"]
    assert duplicates["group_count"] == 1 and duplicates["extra_rows"] == 1
    assert duplicates["removed_row_count"] == 0 and duplicates["policy"] == "retained"
    fields = {item["field"]: item for item in result["descriptive"]["fields"]}
    assert fields["value"]["missing_count"] == 1
    assert fields["value"]["outlier_count"] == 1
    assert fields["value"]["unit"] == "mm"
    assert fields["height"]["unit"] is None and fields["height"]["unit_status"] == "undocumented"
    assert result["reconciliations"][0]["status"] == "match"
    assert result["hypothesis_test"]["status"] == "not_applicable"
    assert result["effect_size"]["status"] == "not_applicable"
    assert result["confidence_interval"]["status"] == "not_applicable"
    assert result["change_records"] and result["reproducibility"]["deterministic"] is True
    assert len(result["reproducibility"]["pipeline_sha256"]) == 64

    with (output / "cleaned.csv").open(encoding="utf-8", newline="") as handle:
        cleaned = list(csv.reader(handle))
    assert len(cleaned) == 7
    assert cleaned[0][-3:] == ["__source_row__", "__exact_duplicate__", "__outlier_fields__"]
    assert cleaned[3][2] == "", "missing value must remain blank, not zero"
    assert cleaned[5][-2] == "true", "extra duplicate must be flagged"
    assert "value" in cleaned[6][-1], "outlier must be flagged, not deleted"
    svg = (output / "quality.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert "missing fraction" in svg and "outliers" in svg
    report = (output / "report.md").read_text(encoding="utf-8")
    assert "上游数据溯源" in report and "match" in report and "不执行统计检验" in report
    for artifact in ("sources.jsonl", "quality.jsonl", "changes.jsonl"):
        lines = (output / artifact).read_text(encoding="utf-8").splitlines()
        assert lines and all(isinstance(json.loads(line), dict) for line in lines)


def validate_partial_and_failure(temp_root):
    partial_root = temp_root / "partial_case"
    partial_input = generate(partial_root)
    (partial_input / "measurements.sqlite").write_text("deliberately malformed SQLite", encoding="utf-8")
    partial_case_path = partial_input / "case.json"
    partial_case = json.loads(partial_case_path.read_text(encoding="utf-8"))
    partial_case["constraints"].pop("remove_exact_duplicates")
    partial_case["constraints"]["duplicate_policy"] = "drop_beyond_first"
    external_contract = partial_case.pop("output_contract")
    external_contract["required_fields"].append("future_unmapped_field")
    (partial_input / "output_contract.json").write_text(
        json.dumps(external_contract, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial_case_path.write_text(json.dumps(partial_case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial, _ = run_pipeline(partial_input, partial_root, "partial", {0})
    assert partial["status"] == "partial"
    assert any(item["code"] == "source_read_failed" for item in partial["exceptions"])
    assert partial["future_unmapped_field"] is None
    assert any("future_unmapped_field" in item for item in partial["limitations"])
    primary = next(item for item in partial["datasets"] if item["is_primary"])
    assert primary["analyzed_row_count"] == 5, "explicit policy should remove only extra duplicate"
    assert primary["cleaning"]["exact_duplicates"]["removed_row_count"] == 1

    failure_root = temp_root / "failure_case"
    failure_input = failure_root / "input"
    failure_input.mkdir(parents=True)
    (failure_input / "case.json").write_text(json.dumps({
        "case_id": "synthetic-no-data", "sources": [], "output_contract": {"required_fields": ["descriptive"]}
    }), encoding="utf-8")
    (failure_input / "task.md").write_text("合成失败示例：没有数据来源。\n", encoding="utf-8")
    failed, failure_output = run_pipeline(failure_input, failure_root, "failure", {2})
    assert failed["status"] == "failed" and "descriptive" in failed
    assert any(item["code"] == "no_supported_sources" for item in failed["exceptions"])
    assert (failure_output / "quality.svg").read_text(encoding="utf-8").startswith("<svg")


def copy_example_outputs(output, input_dir):
    EXAMPLE_OUTPUT.mkdir(parents=True, exist_ok=True)
    for name in (
        "result.json", "report.md", "quality.svg", "cleaned.csv", "cleaned_002_measurements.csv",
        "sources.jsonl", "quality.jsonl", "changes.jsonl",
    ):
        shutil.copyfile(output / name, EXAMPLE_OUTPUT / name)
    shutil.copyfile(input_dir / "case.json", EXAMPLE_OUTPUT / "case.json")
    shutil.copyfile(input_dir / "task.md", EXAMPLE_OUTPUT / "task.md")
    shutil.copyfile(input_dir / "measurements.csv", EXAMPLE_OUTPUT / "synthetic_measurements.csv")
    # Deliberately do not copy the runtime SQLite binary into the skill bundle.


def main():
    with tempfile.TemporaryDirectory(prefix="data-provenance-audit-") as temporary:
        temp_root = Path(temporary)
        success_root = temp_root / "success_case"
        success_input = generate(success_root)
        success, success_output = run_pipeline(success_input, success_root, "success", {0})
        validate_success(success, success_output, success_input)
        validate_partial_and_failure(temp_root)
        copy_example_outputs(success_output, success_input)
    print("PASS: complete, partial (malformed DB + unknown contract), failed (no sources)")
    print("PASS: hashes, raw/cleaned counts, duplicate policy, missing/outliers, TEXT reconciliation, SVG/report/ledgers")
    print("Text example outputs: %s" % EXAMPLE_OUTPUT)


if __name__ == "__main__":
    main()
