#!/usr/bin/env python3
"""Run both synthetic end-to-end tests without third-party packages."""
import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def invoke(name, expected_code):
    case = Path("examples") / name / "case.json"
    task = Path("examples") / name / "task.md"
    work = Path("examples") / name / "work"
    output = Path("examples") / name / "output"
    command = [
        sys.executable,
        "scripts/run_case.py",
        "--case",
        str(case),
        "--task",
        str(task),
        "--record",
        str(Path("examples") / name / "runtime_record.json"),
        "--work",
        str(work),
        "--output",
        str(output),
    ]
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        command,
        cwd=str(ROOT),
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != expected_code:
        raise AssertionError(
            "%s exit=%s expected=%s\nstdout=%s\nstderr=%s"
            % (name, completed.returncode, expected_code, completed.stdout, completed.stderr)
        )
    result_path = ROOT / output / "result.json"
    work_path = ROOT / work / "work_record.json"
    result = load(result_path)
    work_record = load(work_path)
    case_data = load(ROOT / case)
    for field in case_data["output_contract"]["properties"]:
        assert field in result, "%s missing contract field %s" % (name, field)
    assert result["case_id"] == case_data["case_id"]
    assert result["example_type"] == "合成示例"
    assert work_record["example_type"] == "合成示例"
    assert work_record["last_stage"] == "final_validated"
    assert len(list((ROOT / work / "checkpoints").glob("*.json"))) >= 5
    print("%s: exit=%d status=%s result=%s" % (name, completed.returncode, result["status"], output / "result.json"))
    return result, work_record


def main():
    success, success_work = invoke("synthetic_success", 0)
    assert success["status"] == "ok" and success["ok"] is True
    assert success["contract_validation"]["valid"] is True
    assert success["missing_fields"] == []
    assert all(item["status"] == "pass" for item in success["quality_gates"])
    coverage = {row["coverage_id"]: row["status"] for row in success["coverage_matrix"]["obligations"]}
    assert coverage == {"COV001": "covered", "COV002": "covered"}
    assert success["queries"][1]["status"] == "empty"
    assert success_work["status"] == "ok"

    partial, partial_work = invoke("synthetic_partial", 2)
    assert partial["status"] == "partial"
    assert partial["required_review"] == ""
    assert "$.required_review" in partial["missing_fields"]
    assert "input:materials" in partial["missing_fields"]
    assert partial["contract_validation"]["valid"] is True
    failed_gates = {item["gate_id"] for item in partial["quality_gates"] if item["status"] == "fail"}
    assert {"G2", "G3", "G6", "G7", "G8"}.issubset(failed_gates)
    g8 = next(item for item in partial["quality_gates"] if item["gate_id"] == "G8")
    assert any("$.required_review" in finding for finding in g8["findings"])
    partial_coverage = {row["coverage_id"]: row["status"] for row in partial["coverage_matrix"]["obligations"]}
    assert partial_coverage["COV102"] == "uncovered"
    assert partial_coverage["COV103"] == "uncovered"
    assert any("Q102" in item and "rate_limited" in item for item in partial["limitations"])
    assert any("材料" in item for item in partial["limitations"])
    assert partial_work["status"] == "partial"
    print("PASS: ok/partial、严格契约字段、覆盖矩阵、缺失字段说明及检查点均已验证。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("FAIL: %s: %s" % (type(exc).__name__, str(exc)), file=sys.stderr)
        sys.exit(1)
