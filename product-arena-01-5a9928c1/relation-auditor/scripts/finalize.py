#!/usr/bin/env python3
"""Re-audit current records, validate Agent repair provenance, and render outputs.

The baseline report is used only for an optional synthetic/baseline comparison and
finding-ID traceability. Current status always comes from a fresh audit of --records.
No translation text is generated or automatically replaced by this script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from audit_translation import (
    AuditInputError,
    audit_records,
    load_glossary,
    load_records,
    read_record_objects,
    write_json,
)


def _load_json(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AuditInputError(f"{path}: expected a JSON object")
    return value


def _case_id(case: dict | None) -> str | None:
    if not case:
        return None
    for key in ("case_id", "id", "task_id"):
        value = case.get(key)
        if isinstance(value, str) and value.strip():
            return value
    nested = case.get("case")
    if isinstance(nested, dict):
        return _case_id(nested)
    return None


def _contract_names(contract) -> list[str]:
    """Support direct maps, JSON-schema properties, and common fields/required_fields lists."""
    if contract is None:
        return []
    if isinstance(contract, list):
        return _contract_list(contract)
    if not isinstance(contract, dict):
        raise AuditInputError("output_contract must be an object or array")
    if isinstance(contract.get("properties"), dict):
        return [str(key) for key in contract["properties"]]
    for key in ("fields", "required_fields"):
        if key in contract:
            value = contract[key]
            if isinstance(value, dict):
                return [str(name) for name in value]
            if isinstance(value, list):
                return _contract_list(value)
            raise AuditInputError(f"output_contract.{key} must be an object or array")
    return [str(key) for key in contract]


def _contract_list(values: list) -> list[str]:
    names = []
    for item in values:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            name = next((item.get(key) for key in ("name", "key", "field") if item.get(key)), None)
            if not isinstance(name, str):
                raise AuditInputError("output_contract field objects require name, key, or field")
            names.append(name)
        else:
            raise AuditInputError("output_contract fields must be strings or objects")
    return list(dict.fromkeys(names))


def _index(records: list[dict], label: str) -> dict[str, dict]:
    return {record["segment_id"]: record for record in records}


def validate_ledger(
    ledger_path: str | Path | None,
    baseline_records: list[dict] | None,
    final_records: list[dict],
    baseline_report: dict | None,
) -> list[dict]:
    """Require exact whole-segment before/after evidence and log every target change."""
    final_by_id = _index(final_records, "final")
    baseline_by_id = _index(baseline_records or [], "baseline")
    if ledger_path and baseline_records is None:
        raise AuditInputError("--baseline-records is required when --ledger is supplied")
    if baseline_records is not None and set(baseline_by_id) != set(final_by_id):
        raise AuditInputError("Baseline and final records must contain the same segment_id set")
    raw_entries = []
    if ledger_path:
        raw_entries = read_record_objects(ledger_path)
    required = {
        "segment_id", "locator", "source_evidence", "before", "after",
        "rationale", "reviewer", "status",
    }
    changes = []
    changed_ids = set()
    for entry in raw_entries:
        line = entry.pop("_line_number")
        missing = sorted(required - set(entry))
        if missing:
            raise AuditInputError(f"{ledger_path}:{line}: ledger missing {', '.join(missing)}")
        segment_id = entry["segment_id"]
        if segment_id in changed_ids:
            raise AuditInputError(f"{ledger_path}:{line}: duplicate ledger segment_id {segment_id!r}")
        changed_ids.add(segment_id)
        if segment_id not in baseline_by_id or segment_id not in final_by_id:
            raise AuditInputError(f"{ledger_path}:{line}: unknown segment_id {segment_id!r}")
        baseline = baseline_by_id[segment_id]
        final = final_by_id[segment_id]
        if baseline["source"] != final["source"]:
            raise AuditInputError(f"{segment_id}: source text changed between baseline and final records")
        if entry["reviewer"] != "Agent" or entry["status"] != "applied":
            raise AuditInputError(f"{segment_id}: ledger requires reviewer='Agent' and status='applied'")
        for field in ("source_evidence", "before", "after", "rationale"):
            if not isinstance(entry[field], str) or not entry[field].strip():
                raise AuditInputError(f"{segment_id}: ledger {field} must be non-empty text")
        if entry["source_evidence"] not in final["source"]:
            raise AuditInputError(f"{segment_id}: source_evidence is not an exact source substring")
        if entry["before"] != baseline["target"]:
            raise AuditInputError(f"{segment_id}: before must exactly equal the baseline target")
        if entry["after"] != final["target"]:
            raise AuditInputError(f"{segment_id}: after must exactly equal the current final target")
        if entry["before"] == entry["after"]:
            raise AuditInputError(f"{segment_id}: an applied repair must change the target")
        if entry["locator"] != final["locator"]:
            raise AuditInputError(f"{segment_id}: ledger locator must equal the current record locator")
        finding_ids = entry.get("finding_ids", [])
        if not isinstance(finding_ids, list) or not all(isinstance(item, str) for item in finding_ids):
            raise AuditInputError(f"{segment_id}: finding_ids must be an array of strings")
        if baseline_report is not None:
            known = {item["finding_id"] for item in baseline_report.get("findings", [])}
            unknown = sorted(set(finding_ids) - known)
            if unknown:
                raise AuditInputError(f"{segment_id}: unknown baseline finding_ids: {unknown}")
        identity = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        change = {"change_id": "CHG-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16], **entry}
        changes.append(change)

    actual_changes = {
        segment_id for segment_id in baseline_by_id
        if baseline_by_id[segment_id]["target"] != final_by_id[segment_id]["target"]
    }
    unlogged = sorted(actual_changes - changed_ids)
    if unlogged:
        raise AuditInputError(f"Unlogged target changes: {unlogged}")
    changes.sort(key=lambda item: item["segment_id"])
    return changes


def render_markdown(records: list[dict], output_dir: Path) -> None:
    bilingual = ["# Bilingual translation with evidence", ""]
    translation = ["# 中文译文", ""]
    for record in records:
        locator = json.dumps(record["locator"], ensure_ascii=False, sort_keys=True)
        bilingual.extend([
            f"## {record['segment_id']}",
            "",
            f"- Locator: `{locator}`",
            f"- Status: {record['status']}",
            f"- Rationale: {record['rationale']}",
            "",
            "**Source**",
            "",
            record["source"],
            "",
            "**Target**",
            "",
            record["target"] or "[UNTRANSLATED]",
            "",
        ])
        translation.extend([
            f"## {record['segment_id']}",
            "",
            f"定位：`{locator}`",
            "",
            record["target"] or "[未翻译]",
            "",
        ])
    (output_dir / "bilingual.md").write_text("\n".join(bilingual), encoding="utf-8")
    (output_dir / "translation_zh.md").write_text("\n".join(translation), encoding="utf-8")


def _baseline_comparison(baseline_report: dict | None, current: dict) -> dict | None:
    if baseline_report is None:
        return None
    baseline = baseline_report.get("summary", {})
    final = current["summary"]
    baseline_ids = {item["finding_id"] for item in baseline_report.get("findings", [])}
    final_ids = {item["finding_id"] for item in current["findings"]}
    return {
        "scope": "supplied_baseline_and_current_records_only_not_a_platform_benchmark",
        "baseline_findings": baseline.get("findings_total", 0),
        "final_findings": final["findings_total"],
        "finding_reduction": baseline.get("findings_total", 0) - final["findings_total"],
        "baseline_hard_failures": baseline.get("hard_failures", 0),
        "final_hard_failures": final["hard_failures"],
        "hard_failure_reduction": baseline.get("hard_failures", 0) - final["hard_failures"],
        "resolved_baseline_finding_ids": sorted(baseline_ids - final_ids),
        "new_final_finding_ids": sorted(final_ids - baseline_ids),
    }


def _known_contract_value(name: str, result: dict) -> tuple[bool, object]:
    aliases = {
        "uncertainties": "uncertainty",
        "changes": "change_records",
        "change_log": "change_log_file",
        "source_locations": "sources",
        "qa": "qa_report",
        "audit_report": "qa_report",
        "bilingual_markdown": "bilingual",
        "translation_markdown": "translation_zh",
    }
    key = aliases.get(name, name)
    if key in result:
        return True, result[key]
    return False, None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--records",
        required=True,
        help="Current final bilingual JSON array (legacy line-delimited JSON is also accepted)",
    )
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--glossary")
    parser.add_argument(
        "--ledger",
        help="Agent-authored repair ledger JSON array (legacy line-delimited JSON is also accepted)",
    )
    parser.add_argument("--baseline-records", help="Required to validate before/after repairs")
    parser.add_argument("--baseline-report", help="Optional comparison only; never reused as final status")
    parser.add_argument("--case-json", help="Actual /input/case.json")
    parser.add_argument("--case-id", help="Actual case_id; must agree with --case-json")
    parser.add_argument(
        "--contract-values",
        help="JSON object supplying values for dynamic output_contract fields not generated here",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        case = _load_json(args.case_json) if args.case_json else None
        inferred_case_id = _case_id(case)
        if args.case_id and inferred_case_id and args.case_id != inferred_case_id:
            raise AuditInputError(
                f"--case-id {args.case_id!r} does not match case.json case_id {inferred_case_id!r}"
            )
        case_id = args.case_id or inferred_case_id
        if not case_id:
            raise AuditInputError("A real case_id is required via --case-id or --case-json")

        records = load_records(args.records)
        glossary = load_glossary(args.glossary)
        # Mandatory fresh audit. The old report cannot suppress any current finding.
        current = audit_records(records, glossary, case_id)
        baseline_records = load_records(args.baseline_records) if args.baseline_records else None
        baseline_report = _load_json(args.baseline_report) if args.baseline_report else None
        if baseline_report and baseline_report.get("case_id") not in (None, case_id):
            raise AuditInputError("Baseline report case_id does not match the current real case_id")
        changes = validate_ledger(args.ledger, baseline_records, records, baseline_report)

        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        write_json(output_dir / "qa_report.json", current)
        render_markdown(records, output_dir)
        write_json(output_dir / "change_log.json", changes)

        result = {
            "case_id": case_id,
            "skill": "relation-auditor",
            "status": "success",
            "records_total": len(records),
            "qa_report": "qa_report.json",
            "bilingual": "bilingual.md",
            "translation_zh": "translation_zh.md",
            "change_log_file": "change_log.json",
            "change_records": [change["change_id"] for change in changes],
            "sources": [
                {"segment_id": record["segment_id"], "locator": record["locator"]}
                for record in records
            ],
            "uncertainty": [
                {
                    "segment_id": item["segment_id"],
                    "finding_id": item["finding_id"],
                    "message": item["message"],
                    "locator": item["locator"],
                }
                for item in current["findings"] if item["review_required"]
            ],
            "summary": current["summary"],
            "comparison": _baseline_comparison(baseline_report, current),
            "contract_missing_fields": [],
        }
        status_reasons = []
        if current["summary"]["hard_failures"]:
            status_reasons.append("unresolved hard failures in the fresh audit")
        if current["summary"]["manual_review_open"]:
            status_reasons.append("unresolved semantic or uncertainty reviews")

        supplied = _load_json(args.contract_values) if args.contract_values else {}
        generated_fields = set(result)
        collisions = sorted(generated_fields & set(supplied))
        if collisions:
            raise AuditInputError(
                "contract values may not override generated evidence/status fields: " + ", ".join(collisions)
            )
        result.update(supplied)
        contract = case.get("output_contract") if case else None
        contract_names = _contract_names(contract)
        missing = []
        for name in contract_names:
            present, value = _known_contract_value(name, result)
            if not present or value is None:
                missing.append(name)
                result[name] = None
        result["output_contract_fields"] = contract_names
        result["contract_missing_fields"] = missing
        if missing:
            status_reasons.append("dynamic output_contract fields need Agent values: " + ", ".join(missing))
        if result.get("case_id") != case_id:
            raise AuditInputError("contract values may not replace or alter the real case_id")
        if status_reasons:
            result["status"] = "partial"
        result["status_reasons"] = status_reasons
        write_json(output_dir / "result.json", result)
    except (AuditInputError, OSError, json.JSONDecodeError) as exc:
        print(f"relation-auditor finalize: {exc}", file=sys.stderr)
        return 2

    print(
        f"Finalized {args.output_dir} with status={result['status']}; "
        f"fresh findings={result['summary']['findings_total']}, "
        f"hard failures={result['summary']['hard_failures']}."
    )
    return 1 if result["status"] == "partial" else 0


if __name__ == "__main__":
    raise SystemExit(main())
