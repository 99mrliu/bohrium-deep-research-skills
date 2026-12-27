#!/usr/bin/env python3
"""Failure reproduction and regression tests for translation fidelity.

All fixtures in this file are COMPLETELY SYNTHETIC. The tests exercise the
real auditor, not a reimplementation. They deliberately cover omissions that
block-level non-empty checks miss and typographic equivalences that literal
checks can falsely reject.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

SKILL_ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("audit_coverage", SKILL_ROOT / "scripts" / "audit_coverage.py")
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Cannot load scripts/audit_coverage.py")
AUDITOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDITOR)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_unit(source: str, kind: str = "paragraph") -> Dict[str, Any]:
    unit_id = f"p0001-b0001-{sha(source)[:10]}"
    locator = {
        "document_sha256": sha("synthetic-document"),
        "page": 1,
        "bbox": {"xMin": 10.0, "yMin": 10.0, "xMax": 100.0, "yMax": 30.0},
        "column": 1,
        "column_span": "single",
        "block_index": 1,
        "reading_order": 1,
        "coordinate_system": "synthetic-test",
    }
    return {
        "unit_id": unit_id,
        "page": 1,
        "bbox": locator["bbox"],
        "column": 1,
        "kind": kind,
        "source": source,
        "source_sha256": sha(source),
        "translation": "",
        "status": "untranslated",
        "locator": locator,
        "rationale": "",
        "notes": ["COMPLETELY SYNTHETIC regression fixture"],
        "reading_order": 1,
        "column_span": "single",
        # New-format fields are ignored by the 2.0 baseline, which is the point
        # of the failure reproduction. The improved auditor consumes them.
        "source_sentences": [
            {"sentence_id": f"{unit_id}:s{index:02d}", "text": text}
            for index, text in enumerate(AUDITOR.split_sentences(source), start=1)
        ] if hasattr(AUDITOR, "split_sentences") else [],
        "sentence_alignment": [],
    }


def make_sheet(unit: Dict[str, Any], translation: str, alignment: List[Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
    row = copy.deepcopy(unit)
    row["translation"] = translation
    row["status"] = "translated"
    row["rationale"] = "COMPLETELY SYNTHETIC translation; preserve source meaning and anchors."
    if alignment is not None:
        row["sentence_alignment"] = alignment
    return [row]


def run_case(
    root: Path,
    name: str,
    source: str,
    translation: str,
    *,
    kind: str = "paragraph",
    glossary: str | None = None,
    alignment: List[Dict[str, Any]] | None = None,
    tamper_source_sentences: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    case_dir = root / name
    case_dir.mkdir()
    unit = make_unit(source, kind)
    ledger = {
        "schema_version": "2.1",
        "source_file": "COMPLETELY SYNTHETIC",
        "document_sha256": sha("synthetic-document"),
        "extraction_mode": "xhtml",
        "unit_count": 1,
        "units": [unit],
    }
    sheet = make_sheet(unit, translation, alignment)
    ledger_path = case_dir / "layout_units.json"
    sheet_path = case_dir / "translation_sheet.json"
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sheet_path.write_text(json.dumps(sheet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if tamper_source_sentences:
        if sheet[0].get("source_sentences"):
            sheet[0]["source_sentences"][0]["text"] += " TAMPERED"
        else:
            sheet[0]["source_sentences"] = [{
                "sentence_id": f"{sheet[0]['unit_id']}:s01", "text": "TAMPERED",
            }]
        sheet_path.write_text(json.dumps(sheet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    glossary_path = None
    if glossary is not None:
        glossary_path = case_dir / "glossary.csv"
        glossary_path.write_text(glossary, encoding="utf-8")
    report, code = AUDITOR.audit(ledger_path, sheet_path, case_dir / "output", glossary_path)
    return report, {"exit_code": code, "output_dir": str(case_dir / "output")}


def categories(report: Dict[str, Any]) -> List[str]:
    return sorted(item["category"] for item in report.get("preservation_errors", []))


def main() -> int:
    glossary = (
        "source,target,case_sensitive,forbidden_variants,note\n"
        "SYNTHETIC LAYOUT LEDGER,合成版面来源台账,,合成布局台账,COMPLETELY SYNTHETIC terminology rule\n"
    )
    cases: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="translation-fidelity-") as temporary:
        root = Path(temporary)

        omission_unit = make_unit("First finding is stable. Second finding is limited.")
        omission_sentence_id = (
            omission_unit["source_sentences"][0]["sentence_id"] if omission_unit["source_sentences"]
            else f"{omission_unit['unit_id']}:s01"
        )
        report, meta = run_case(
            root, "sentence_omission",
            "First finding is stable. Second finding is limited.",
            "第一个发现是稳定的。",
            alignment=[{"source_sentence_ids": [omission_sentence_id], "target_sentence_indexes": [1]}],
        )
        cases.append({
            "name": "sentence_omission", "passed": report["status"] == "partial"
            and any(item["code"] == "SOURCE_SENTENCE_NOT_MAPPED" for item in report.get("sentence_alignment_errors", [])),
            "expected": "partial with SOURCE_SENTENCE_NOT_MAPPED",
            "actual": {"status": report["status"], "alignment_errors": report.get("sentence_alignment_errors", [])},
        })

        unit = make_unit("One source sentence may become two target sentences.")
        sentence_id = unit["source_sentences"][0]["sentence_id"] if unit["source_sentences"] else f"{unit['unit_id']}:s01"
        report, meta = run_case(
            root, "sentence_split_valid",
            "One source sentence may become two target sentences.",
            "一个源句可以译为两个目标句。这是第二个目标句。",
            alignment=[{"source_sentence_ids": [sentence_id], "target_sentence_indexes": [1, 2]}],
        )
        cases.append({
            "name": "sentence_split_valid", "passed": report["status"] == "complete",
            "expected": "complete for explicit one-to-two sentence mapping",
            "actual": {"status": report["status"], "alignment_errors": report.get("sentence_alignment_errors", [])},
        })

        report, meta = run_case(
            root, "forbidden_without_source",
            "An unrelated synthetic sentence.",
            "合成布局台账出现在译文中。",
            glossary=glossary,
        )
        glossary_codes = [code for item in report.get("glossary", {}).get("errors", []) for code in item.get("codes", [])]
        cases.append({
            "name": "forbidden_without_source", "passed": report["status"] == "partial"
            and "FORBIDDEN_VARIANT_PRESENT_WITHOUT_SOURCE" in glossary_codes,
            "expected": "partial with FORBIDDEN_VARIANT_PRESENT_WITHOUT_SOURCE",
            "actual": {"status": report["status"], "glossary_codes": glossary_codes},
        })

        report, meta = run_case(
            root, "numeric_relation_flip",
            "The effect is significant at p < 0.05.",
            "效应在 p > 0.05 时显著。",
        )
        cases.append({
            "name": "numeric_relation_flip", "passed": report["status"] == "partial"
            and "numeric_relation" in categories(report),
            "expected": "partial with numeric_relation",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        report, meta = run_case(
            root, "inline_formula_change",
            "The identity $E = mc^2$ is preserved.",
            "恒等式 $E = mc^3$ 被保留。",
        )
        cases.append({
            "name": "inline_formula_change", "passed": report["status"] == "partial"
            and "inline_formula" in categories(report),
            "expected": "partial with inline_formula",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        report, meta = run_case(
            root, "formula_typographic_equivalence",
            "E = mc² − 2p",
            "E=mc^2 - 2p",
            kind="formula",
        )
        cases.append({
            "name": "formula_typographic_equivalence", "passed": report["status"] == "complete",
            "expected": "complete for equivalent superscript/minus typography",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        report, meta = run_case(
            root, "thousands_unit_equivalence",
            "The dose is 1,200 mg/kg.",
            "剂量为 1200 mg/kg。",
        )
        cases.append({
            "name": "thousands_unit_equivalence", "passed": report["status"] == "complete",
            "expected": "complete for equivalent thousands separator and compound unit",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        report, meta = run_case(
            root, "citation_spacing_equivalence",
            "Prior work supports this finding [1, 2].",
            "既往研究支持这一发现 [1,2]。",
        )
        cases.append({
            "name": "citation_spacing_equivalence", "passed": report["status"] == "complete",
            "expected": "complete for equivalent citation spacing",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        report, meta = run_case(
            root, "numeric_range_flip",
            "The interval is 10 to 20.",
            "区间为 10 至 30。",
        )
        cases.append({
            "name": "numeric_range_flip", "passed": report["status"] == "partial"
            and "numeric_range" in categories(report),
            "expected": "partial with numeric_range",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        report, meta = run_case(
            root, "numeric_range_typographic_equivalence",
            "The interval is 10–20.",
            "区间为 10 至 20。",
        )
        cases.append({
            "name": "numeric_range_typographic_equivalence", "passed": report["status"] == "complete",
            "expected": "complete for equivalent range dash/to/至 typography",
            "actual": {"status": report["status"], "categories": categories(report)},
        })

        orphan_unit = make_unit("One source sentence has two target sentences.")
        orphan_sentence_id = (
            orphan_unit["source_sentences"][0]["sentence_id"] if orphan_unit["source_sentences"]
            else f"{orphan_unit['unit_id']}:s01"
        )
        report, meta = run_case(
            root, "target_sentence_orphan",
            "One source sentence has two target sentences.",
            "一个源句对应两个目标句。第二个目标句没有映射。",
            alignment=[{"source_sentence_ids": [orphan_sentence_id], "target_sentence_indexes": [1]}],
        )
        cases.append({
            "name": "target_sentence_orphan", "passed": report["status"] == "partial"
            and any(item["code"] == "TARGET_SENTENCE_NOT_MAPPED" for item in report.get("sentence_alignment_errors", [])),
            "expected": "partial with TARGET_SENTENCE_NOT_MAPPED",
            "actual": {"status": report["status"], "alignment_errors": report.get("sentence_alignment_errors", [])},
        })

        report, meta = run_case(
            root, "source_sentence_tampering",
            "The source sentence is immutable.",
            "源句不可篡改。",
            tamper_source_sentences=True,
        )
        cases.append({
            "name": "source_sentence_tampering", "passed": report["status"] == "invalid"
            and any(item["code"] == "SOURCE_OR_PROVENANCE_TAMPERING" for item in report.get("integrity_errors", [])),
            "expected": "invalid with SOURCE_OR_PROVENANCE_TAMPERING",
            "actual": {"status": report["status"], "integrity_errors": report.get("integrity_errors", [])},
        })

        malformed_unit = make_unit("A malformed mapping must not crash the auditor.")
        malformed_sentence_id = (
            malformed_unit["source_sentences"][0]["sentence_id"] if malformed_unit["source_sentences"]
            else f"{malformed_unit['unit_id']}:s01"
        )
        report, meta = run_case(
            root, "sentence_alignment_malformed",
            "A malformed mapping must not crash the auditor.",
            "错误映射不得使审计器崩溃。",
            alignment=[
                "not-a-mapping-object",
                {"source_sentence_ids": [malformed_sentence_id], "target_sentence_indexes": [99]},
            ],
        )
        cases.append({
            "name": "sentence_alignment_malformed", "passed": report["status"] == "partial"
            and any(item["code"] == "SENTENCE_ALIGNMENT_INVALID" for item in report.get("sentence_alignment_errors", [])),
            "expected": "partial with SENTENCE_ALIGNMENT_INVALID and no crash",
            "actual": {"status": report["status"], "alignment_errors": report.get("sentence_alignment_errors", [])},
        })

    failures = [case for case in cases if not case["passed"]]
    result = {
        "synthetic": True,
        "all_passed": not failures,
        "passed": len(cases) - len(failures),
        "total": len(cases),
        "cases": cases,
        "scope": "COMPLETELY SYNTHETIC deterministic auditor regressions; not formal-case or platform-score evidence.",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
