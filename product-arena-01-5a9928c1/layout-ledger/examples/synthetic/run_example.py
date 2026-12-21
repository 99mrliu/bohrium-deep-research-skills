#!/usr/bin/env python3
"""Execute and verify the COMPLETELY SYNTHETIC layout-ledger example.

The script writes an honest partial result before extraction, exercises complete,
missing, duplicate, out-of-order, and tampered JSON-array sheets, and leaves only
text artifacts under examples/synthetic/output. Temporary negative-test artifacts
are removed by TemporaryDirectory, and the empty parent work directory is removed.
"""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

SKILL_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_REL = Path("examples/synthetic")
OUTPUT_REL = EXAMPLE_REL / "output"
WORK_REL = EXAMPLE_REL / "work"
CASE_REL = EXAMPLE_REL / "case.json"
INPUT_REL = EXAMPLE_REL / "two_column.xhtml"
MAP_REL = EXAMPLE_REL / "translation_map.json"
SCRIPTS = SKILL_ROOT / "scripts"
REQUIRED_UNIT_FIELDS = {
    "unit_id", "page", "bbox", "column", "kind", "source", "source_sha256",
    "translation", "status", "locator", "rationale", "notes",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_sheet(path: Path, rows: List[Dict[str, Any]]) -> None:
    write_json(path, rows)


def read_sheet(path: Path) -> List[Dict[str, Any]]:
    value = read_json(path)
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise TypeError("Translation sheet must be a standard JSON array of objects")
    return value


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_command(arguments: List[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(arguments, cwd=SKILL_ROOT, capture_output=True, text=True, check=False)
    if completed.stdout.strip():
        print(completed.stdout.strip())
    if completed.stderr.strip():
        print(completed.stderr.strip(), file=sys.stderr)
    if completed.returncode != expected:
        raise RuntimeError(f"Command returned {completed.returncode}, expected {expected}: {' '.join(arguments)}")
    return completed


def python_script(name: str, arguments: List[str], expected: int = 0) -> None:
    run_command([sys.executable, str(SCRIPTS / name), *arguments], expected=expected)


def main() -> int:
    output = SKILL_ROOT / OUTPUT_REL
    work = SKILL_ROOT / WORK_REL
    output.mkdir(parents=True, exist_ok=True)
    # Remove obsolete line-oriented sheets left by pre-1.1 example runs.
    for stale in output.glob("*.jsonl"):
        if stale.is_file():
            stale.unlink()
    work.mkdir(parents=True, exist_ok=True)
    case = read_json(SKILL_ROOT / CASE_REL)
    contract = case["output_contract"]
    if not isinstance(contract, dict):
        raise TypeError("The synthetic output_contract must be an object")
    case_id = case["case_id"]

    # Deep-copy every contract key, including unknown extension keys. Do not
    # reconstruct a fixed result schema and do not invent a case identifier.
    result = copy.deepcopy(contract)
    result.update({
        "case_id": case_id,
        "status": "partial",
        "summary": "Synthetic run started; extraction and translation audit are not yet complete.",
        "primary_result": {},
        "artifacts": {},
        "sources": [{"path": str(INPUT_REL), "role": "synthetic source XHTML"}],
        "uncertainties": ["Extraction and coverage audit have not finished."],
        "warnings": [],
        "change_records": [{"sequence": 0, "action": "early partial result written before extraction"}],
    })
    write_json(output / "result.json", result)

    python_script("extract_layout.py", [
        "--input", str(INPUT_REL), "--outdir", str(OUTPUT_REL), "--work", str(WORK_REL),
    ])
    ledger_path = output / "layout_units.json"
    sheet_path = output / "translation_sheet.json"
    ledger_hash_after_extract = digest(ledger_path)
    ledger = read_json(ledger_path)
    rows = read_sheet(sheet_path)
    translation_map = read_json(SKILL_ROOT / MAP_REL)
    mapping = {entry["source"]: entry for entry in translation_map["entries"]}
    if len(mapping) != len(translation_map["entries"]):
        raise ValueError("Duplicate source keys in synthetic translation mapping")

    for row in rows:
        mapped = mapping.get(row["source"])
        if mapped is None:
            raise ValueError(f"No synthetic translation supplied for {row['unit_id']}: {row['source']}")
        row["translation"] = mapped["translation"]
        row["status"] = "translated"
        row["rationale"] = mapped["rationale"]
        row["notes"] = row["notes"] + mapped["notes"]
    write_sheet(sheet_path, rows)

    python_script("audit_coverage.py", [
        "--ledger", str(OUTPUT_REL / "layout_units.json"),
        "--sheet", str(OUTPUT_REL / "translation_sheet.json"),
        "--outdir", str(OUTPUT_REL),
    ])
    coverage = read_json(output / "coverage_report.json")
    intake = read_json(output / "intake_report.json")
    if coverage["status"] != "complete" or coverage["coverage_ratio"] != 1.0:
        raise AssertionError("The fully translated synthetic example did not pass coverage audit")
    if digest(ledger_path) != ledger_hash_after_extract:
        raise AssertionError("Audit or translation changed the immutable source ledger")
    if ledger.get("schema_version") != "1.1" or intake.get("schema_version") != "1.1" or coverage.get("schema_version") != "1.1":
        raise AssertionError("Generated artifacts do not all use schema version 1.1")
    if coverage["ledger_file_sha256"] != ledger_hash_after_extract or coverage["sheet_file_sha256"] != digest(sheet_path):
        raise AssertionError("Coverage report file hashes do not match the audited ledger and sheet")
    if ledger["document_sha256"] != digest(SKILL_ROOT / INPUT_REL) or intake["document_sha256"] != ledger["document_sha256"]:
        raise AssertionError("Document hashes do not match the synthetic source bytes")

    units = ledger["units"]
    if len(units) != 14:
        raise AssertionError(f"Expected 14 synthetic blocks, found {len(units)}")
    if not all(REQUIRED_UNIT_FIELDS <= set(unit) for unit in units):
        raise AssertionError("A synthetic unit lacks a required provenance/translation field")
    if any(hashlib.sha256(unit["source"].encode("utf-8")).hexdigest() != unit["source_sha256"] for unit in units):
        raise AssertionError("A source SHA-256 does not match its source")
    page_candidates = [c for c in intake["continuation_candidates"] if c["boundary"] == "page"]
    if len(page_candidates) != 1 or page_candidates[0]["auto_merged"]:
        raise AssertionError("Expected exactly one unmerged cross-page continuation candidate")
    if len(intake["duplicate_groups"]) != 1:
        raise AssertionError("Expected the repeated synthetic running header to be flagged once")
    kinds = {unit["kind"] for unit in units}
    required_kinds = {"title", "caption", "formula", "table_caption", "table_header", "reference"}
    if not required_kinds <= kinds:
        raise AssertionError(f"Synthetic kind coverage missing: {sorted(required_kinds - kinds)}")

    negative_results: Dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="checks-", dir=work) as temporary:
        temp = Path(temporary)
        missing_sheet = temp / "missing.json"
        write_sheet(missing_sheet, rows[:-1])
        python_script("audit_coverage.py", ["--ledger", str(ledger_path), "--sheet", str(missing_sheet), "--outdir", str(temp / "missing")])
        missing_coverage = read_json(temp / "missing" / "coverage_report.json")
        negative_results["missing_entry"] = missing_coverage["status"]
        if negative_results["missing_entry"] != "partial":
            raise AssertionError("Missing sheet entry was not honestly partial")
        if missing_coverage["counts"]["fully_translated"] != 13 or missing_coverage["coverage_ratio"] != 0.928571:
            raise AssertionError("Missing-entry negative test did not measure 13/14 coverage")

        duplicate_sheet = temp / "duplicate.json"
        write_sheet(duplicate_sheet, rows + [copy.deepcopy(rows[0])])
        python_script("audit_coverage.py", ["--ledger", str(ledger_path), "--sheet", str(duplicate_sheet), "--outdir", str(temp / "duplicate")], expected=2)
        negative_results["duplicate_entry"] = read_json(temp / "duplicate" / "coverage_report.json")["status"]

        reordered_sheet = temp / "reordered.json"
        write_sheet(reordered_sheet, list(reversed(rows)))
        python_script("audit_coverage.py", ["--ledger", str(ledger_path), "--sheet", str(reordered_sheet), "--outdir", str(temp / "reordered")], expected=2)
        negative_results["out_of_order"] = read_json(temp / "reordered" / "coverage_report.json")["status"]

        tampered_rows = copy.deepcopy(rows)
        tampered_rows[0]["source"] += " TAMPERED"
        tampered_sheet = temp / "tampered.json"
        write_sheet(tampered_sheet, tampered_rows)
        python_script("audit_coverage.py", ["--ledger", str(ledger_path), "--sheet", str(tampered_sheet), "--outdir", str(temp / "tampered")], expected=2)
        negative_results["source_tampering"] = read_json(temp / "tampered" / "coverage_report.json")["status"]
        if any(status != "invalid" for key, status in negative_results.items() if key != "missing_entry"):
            raise AssertionError("A duplicate/order/tamper negative test was not rejected")

    # TemporaryDirectory removed the negative-test child; remove the now-empty
    # fixed parent as well so a successful example leaves no work directory.
    work.rmdir()

    # Populate known values while retaining every original output_contract key.
    result = copy.deepcopy(contract)
    result.update({
        "case_id": case_id,
        "status": "complete",
        "summary": "COMPLETELY SYNTHETIC two-page/two-column example: all 14 ledger units translated and audited; no formal-case or platform performance claim.",
        "primary_result": {
            "unit_count": len(units),
            "fully_translated": coverage["counts"]["fully_translated"],
            "coverage_ratio": coverage["coverage_ratio"],
            "cross_page_candidates": page_candidates,
            "evidence_locators": [{"unit_id": unit["unit_id"], "source_sha256": unit["source_sha256"], "locator": unit["locator"]} for unit in units],
        },
        "artifacts": {
            "layout_ledger": str(OUTPUT_REL / "layout_units.json"),
            "translation_sheet": str(OUTPUT_REL / "translation_sheet.json"),
            "intake_report": str(OUTPUT_REL / "intake_report.json"),
            "bilingual": str(OUTPUT_REL / "bilingual.md"),
            "translation_zh": str(OUTPUT_REL / "translation_zh.md"),
            "coverage_report": str(OUTPUT_REL / "coverage_report.json"),
            "example_checks": str(OUTPUT_REL / "example_checks.json"),
        },
        "sources": [{
            "path": str(INPUT_REL),
            "document_sha256": ledger["document_sha256"],
            "ledger_file_sha256": ledger_hash_after_extract,
            "coordinate_origin": "synthetic pdftotext-style XHTML bbox attributes",
        }],
        "uncertainties": [
            "The single cross-page relationship remains a candidate for visual/human confirmation; no units were auto-merged.",
            "Synthetic XHTML verifies code behavior only and does not establish accuracy on official PDFs.",
        ],
        "warnings": [{"code": warning["code"], "message": warning["message"]} for warning in intake["warnings"]],
        "change_records": [
            {"sequence": 0, "action": "early partial result written before extraction"},
            {"sequence": 1, "action": "coordinate-first immutable ledger and blank sheet extracted"},
            {"sequence": 2, "action": "all synthetic translations and per-unit rationales applied in sheet only"},
            {"sequence": 3, "action": "bilingual outputs derived from ledger; complete and negative coverage audits executed"},
        ],
    })
    if set(result) != set(contract):
        raise AssertionError("Dynamic result keys differ from output_contract keys")
    if result["contract_extension"] != contract["contract_extension"]:
        raise AssertionError("The output_contract extension was not preserved")
    write_json(output / "result.json", result)

    checks = {
        "synthetic": True,
        "all_passed": True,
        "schema_version": "1.1",
        "translation_sheet_format": "standard_json_array",
        "unit_count": len(units),
        "coverage_status": coverage["status"],
        "coverage_ratio": coverage["coverage_ratio"],
        "page_count": intake["page_count"],
        "columns_by_page": intake["column_count_by_page"],
        "cross_page_candidate_count": len(page_candidates),
        "duplicate_group_count": len(intake["duplicate_groups"]),
        "required_unit_fields_present": True,
        "required_kinds_present": sorted(required_kinds),
        "source_and_document_hashes_verified": True,
        "audited_file_hashes_verified": True,
        "ledger_unchanged_by_translation_and_audit": True,
        "all_output_contract_fields_preserved": sorted(contract),
        "case_id_from_case_json": case_id,
        "negative_tests": negative_results,
        "missing_entry_negative_coverage": "13/14",
        "work_directory_removed": not work.exists(),
        "utf8_output_files": sorted({path.name for path in output.iterdir() if path.is_file()} | {"example_checks.json"}),
        "scope": "Only this completely synthetic fixture was measured; no platform gain or formal-case result is claimed.",
    }
    write_json(output / "example_checks.json", checks)

    expected_outputs = {
        "layout_units.json", "translation_sheet.json", "intake_report.json",
        "bilingual.md", "translation_zh.md", "coverage_report.json",
        "result.json", "example_checks.json",
    }
    actual_outputs = {path.name for path in output.iterdir() if path.is_file()}
    if actual_outputs != expected_outputs:
        raise AssertionError(f"Unexpected synthetic output set: {sorted(actual_outputs)}")
    if any(path.suffix == ".jsonl" for path in output.iterdir()):
        raise AssertionError("A legacy line-oriented sheet remains in synthetic output")
    for relative in result["artifacts"].values():
        if not (SKILL_ROOT / relative).is_file():
            raise AssertionError(f"Result artifact does not exist: {relative}")
    for path in output.iterdir():
        if path.is_file():
            path.read_bytes().decode("utf-8")
    if work.exists():
        raise AssertionError("Synthetic work directory was not removed")

    print(json.dumps({"synthetic_example": "PASS", "units": len(units), "coverage": coverage["status"], "negative_tests": negative_results}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        result_path = SKILL_ROOT / OUTPUT_REL / "result.json"
        if result_path.exists():
            result = read_json(result_path)
            result["status"] = "failed"
            result["summary"] = f"Synthetic example failed: {type(exc).__name__}: {exc}"
            result.setdefault("uncertainties", []).append("The failed synthetic run must be diagnosed before reuse.")
            write_json(result_path, result)
        raise
