#!/usr/bin/env python3
"""End-to-end assertions for the synthetic search-quality example."""
import csv
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "audit_search.py"
CASE = ROOT / "examples" / "case.json"


def invoke(case, output, work):
    return subprocess.run(["python3", str(SCRIPT), "--case", str(case), "--output", str(output), "--work", str(work), "--relative-paths"], text=True, capture_output=True)


def main():
    with tempfile.TemporaryDirectory(prefix="quality-selftest-") as temporary:
        temp = Path(temporary)
        completed = invoke(CASE, temp / "out", temp / "work")
        assert completed.returncode == 0, completed.stderr
        result_path = temp / "out" / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        assert result["case_id"] == "synthetic-quality-001"
        assert result["status"] == "partial"
        assert result["counts"]["include"] == 2, result["counts"]
        assert result["counts"]["exclude"] == 1, result["counts"]
        assert result["counts"]["review"] == 1, result["counts"]
        assert result["counts"]["exact_duplicate_candidates"] == 1, result["counts"]
        assert result["counts"]["known_items_found"] == 0
        assert result["quality_comparison"]["status"] == "not_estimated"
        memberships = {item["baseline_membership"] for item in result["incremental_results"]}
        assert memberships == {"seen_in_previous", "not_in_previous"}
        assert any("timeout" in item for item in result["omissions"])
        assert any("Known-item probe" in item for item in result["omissions"])
        with (temp / "out" / "screening.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 5
        assert all(row["rationale"] for row in rows)
        before = result_path.read_bytes()
        repeated = invoke(CASE, temp / "out", temp / "work")
        assert repeated.returncode == 0, repeated.stderr
        assert result_path.read_bytes() == before, "Repeated audit must be byte-identical."
        missing_case = json.loads(CASE.read_text(encoding="utf-8"))
        missing_case["search_runs"] = ["not-present.json"]
        missing_path = temp / "missing_case.json"
        missing_path.write_text(json.dumps(missing_case), encoding="utf-8")
        failed = invoke(missing_path, temp / "missing_out", temp / "missing_work")
        assert failed.returncode == 0, failed.stderr
        missing_result = json.loads((temp / "missing_out" / "result.json").read_text(encoding="utf-8"))
        assert missing_result["status"] == "partial"
        assert missing_result["counts"]["raw_candidates"] == 0
        assert any("Unreadable" in item for item in missing_result["uncertainty"])
        empty_case = json.loads(CASE.read_text(encoding="utf-8"))
        empty_case["search_runs"] = []
        empty_path = temp / "empty_case.json"
        empty_path.write_text(json.dumps(empty_case), encoding="utf-8")
        rejected = invoke(empty_path, temp / "empty_out", temp / "empty_work")
        assert rejected.returncode != 0
        scaffold = json.loads((temp / "empty_out" / "result.json").read_text(encoding="utf-8"))
        assert all(field in scaffold for field in empty_case["output_contract"]["required"])
        assert scaffold["status"] == "partial"
    print("PASS: screening rationale, exact duplicate workload, probes, omissions, partial failure, and deterministic rerun")


if __name__ == "__main__":
    main()
