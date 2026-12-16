#!/usr/bin/env python3
"""Assertions for the SYNTHETIC example; reads actual generated JSON outputs."""

import argparse
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    index = load(root / "work" / "native_index.json")
    search = load(root / "work" / "search.json")
    empty = load(root / "work" / "search_empty.json")
    valid_audit = load(root / "work" / "audit_valid.json")
    invalid_audit = load(root / "work" / "audit_invalid.json")
    no_evidence_audit = load(root / "work" / "audit_no_evidence.json")
    result = load(root / "output" / "result.json")
    invalid_result = load(root / "output" / "invalid_result.json")
    no_evidence_result = load(root / "output" / "no_evidence_result.json")

    assert index["case"]["case_id"] == "synthetic-80dd5ddc"
    paths = {item["path"] for item in index["inventory"]}
    assert "case.json" not in paths and "task.md" not in paths
    assert index["stats"]["regular_material_files"] == 8
    formats = {unit["format"] for unit in index["units"]}
    assert {"markdown", "text", "csv", "json", "jsonl", "docx", "xlsx"} <= formats
    assert any(item["type"] == "unsupported" and item["extraction_status"] == "skipped" for item in index["inventory"])
    assert all(len(item["sha256"]) == 64 for item in index["inventory"] if item["kind"] == "file")
    assert any(unit["locator"].get("pointer") == "/records/0/value" for unit in index["units"])
    assert any(unit["locator"].get("table") == 1 and unit["locator"].get("row") == 1 for unit in index["units"])
    assert any(unit["locator"].get("sheet") == "Synthetic" and unit["locator"].get("cell") == "B2" for unit in index["units"])

    assert search["status"] == "ok" and search["searches"][0]["results"]
    assert all(item["locator"] and item["evidence_id"] for item in search["searches"][0]["results"])
    assert empty["status"] == "empty" and empty["searches"][0]["results"] == []
    assert valid_audit["status"] == "pass"
    assert valid_audit["summary"]["valid_citations"] == 2
    assert valid_audit["semantic_entailment"]["checked"] is False
    assert invalid_audit["status"] == "fail"
    assert any(
        error["code"] == "quote_mismatch"
        for check in invalid_audit["citation_checks"]
        for error in check["errors"]
    )
    assert result["status"] == "complete"
    assert result["case_id"] == "synthetic-80dd5ddc"
    assert all(result.get(field) is not None for field in ("summary", "answers", "uncertainty"))
    assert result["verified_sources"] and all(item["locator"] for item in result["verified_sources"])
    assert no_evidence_audit["status"] == "pass"
    assert no_evidence_audit["summary"]["abstained_answers"] == 1
    assert no_evidence_result["status"] == "complete"
    assert no_evidence_result["answers"][0]["status"] == "no_evidence"
    assert no_evidence_result["answers"][0]["citations"] == []
    assert no_evidence_result["answers"][0]["evidence_gap"]["missing"]
    assert no_evidence_result["answers"][0]["evidence_gap"]["searched"]
    assert invalid_result["status"] == "partial"
    assert any(item["code"] == "citation_audit_failed" for item in invalid_result["finalization_issues"])
    print("check_example: all SYNTHETIC assertions passed; invalid citation was rejected as designed")


if __name__ == "__main__":
    main()
