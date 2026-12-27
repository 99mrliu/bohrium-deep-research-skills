#!/usr/bin/env python3
"""Execute and verify the COMPLETELY SYNTHETIC translation-final 2.1 example.

The naive baseline is a controlled mutation of this same synthetic translation,
not a foundational Agent, platform whiteboard, formal case, or performance claim.
All temporary audits and batches are removed after a successful run.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

SKILL_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_REL = Path("examples/synthetic")
OUTPUT_REL = EXAMPLE_REL / "output"
WORK_REL = EXAMPLE_REL / "work"
CASE_REL = EXAMPLE_REL / "case.json"
INPUT_REL = EXAMPLE_REL / "two_column.txt"
MAP_REL = EXAMPLE_REL / "translation_map.json"
GLOSSARY_REL = EXAMPLE_REL / "glossary.csv"
SCRIPTS = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from text_fidelity import split_sentences

REQUIRED_UNIT_FIELDS = {
    "unit_id", "page", "bbox", "column", "kind", "source", "source_sha256",
    "source_sentences", "translation", "status", "sentence_alignment", "locator", "rationale", "notes",
}
EXPECTED_OUTPUTS = {
    "layout_units.json", "translation_sheet.json", "intake_report.json",
    "bilingual.md", "translation_zh.md", "translation_clean.md", "coverage_report.json",
    "bilingual_aligned.md", "sentence_alignment.json", "fidelity_regression.json",
    "baseline_translation_sheet.json", "baseline_coverage_report.json", "comparison_report.json",
    "result.json", "example_checks.json",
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


def python_script(name: str, arguments: List[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
    return run_command([sys.executable, "-B", str(SCRIPTS / name), *arguments], expected=expected)


def audit(ledger: Path, sheet: Path, outdir: Path, glossary: bool = True, expected: int = 0) -> subprocess.CompletedProcess[str]:
    arguments = ["--ledger", str(ledger), "--sheet", str(sheet), "--outdir", str(outdir)]
    if glossary:
        arguments.extend(["--glossary", str(SKILL_ROOT / GLOSSARY_REL)])
    return python_script("audit_coverage.py", arguments, expected=expected)


def report_metrics(report: Dict[str, Any]) -> Dict[str, Any]:
    categories = Counter(item["category"] for item in report.get("preservation_errors", []))
    return {
        "status": report["status"],
        "fully_translated": report["counts"]["fully_translated"],
        "ledger_units": report["counts"]["ledger_units"],
        "coverage_ratio": report["coverage_ratio"],
        "coverage_text": f"{report['counts']['fully_translated']}/{report['counts']['ledger_units']}",
        "glossary_failed_checks": report["counts"]["glossary_errors"],
        "glossary_violations": report["counts"]["glossary_violations"],
        "anchor_errors": report["counts"]["preservation_errors"],
        "anchor_error_units": report["counts"]["preservation_error_units"],
        "anchor_errors_by_category": dict(sorted(categories.items())),
        "integrity_errors": len(report["integrity_errors"]),
    }


def one_row(rows: List[Dict[str, Any]], source_prefix: str) -> Dict[str, Any]:
    matches = [row for row in rows if row["source"].startswith(source_prefix)]
    if len(matches) != 1:
        raise AssertionError(f"Expected one row beginning {source_prefix!r}, found {len(matches)}")
    return matches[0]


def main() -> int:
    output = SKILL_ROOT / OUTPUT_REL
    work = SKILL_ROOT / WORK_REL
    output.mkdir(parents=True, exist_ok=True)
    # Clean only known obsolete generated files inside this synthetic output.
    for path in output.iterdir():
        if path.is_file() and path.suffix not in {".md", ".json"}:
            path.unlink()
    work.mkdir(parents=True, exist_ok=True)
    case = read_json(SKILL_ROOT / CASE_REL)
    contract = case["output_contract"]
    if not isinstance(contract, dict):
        raise TypeError("The synthetic output_contract must be an object")
    case_id = case["case_id"]

    result = copy.deepcopy(contract)
    result.update({
        "case_id": case_id, "status": "partial",
        "summary": "Synthetic run started; extraction, batch merge, terminology and anchor audits are not yet complete.",
        "primary_result": {}, "artifacts": {},
        "sources": [{"path": str(INPUT_REL), "role": "completely synthetic source XHTML"}],
        "uncertainties": ["Extraction and quality audits have not finished."], "warnings": [],
        "change_records": [{"sequence": 0, "action": "early partial result written before extraction"}],
    })
    write_json(output / "result.json", result)

    python_script("extract_layout.py", [
        "--input", str(INPUT_REL), "--outdir", str(OUTPUT_REL), "--work", str(WORK_REL),
    ])
    ledger_path = output / "layout_units.json"
    sheet_path = output / "translation_sheet.json"
    glossary_path = SKILL_ROOT / GLOSSARY_REL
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
        source_sentences = row.get("source_sentences") or [
            {"sentence_id": f"{row['unit_id']}:s{index:02d}", "text": text}
            for index, text in enumerate(split_sentences(row["source"]), start=1)
        ]
        target_sentences = split_sentences(mapped["translation"])
        source_ids = [item["sentence_id"] for item in source_sentences]
        target_indexes = list(range(1, len(target_sentences) + 1))
        if len(source_ids) == len(target_sentences):
            row["sentence_alignment"] = [
                {"source_sentence_ids": [source_id], "target_sentence_indexes": [target_index]}
                for source_id, target_index in zip(source_ids, target_indexes)
            ]
        elif len(target_sentences) == 1:
            row["sentence_alignment"] = [{
                "source_sentence_ids": source_ids, "target_sentence_indexes": target_indexes,
            }]
        elif len(source_ids) == 1:
            row["sentence_alignment"] = [{
                "source_sentence_ids": source_ids, "target_sentence_indexes": target_indexes,
            }]
        else:
            raise ValueError(
                f"Synthetic translation needs an explicit many-to-many sentence map for {row['unit_id']}"
            )
    write_sheet(sheet_path, rows)
    original_sheet_hash = digest(sheet_path)

    with tempfile.TemporaryDirectory(prefix="checks-", dir=work) as temporary:
        temp = Path(temporary)

        # Real split/merge roundtrip, four batches (4/4/4/2), with exact bytes.
        batch_dir = temp / "batches"
        python_script("batch_sheet.py", [
            "split", "--sheet", str(sheet_path), "--outdir", str(batch_dir), "--batch-size", "4",
        ])
        manifest = read_json(batch_dir / "manifest.json")
        if manifest["record_count"] != 14 or manifest["batch_count"] != 4:
            raise AssertionError("Synthetic split did not produce four batches over 14 units")
        merged_path = temp / "merged.json"
        python_script("batch_sheet.py", [
            "merge", "--sheet", str(sheet_path), "--manifest", str(batch_dir / "manifest.json"),
            "--output", str(merged_path),
        ])
        batch_byte_identical = merged_path.read_bytes() == sheet_path.read_bytes()
        if not batch_byte_identical:
            raise AssertionError("Unedited split/merge roundtrip was not byte-identical")

        batch_rejections: Dict[str, str] = {}
        for name in ("missing", "reordered", "tampered"):
            clone = temp / f"batch_{name}"
            shutil.copytree(batch_dir, clone)
            first_path = clone / "batch_001.json"
            target_path = clone / "batch_004.json" if name == "missing" else first_path
            changed = read_sheet(target_path)
            if name == "missing":
                changed.pop()
            elif name == "reordered":
                changed[0], changed[1] = changed[1], changed[0]
            else:
                changed[0]["source"] += " TAMPERED"
            write_sheet(target_path, changed)
            rejected_output = temp / f"batch_{name}_merged.json"
            completed = python_script("batch_sheet.py", [
                "merge", "--sheet", str(sheet_path), "--manifest", str(clone / "manifest.json"),
                "--output", str(rejected_output),
            ], expected=2)
            if rejected_output.exists():
                raise AssertionError(f"Batch {name} negative test wrote a merged output")
            batch_rejections[name] = "rejected_returncode_2"

        # Final audit uses the actual synthetic glossary and blocks on every QA class.
        audit(ledger_path, sheet_path, output)
        coverage = read_json(output / "coverage_report.json")
        if coverage["status"] != "complete" or coverage["coverage_ratio"] != 1.0:
            raise AssertionError("The fully translated synthetic example did not pass all audits")
        if coverage["counts"]["glossary_errors"] or coverage["counts"]["preservation_errors"]:
            raise AssertionError("Final synthetic glossary/anchor errors were not zero")
        if coverage["counts"]["sentence_alignment_errors"]:
            raise AssertionError("Final synthetic sentence alignment errors were not zero")
        if coverage["glossary"]["status"] != "pass" or coverage["qa_status"] != "pass":
            raise AssertionError("Final QA status is not pass")
        alignment_artifact = read_json(output / "sentence_alignment.json")
        if alignment_artifact["status"] != "pass" or not (output / "bilingual_aligned.md").is_file():
            raise AssertionError("Sentence-alignment artifacts were not generated correctly")

        regression = subprocess.run(
            [sys.executable, "-B", str(SKILL_ROOT / EXAMPLE_REL / "regression_translation_fidelity.py")],
            cwd=SKILL_ROOT, capture_output=True, text=True, check=False,
        )
        if regression.returncode != 0:
            raise RuntimeError(f"Fidelity regression failed: {regression.stdout}\n{regression.stderr}")
        fidelity_regression = json.loads(regression.stdout)
        if not fidelity_regression.get("all_passed"):
            raise AssertionError("Fidelity regression did not pass every synthetic case")
        write_json(output / "fidelity_regression.json", fidelity_regression)

        clean_text = (output / "translation_clean.md").read_text(encoding="utf-8")
        expected_clean = "\n\n".join(row["translation"].strip() for row in rows) + "\n"
        if clean_text != expected_clean:
            raise AssertionError("translation_clean.md is not exactly the ordered valid translations")
        for forbidden in ("source_sha256", "document_sha256", "rationale", "译法依据", "bbox=", "##"):
            if forbidden in clean_text:
                raise AssertionError(f"Clean translation leaked metadata: {forbidden}")

        # Naive synthetic baseline: exactly three controlled mutations on the
        # same final translation: omit one unit, use a forbidden header variant,
        # and delete one citation. It is NOT a baseline-Agent/platform result.
        baseline_rows = copy.deepcopy(rows)
        omitted = baseline_rows.pop()
        header = baseline_rows[0]
        if header["kind"] != "header":
            raise AssertionError("First synthetic row is no longer the running header")
        header["translation"] = header["translation"].replace("合成版面来源台账", "合成布局台账")
        citation_row = one_row(baseline_rows, "stable across")
        citation_row["translation"] = citation_row["translation"].replace("[1]", "").replace("  ", " ")
        baseline_sheet = output / "baseline_translation_sheet.json"
        write_sheet(baseline_sheet, baseline_rows)
        baseline_out = temp / "baseline_audit"
        audit(ledger_path, baseline_sheet, baseline_out)
        baseline_coverage = read_json(baseline_out / "coverage_report.json")
        if baseline_coverage["status"] != "partial":
            raise AssertionError("Naive synthetic baseline was not partial")
        baseline_metrics = report_metrics(baseline_coverage)
        final_metrics = report_metrics(coverage)
        if baseline_metrics["coverage_text"] != "13/14":
            raise AssertionError("Naive baseline coverage is not 13/14")
        if baseline_metrics["glossary_failed_checks"] != 1 or baseline_metrics["anchor_errors"] != 1:
            raise AssertionError("Naive baseline did not isolate one terminology check and one citation error")
        if baseline_metrics["anchor_errors_by_category"] != {"citation": 1}:
            raise AssertionError("Naive baseline anchor error is not exactly one citation difference")
        write_json(output / "baseline_coverage_report.json", baseline_coverage)
        comparison = {
            "schema_version": "2.1",
            "synthetic": True,
            "notice": "COMPLETELY SYNTHETIC controlled fixture comparison; not a formal case, foundational Agent, platform whiteboard, or platform-gain measurement.",
            "baseline_type": "naive_synthetic_baseline",
            "baseline_definition": "The same synthetic final sheet with one omitted unit, one forbidden glossary variant/missing locked target, and one removed citation marker.",
            "same_audit_and_glossary": True,
            "audit_script_sha256": digest(SCRIPTS / "audit_coverage.py"),
            "ledger_file_sha256": ledger_hash_after_extract,
            "glossary_file_sha256": digest(glossary_path),
            "controlled_mutations": [
                {"mutation": "omit_sheet_unit", "unit_id": omitted["unit_id"]},
                {"mutation": "forbidden_variant_and_missing_locked_target", "unit_id": header["unit_id"], "kind": header["kind"]},
                {"mutation": "remove_citation_marker", "unit_id": citation_row["unit_id"], "expected": "[1]", "actual": "absent"},
            ],
            "baseline": baseline_metrics,
            "final": final_metrics,
            "delta_final_minus_baseline": {
                "fully_translated": final_metrics["fully_translated"] - baseline_metrics["fully_translated"],
                "coverage_ratio": round(final_metrics["coverage_ratio"] - baseline_metrics["coverage_ratio"], 6),
                "glossary_failed_checks": final_metrics["glossary_failed_checks"] - baseline_metrics["glossary_failed_checks"],
                "glossary_violations": final_metrics["glossary_violations"] - baseline_metrics["glossary_violations"],
                "anchor_errors": final_metrics["anchor_errors"] - baseline_metrics["anchor_errors"],
            },
            "scope": "Only deterministic synthetic-code behavior is measured; no semantic-quality or official-score improvement is claimed.",
        }
        write_json(output / "comparison_report.json", comparison)

        negative_results: Dict[str, str] = {}
        missing_sheet = temp / "missing.json"
        write_sheet(missing_sheet, rows[:-1])
        audit(ledger_path, missing_sheet, temp / "missing")
        missing_coverage = read_json(temp / "missing" / "coverage_report.json")
        negative_results["missing_entry"] = missing_coverage["status"]
        if negative_results["missing_entry"] != "partial" or missing_coverage["counts"]["fully_translated"] != 13:
            raise AssertionError("Missing sheet entry was not honestly partial at 13/14")
        missing_clean = (temp / "missing" / "translation_clean.md").read_text(encoding="utf-8")
        if rows[-1]["unit_id"] not in missing_clean or "bbox=" not in missing_clean:
            raise AssertionError("Missing clean translation lacks an explicit location placeholder")

        duplicate_sheet = temp / "duplicate.json"
        write_sheet(duplicate_sheet, rows + [copy.deepcopy(rows[0])])
        audit(ledger_path, duplicate_sheet, temp / "duplicate", glossary=False, expected=2)
        negative_results["duplicate_entry"] = read_json(temp / "duplicate" / "coverage_report.json")["status"]

        reordered_sheet = temp / "reordered.json"
        write_sheet(reordered_sheet, list(reversed(rows)))
        audit(ledger_path, reordered_sheet, temp / "reordered", glossary=False, expected=2)
        negative_results["out_of_order"] = read_json(temp / "reordered" / "coverage_report.json")["status"]

        tampered_rows = copy.deepcopy(rows)
        tampered_rows[0]["source"] += " TAMPERED"
        tampered_sheet = temp / "tampered.json"
        write_sheet(tampered_sheet, tampered_rows)
        audit(ledger_path, tampered_sheet, temp / "tampered", glossary=False, expected=2)
        negative_results["source_tampering"] = read_json(temp / "tampered" / "coverage_report.json")["status"]
        if any(status != "invalid" for key, status in negative_results.items() if key != "missing_entry"):
            raise AssertionError("A duplicate/order/tamper negative test was not invalid")

        glossary_rows = copy.deepcopy(rows)
        glossary_header = glossary_rows[0]
        if glossary_header["kind"] != "header":
            raise AssertionError("First synthetic row is no longer the running header")
        glossary_header["translation"] = "合成布局台账"
        glossary_sheet = temp / "glossary_failure.json"
        write_sheet(glossary_sheet, glossary_rows)
        audit(ledger_path, glossary_sheet, temp / "glossary_failure")
        glossary_failure = read_json(temp / "glossary_failure" / "coverage_report.json")
        negative_results["glossary_failure"] = glossary_failure["status"]
        if glossary_failure["status"] != "partial" or glossary_failure["coverage_ratio"] != 1.0:
            raise AssertionError("A terminology failure remained complete or changed structural coverage")
        if glossary_failure["counts"]["glossary_errors"] != 1:
            raise AssertionError("Terminology failure did not produce exactly one failed unit-term check")
        failed_check = glossary_failure["glossary"]["errors"][0]
        if failed_check["kind"] != "header" or set(failed_check["codes"]) != {"LOCKED_TARGET_MISSING", "FORBIDDEN_VARIANT_PRESENT"}:
            raise AssertionError("Header glossary failure lacks actionable evidence")

        case_rows = copy.deepcopy(rows)
        case_title = one_row(case_rows, "Coordinate Evidence")
        case_title["translation"] = "coordinate proof"
        case_sheet = temp / "case_insensitive_glossary.json"
        write_sheet(case_sheet, case_rows)
        audit(ledger_path, case_sheet, temp / "case_insensitive_glossary")
        case_failure = read_json(temp / "case_insensitive_glossary" / "coverage_report.json")
        negative_results["case_insensitive_forbidden_variant"] = case_failure["status"]
        if case_failure["status"] != "partial" or "FORBIDDEN_VARIANT_PRESENT" not in case_failure["glossary"]["errors"][0]["codes"]:
            raise AssertionError("Default case-insensitive forbidden-variant matching failed")

        # Each new anchor class is independently exercised on an otherwise final
        # sheet. Unit and formula tests also verify no generic-number duplicate.
        anchor_negative_categories: Dict[str, str] = {}
        anchor_mutations = {
            "doi": ("[1] A. Example", "10.1234/synthetic.2026.01", "10.1234/synthetic.2026.99"),
            "url": ("The ledger records", "https://example.org/ledger", "https://example.org/other"),
            "numeric_unit": ("We test whether", "25 °C", "26 °C"),
            "formula_body": ("E = mc^2", "mc^2", "mc^3"),
        }
        for category, (prefix, old, new) in anchor_mutations.items():
            changed_rows = copy.deepcopy(rows)
            target = one_row(changed_rows, prefix)
            target["translation"] = target["translation"].replace(old, new)
            changed_sheet = temp / f"anchor_{category}.json"
            write_sheet(changed_sheet, changed_rows)
            audit(ledger_path, changed_sheet, temp / f"anchor_{category}")
            changed_report = read_json(temp / f"anchor_{category}" / "coverage_report.json")
            categories = [item["category"] for item in changed_report["preservation_errors"]]
            if changed_report["status"] != "partial" or categories != [category]:
                raise AssertionError(f"Anchor negative {category} produced {categories} and {changed_report['status']}")
            issue = changed_report["preservation_errors"][0]
            if not {"unit_id", "expected", "actual", "evidence", "manual_action"} <= set(issue):
                raise AssertionError(f"Anchor negative {category} lacks required evidence/action fields")
            anchor_negative_categories[category] = "partial"
            negative_results[f"anchor_{category}"] = "partial"

        whitespace_rows = copy.deepcopy(rows)
        formula = one_row(whitespace_rows, "E = mc^2")
        formula["translation"] = "E= mc^2   (1)"
        whitespace_sheet = temp / "formula_whitespace.json"
        write_sheet(whitespace_sheet, whitespace_rows)
        audit(ledger_path, whitespace_sheet, temp / "formula_whitespace")
        whitespace_report = read_json(temp / "formula_whitespace" / "coverage_report.json")
        if whitespace_report["status"] != "complete":
            raise AssertionError("Formula whitespace normalization did not preserve a valid formula")
        negative_results["formula_whitespace_equivalence"] = "complete"

    # TemporaryDirectory removed all child artifacts; remove the empty fixed work.
    work.rmdir()

    intake = read_json(output / "intake_report.json")
    units = ledger["units"]
    page_candidates = [c for c in intake["continuation_candidates"] if c["boundary"] == "page"]
    if len(units) != 14 or len(page_candidates) != 1 or page_candidates[0]["auto_merged"]:
        raise AssertionError("Synthetic fixture unit count or cross-page candidate changed unexpectedly")
    if len(intake["duplicate_groups"]) != 1:
        raise AssertionError("Expected one repeated running-header group")
    required_kinds = {"title", "caption", "formula", "table_caption", "table_header", "reference"}
    if not required_kinds <= {unit["kind"] for unit in units}:
        raise AssertionError("Synthetic kind coverage is incomplete")
    if not all(REQUIRED_UNIT_FIELDS <= set(unit) for unit in units):
        raise AssertionError("A synthetic unit lacks required provenance/translation fields")
    if any(hashlib.sha256(unit["source"].encode("utf-8")).hexdigest() != unit["source_sha256"] for unit in units):
        raise AssertionError("A source SHA-256 does not match its source")
    if digest(ledger_path) != ledger_hash_after_extract or digest(sheet_path) != original_sheet_hash:
        raise AssertionError("An audit or baseline operation changed the final ledger or sheet")
    if ledger.get("schema_version") != "2.1" or intake.get("schema_version") != "2.1" or coverage.get("schema_version") != "2.1":
        raise AssertionError("Generated artifacts do not all use schema version 2.1")
    if coverage["ledger_file_sha256"] != ledger_hash_after_extract or coverage["sheet_file_sha256"] != original_sheet_hash:
        raise AssertionError("Coverage report file hashes do not match audited inputs")
    if ledger["document_sha256"] != digest(SKILL_ROOT / INPUT_REL) or intake["document_sha256"] != ledger["document_sha256"]:
        raise AssertionError("Document hashes do not match the synthetic source bytes")

    evidence_kinds = sorted({check["kind"] for check in coverage["glossary"]["checks"]})
    if not {"title", "paragraph", "caption", "header"} <= set(evidence_kinds):
        raise AssertionError(f"Glossary evidence does not cover title/body/caption/header: {evidence_kinds}")

    result = copy.deepcopy(contract)
    result.update({
        "case_id": case_id, "status": "complete",
        "summary": "COMPLETELY SYNTHETIC 14-unit example: final coverage, terminology, anchors and batch roundtrip passed; no formal-case or platform-performance claim.",
        "primary_result": {
            "unit_count": len(units), "fully_translated": coverage["counts"]["fully_translated"],
            "coverage_ratio": coverage["coverage_ratio"], "glossary_errors": 0, "anchor_errors": 0,
            "sentence_alignment_errors": 0,
            "source_sentences": coverage["counts"]["source_sentences"],
            "target_sentences": coverage["counts"]["target_sentences"],
            "fidelity_regression": {"passed": fidelity_regression["passed"], "total": fidelity_regression["total"]},
            "batch_roundtrip_byte_identical": batch_byte_identical,
            "naive_synthetic_baseline": baseline_metrics, "final_synthetic_metrics": final_metrics,
            "cross_page_candidates": page_candidates,
            "evidence_locators": [{"unit_id": unit["unit_id"], "source_sha256": unit["source_sha256"], "locator": unit["locator"]} for unit in units],
        },
        "artifacts": {
            "layout_ledger": str(OUTPUT_REL / "layout_units.json"),
            "translation_sheet": str(OUTPUT_REL / "translation_sheet.json"),
            "intake_report": str(OUTPUT_REL / "intake_report.json"),
            "glossary": str(GLOSSARY_REL),
            "bilingual": str(OUTPUT_REL / "bilingual.md"),
            "bilingual_aligned": str(OUTPUT_REL / "bilingual_aligned.md"),
            "translation_zh": str(OUTPUT_REL / "translation_zh.md"),
            "translation_clean": str(OUTPUT_REL / "translation_clean.md"),
            "coverage_report": str(OUTPUT_REL / "coverage_report.json"),
            "sentence_alignment": str(OUTPUT_REL / "sentence_alignment.json"),
            "fidelity_regression": str(OUTPUT_REL / "fidelity_regression.json"),
            "baseline_sheet": str(OUTPUT_REL / "baseline_translation_sheet.json"),
            "baseline_coverage_report": str(OUTPUT_REL / "baseline_coverage_report.json"),
            "comparison_report": str(OUTPUT_REL / "comparison_report.json"),
            "example_checks": str(OUTPUT_REL / "example_checks.json"),
        },
        "sources": [{
            "path": str(INPUT_REL), "document_sha256": ledger["document_sha256"],
            "ledger_file_sha256": ledger_hash_after_extract,
            "coordinate_origin": "synthetic pdftotext-style XHTML bbox attributes",
        }],
        "uncertainties": [
            "The single cross-page relationship remains a candidate for visual/human confirmation; no units were auto-merged.",
            "Synthetic XHTML verifies deterministic code behavior only and does not establish official-PDF semantic quality.",
        ],
        "warnings": [{"code": warning["code"], "message": warning["message"]} for warning in intake["warnings"]],
        "change_records": [
            {"sequence": 0, "action": "early partial result written before extraction"},
            {"sequence": 1, "action": "coordinate-first immutable ledger and blank sheet extracted"},
            {"sequence": 2, "action": "all synthetic translations and rationales applied in mutable sheet fields only"},
            {"sequence": 3, "action": "split/merge roundtrip and missing/reordered/tampered batch rejection executed"},
            {"sequence": 4, "action": "glossary, anchor, clean-output, negative and controlled baseline audits executed"},
            {"sequence": 5, "action": "final complete status assigned only after all synthetic QA checks reached zero"},
        ],
    })
    if set(result) != set(contract) or result["contract_extension"] != contract["contract_extension"]:
        raise AssertionError("Dynamic output_contract fields were not preserved")
    write_json(output / "result.json", result)

    checks = {
        "synthetic": True, "all_passed": True, "schema_version": "2.1",
        "translation_sheet_format": "standard_json_array", "unit_count": len(units),
        "coverage_status": coverage["status"], "coverage_ratio": coverage["coverage_ratio"],
        "glossary_status": coverage["glossary"]["status"], "glossary_error_count": 0,
        "preservation_error_count": 0, "glossary_evidence_kinds": evidence_kinds,
        "sentence_alignment_status": alignment_artifact["status"],
        "sentence_alignment_error_count": 0,
        "fidelity_regression": {"all_passed": True, "passed": fidelity_regression["passed"], "total": fidelity_regression["total"]},
        "batch_roundtrip": {"byte_identical": batch_byte_identical, "batch_count": 4, "batch_sizes": [4, 4, 4, 2]},
        "batch_negative_tests": batch_rejections,
        "page_count": intake["page_count"], "columns_by_page": intake["column_count_by_page"],
        "cross_page_candidate_count": len(page_candidates), "duplicate_group_count": len(intake["duplicate_groups"]),
        "required_unit_fields_present": True, "required_kinds_present": sorted(required_kinds),
        "source_and_document_hashes_verified": True, "audited_file_hashes_verified": True,
        "ledger_unchanged_by_translation_and_audit": True, "final_sheet_unchanged_by_audits": True,
        "clean_output_exact_ordered_translations": True,
        "clean_output_forbidden_metadata_absent": ["source_sha256", "document_sha256", "rationale", "译法依据", "bbox=", "##"],
        "all_output_contract_fields_preserved": sorted(contract), "case_id_from_case_json": case_id,
        "negative_tests": negative_results, "anchor_negative_categories": anchor_negative_categories,
        "missing_entry_negative_coverage": "13/14",
        "naive_synthetic_baseline": baseline_metrics, "final_synthetic_metrics": final_metrics,
        "comparison_report": str(OUTPUT_REL / "comparison_report.json"),
        "work_directory_removed": not work.exists(),
        "utf8_output_files": sorted(EXPECTED_OUTPUTS),
        "scope": "Only this completely synthetic fixture and its controlled naive synthetic baseline were measured; no Agent/platform comparison, formal-case result, or score gain is claimed.",
    }
    write_json(output / "example_checks.json", checks)

    actual_outputs = {path.name for path in output.iterdir() if path.is_file()}
    if actual_outputs != EXPECTED_OUTPUTS:
        raise AssertionError(f"Unexpected synthetic output set: {sorted(actual_outputs)}")
    for relative in result["artifacts"].values():
        if not (SKILL_ROOT / relative).is_file():
            raise AssertionError(f"Result artifact does not exist: {relative}")
    for path in output.iterdir():
        if path.is_file():
            path.read_bytes().decode("utf-8")
    if work.exists():
        raise AssertionError("Synthetic work directory was not removed")

    print(json.dumps({
        "synthetic_example": "PASS", "units": len(units), "coverage": coverage["status"],
        "glossary_errors": 0, "anchor_errors": 0, "batch_byte_identical": batch_byte_identical,
        "sentence_alignment_errors": 0, "fidelity_regression": f"{fidelity_regression['passed']}/{fidelity_regression['total']}",
        "naive_synthetic_baseline": baseline_metrics["coverage_text"], "negative_tests": negative_results,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        result_path = SKILL_ROOT / OUTPUT_REL / "result.json"
        if result_path.exists():
            failed = read_json(result_path)
            failed["status"] = "failed"
            failed["summary"] = f"Synthetic example failed: {type(exc).__name__}: {exc}"
            failed.setdefault("uncertainties", []).append("The failed synthetic run must be diagnosed before reuse.")
            write_json(result_path, failed)
        raise
