#!/usr/bin/env python3
"""Audit a translation JSON array against an immutable layout ledger.

The ledger, never the translation sheet, drives the bilingual deliverables. Bad,
duplicated, unknown, or source-tampered records are reported and are not used as
translation evidence. Missing translations leave explicit inspectable markers.
Legacy JSON Lines sheets remain readable for migration, but are never generated.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

SCHEMA_VERSION = "1.1"
REQUIRED_FIELDS = [
    "unit_id", "page", "bbox", "column", "kind", "source", "source_sha256",
    "translation", "status", "locator", "rationale", "notes",
]
PROVENANCE_FIELDS = ["page", "bbox", "column", "kind", "source", "source_sha256", "locator"]
VALID_STATUSES = {"translated", "untranslated", "needs_review"}
CITATION_RE = re.compile(r"\[\d+(?:\s*(?:,|–|-)\s*\d+)*\]")
NUMBER_RE = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?")
EQUATION_LABEL_RE = re.compile(r"\(\d+(?:\.\d+)*\)")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_sheet(path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Read the v1.1 JSON array, with a v1.0 JSON Lines fallback.

    The internal ``line`` location is a one-based array index for the current
    format and a physical line number for the legacy fallback.
    """
    text = path.read_text(encoding="utf-8")
    records: List[Dict[str, Any]] = []
    parse_errors: List[Dict[str, Any]] = []
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = None
    else:
        if isinstance(value, list):
            for index, entry in enumerate(value, start=1):
                if not isinstance(entry, dict):
                    parse_errors.append({"line": index, "error": "ValueError: JSON array entry is not an object"})
                else:
                    records.append({"line": index, "value": entry})
            return records, parse_errors
        if not isinstance(value, dict):
            raise ValueError("Translation sheet must be a standard JSON array")
        # A single old sheet with one compact record is also valid JSON. Let the
        # compatibility parser below handle that object as one legacy row.

    # Compatibility only: old sheets contained one JSON object per non-empty
    # line. New extraction and example code always write a complete JSON array.
    for line_number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
            if not isinstance(entry, dict):
                raise ValueError("Legacy JSON Lines row is not an object")
            records.append({"line": line_number, "value": entry})
        except Exception as exc:
            parse_errors.append({"line": line_number, "error": f"{type(exc).__name__}: {exc}"})
    return records, parse_errors


def markers(pattern: re.Pattern[str], text: str) -> Counter[str]:
    return Counter(pattern.findall(text))


def preservation_checks(unit: Dict[str, Any]) -> List[Dict[str, Any]]:
    source = unit["source"]
    translation = unit["translation"]
    checks = []
    for name, pattern in (
        ("CITATION_MARKER_MISMATCH", CITATION_RE),
        ("NUMERIC_TOKEN_MISMATCH", NUMBER_RE),
        ("EQUATION_LABEL_MISMATCH", EQUATION_LABEL_RE),
    ):
        expected = markers(pattern, source)
        actual = markers(pattern, translation)
        if expected != actual:
            checks.append({
                "code": name,
                "unit_id": unit["unit_id"],
                "expected": dict(expected),
                "actual": dict(actual),
                "action": "Compare against the source coordinates; this heuristic warning is not an automatic correction.",
            })
    return checks


def placeholder(unit: Dict[str, Any], reason: str) -> str:
    return f"[未译/未采用 | {reason} | {unit['unit_id']} | page={unit['page']} bbox={json.dumps(unit['bbox'], ensure_ascii=False)}]"


def markdown_outputs(
    ledger: Dict[str, Any],
    usable: Dict[str, Dict[str, Any]],
    missing_ids: List[str],
) -> Tuple[str, str]:
    bilingual = [
        "# 双语来源台账 / Bilingual layout ledger",
        "",
        "> 本文件由未改写的 layout_units.json 派生；坐标、栏与源文 SHA-256 是证据锚点。",
        f"> Source input: `{ledger.get('source_file', '')}`",
        "",
    ]
    chinese = [
        "# 中文逐单元译文",
        "",
        "> 缺译、无效或被拒绝的记录保留显式占位，不用摘要补齐。",
        f"> Source input: `{ledger.get('source_file', '')}`",
        "",
    ]
    for unit in ledger["units"]:
        unit_id = unit["unit_id"]
        entry = usable.get(unit_id)
        if entry is None:
            reason = "sheet missing" if unit_id in missing_ids else "record invalid"
            translation = placeholder(unit, reason)
            rationale = "[未提供]"
            notes: Any = []
            status = "untranslated"
        else:
            translation = entry["translation"].strip() or placeholder(unit, "translation empty")
            rationale = entry["rationale"].strip() or "[未提供译法依据]"
            notes = entry["notes"]
            status = entry["status"]
        metadata = (
            f"page={unit['page']} · column={unit['column']} · kind={unit['kind']} · "
            f"bbox={json.dumps(unit['bbox'], ensure_ascii=False)} · status={status}"
        )
        bilingual.extend([
            f"## `{unit_id}`",
            "",
            metadata,
            "",
            f"source_sha256: `{unit['source_sha256']}`",
            "",
            "### Source",
            "",
            unit["source"],
            "",
            "### 中文",
            "",
            translation,
            "",
            f"**译法依据：** {rationale}",
            "",
            f"**备注：** {json.dumps(notes, ensure_ascii=False)}",
            "",
            f"**坐标定位：** `{json.dumps(unit['locator'], ensure_ascii=False)}`",
            "",
        ])
        chinese.extend([
            f"## `{unit_id}`",
            "",
            metadata,
            "",
            translation,
            "",
            f"**译法依据：** {rationale}",
            "",
        ])
    return "\n".join(bilingual), "\n".join(chinese)


def audit(ledger_path: Path, sheet_path: Path, outdir: Path) -> Tuple[Dict[str, Any], int]:
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    if not isinstance(ledger.get("units"), list):
        raise ValueError("layout_units.json has no units array")
    units = ledger["units"]
    expected_ids = [u.get("unit_id") for u in units]
    expected_set = set(expected_ids)
    ledger_by_id = {u["unit_id"]: u for u in units if isinstance(u, dict) and "unit_id" in u}
    records, parse_errors = read_sheet(sheet_path)

    ledger_errors: List[Dict[str, Any]] = []
    ledger_id_counts = Counter(expected_ids)
    for unit_id, count in sorted(ledger_id_counts.items()):
        if count != 1:
            ledger_errors.append({"code": "LEDGER_DUPLICATE_UNIT_ID", "unit_id": unit_id, "count": count})
    for unit in units:
        missing = [field for field in REQUIRED_FIELDS if field not in unit]
        if missing:
            ledger_errors.append({"code": "LEDGER_MISSING_FIELDS", "unit_id": unit.get("unit_id"), "fields": missing})
            continue
        if source_sha256(unit["source"]) != unit["source_sha256"]:
            ledger_errors.append({"code": "LEDGER_SOURCE_HASH_MISMATCH", "unit_id": unit["unit_id"]})
        if unit["locator"].get("document_sha256") != ledger.get("document_sha256"):
            ledger_errors.append({"code": "LEDGER_DOCUMENT_HASH_MISMATCH", "unit_id": unit["unit_id"]})

    actual_ids = [r["value"].get("unit_id") for r in records]
    counts = Counter(actual_ids)
    duplicate_ids = sorted(str(unit_id) for unit_id, count in counts.items() if unit_id is not None and count > 1)
    unknown_ids = sorted(str(unit_id) for unit_id in actual_ids if unit_id not in expected_set)
    present_set = set(actual_ids)
    missing_ids = [unit_id for unit_id in expected_ids if unit_id not in present_set]
    actual_known_sequence = [unit_id for unit_id in actual_ids if unit_id in expected_set]
    expected_present_sequence = [unit_id for unit_id in expected_ids if unit_id in present_set]
    out_of_order = actual_known_sequence != expected_present_sequence

    integrity_errors: List[Dict[str, Any]] = []
    integrity_errors.extend(ledger_errors)
    integrity_errors.extend({"code": "SHEET_PARSE_ERROR", **error} for error in parse_errors)
    integrity_errors.extend({"code": "DUPLICATE_SHEET_UNIT", "unit_id": unit_id} for unit_id in duplicate_ids)
    integrity_errors.extend({"code": "UNKNOWN_UNIT", "unit_id": unit_id} for unit_id in unknown_ids)
    if out_of_order:
        integrity_errors.append({
            "code": "OUT_OF_ORDER",
            "expected_present_sequence": expected_present_sequence,
            "actual_known_sequence": actual_known_sequence,
        })

    usable: Dict[str, Dict[str, Any]] = {}
    source_tampering: List[Dict[str, Any]] = []
    missing_rationale: List[str] = []
    preservation_warnings: List[Dict[str, Any]] = []
    invalid_lines = {error["line"] for error in parse_errors}
    duplicate_set = set(duplicate_ids)

    for record in records:
        line = record["line"]
        entry = record["value"]
        unit_id = entry.get("unit_id")
        missing_fields = [field for field in REQUIRED_FIELDS if field not in entry]
        if missing_fields:
            integrity_errors.append({"code": "MISSING_REQUIRED_FIELDS", "line": line, "unit_id": unit_id, "fields": missing_fields})
            invalid_lines.add(line)
        if unit_id not in expected_set or unit_id in duplicate_set:
            invalid_lines.add(line)
            continue
        if missing_fields:
            continue
        mismatches = []
        for field in PROVENANCE_FIELDS:
            if entry[field] != ledger_by_id[unit_id][field]:
                mismatches.append(field)
        recomputed = source_sha256(entry["source"]) if isinstance(entry["source"], str) else "non-string-source"
        if recomputed != entry["source_sha256"] and "source_sha256" not in mismatches:
            mismatches.append("source_sha256(recomputed)")
        if mismatches:
            source_tampering.append({"line": line, "unit_id": unit_id, "fields": mismatches})
            integrity_errors.append({"code": "SOURCE_OR_PROVENANCE_TAMPERING", "line": line, "unit_id": unit_id, "fields": mismatches})
            invalid_lines.add(line)
            continue
        if entry["status"] not in VALID_STATUSES:
            integrity_errors.append({"code": "INVALID_STATUS", "line": line, "unit_id": unit_id, "status": entry["status"]})
            invalid_lines.add(line)
            continue
        if not isinstance(entry["translation"], str) or not isinstance(entry["rationale"], str):
            integrity_errors.append({"code": "NON_STRING_TRANSLATION_OR_RATIONALE", "line": line, "unit_id": unit_id})
            invalid_lines.add(line)
            continue
        if bool(entry["translation"].strip()) != (entry["status"] != "untranslated"):
            integrity_errors.append({"code": "STATUS_TRANSLATION_MISMATCH", "line": line, "unit_id": unit_id, "status": entry["status"]})
            invalid_lines.add(line)
            continue
        if entry["status"] in {"translated", "needs_review"} and not entry["rationale"].strip():
            missing_rationale.append(unit_id)
        if entry["translation"].strip():
            preservation_warnings.extend(preservation_checks(entry))
        usable[unit_id] = copy.deepcopy(entry)

    untranslated_ids = [
        unit["unit_id"] for unit in units
        if unit["unit_id"] in usable and not usable[unit["unit_id"]]["translation"].strip()
    ]
    needs_review_ids = [
        unit["unit_id"] for unit in units
        if unit["unit_id"] in usable and usable[unit["unit_id"]]["status"] == "needs_review"
    ]
    invalid_or_rejected_ids = [
        unit["unit_id"] for unit in units
        if unit["unit_id"] not in usable and unit["unit_id"] not in missing_ids
    ]
    fully_translated_ids = [
        unit["unit_id"] for unit in units
        if unit["unit_id"] in usable
        and usable[unit["unit_id"]]["status"] == "translated"
        and bool(usable[unit["unit_id"]]["translation"].strip())
        and bool(usable[unit["unit_id"]]["rationale"].strip())
    ]
    covered_ids = [
        unit["unit_id"] for unit in units
        if unit["unit_id"] in usable and bool(usable[unit["unit_id"]]["translation"].strip())
    ]

    integrity_status = "fail" if integrity_errors else "pass"
    incomplete = bool(missing_ids or untranslated_ids or needs_review_ids or invalid_or_rejected_ids or missing_rationale)
    if integrity_status == "fail":
        status = "invalid"
    elif incomplete:
        status = "partial"
    else:
        status = "complete"

    bilingual, chinese = markdown_outputs(ledger, usable, missing_ids)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "bilingual.md").write_text(bilingual, encoding="utf-8")
    (outdir / "translation_zh.md").write_text(chinese, encoding="utf-8")

    report = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "integrity_status": integrity_status,
        "source_file": ledger.get("source_file"),
        "document_sha256": ledger.get("document_sha256"),
        "ledger_file_sha256": file_sha256(ledger_path),
        "sheet_file_sha256": file_sha256(sheet_path),
        "counts": {
            "ledger_units": len(units),
            "sheet_records": len(records),
            "fully_translated": len(fully_translated_ids),
            "with_translation_text": len(covered_ids),
            "missing_sheet_entries": len(missing_ids),
            "untranslated": len(untranslated_ids),
            "needs_review": len(needs_review_ids),
            "invalid_or_rejected": len(invalid_or_rejected_ids),
        },
        "coverage_ratio": round(len(fully_translated_ids) / len(units), 6) if units else 0.0,
        "missing_sheet_entries": missing_ids,
        "untranslated_unit_ids": untranslated_ids,
        "needs_review_unit_ids": needs_review_ids,
        "invalid_or_rejected_unit_ids": invalid_or_rejected_ids,
        "duplicate_sheet_unit_ids": duplicate_ids,
        "unknown_unit_ids": unknown_ids,
        "out_of_order": out_of_order,
        "source_tampering": source_tampering,
        "missing_rationale_unit_ids": sorted(set(missing_rationale)),
        "integrity_errors": integrity_errors,
        "preservation_warnings": preservation_warnings,
        "outputs": ["bilingual.md", "translation_zh.md", "coverage_report.json"],
        "derivation_policy": "Markdown is generated in ledger order from ledger source/coordinates plus only validated sheet translations. The ledger and sheet are never rewritten by this script.",
        "limitations": "Numeric/citation/equation comparisons are conservative heuristics. A passing audit proves structural coverage and self-consistent hashes, not translation adequacy or visual reading-order correctness.",
    }
    write_json(outdir / "coverage_report.json", report)
    return report, 0 if status in {"complete", "partial"} else 2


def failure_outputs(outdir: Path, exc: Exception) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    message = f"{type(exc).__name__}: {exc}"
    (outdir / "bilingual.md").write_text(f"# 双语来源台账\n\n[审计失败：{message}]\n", encoding="utf-8")
    (outdir / "translation_zh.md").write_text(f"# 中文逐单元译文\n\n[审计失败：{message}]\n", encoding="utf-8")
    write_json(outdir / "coverage_report.json", {"schema_version": SCHEMA_VERSION, "status": "invalid", "integrity_status": "fail", "errors": [message], "manual_takeover": "Repair the ledger/sheet inputs and rerun; do not fabricate missing source units."})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, help="layout_units.json from extract_layout.py")
    parser.add_argument("--sheet", required=True, help="translation_sheet.json array completed by the translator; legacy JSON Lines is accepted")
    parser.add_argument("--outdir", required=True, help="Directory for Markdown and coverage report")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    outdir = Path(args.outdir)
    try:
        report, code = audit(Path(args.ledger), Path(args.sheet), outdir)
        print(json.dumps({"status": report["status"], "coverage_ratio": report["coverage_ratio"], "integrity_errors": len(report["integrity_errors"])}, ensure_ascii=False))
        return code
    except Exception as exc:
        failure_outputs(outdir, exc)
        print(f"audit_coverage: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
