#!/usr/bin/env python3
"""Independent artifact and arithmetic checks for fidelity_clean.py.

This verifier deliberately does not import the cleaner. It re-reads emitted
artifacts and re-computes counts, duplicate dispositions and affine arithmetic
from the cell ledger. Optional --table/--rules add byte and rule-hash checks.
"""
import argparse
import csv
import hashlib
import json
import sys
import traceback
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def fields(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), (dict, list)):
            return fields(contract["properties"])
        if "fields" in contract:
            return fields(contract["fields"])
        if contract.get("type") == "object" and ("required" in contract or "additionalProperties" in contract):
            return []
        return [k for k in contract if k not in {"type", "properties", "required", "items", "additionalProperties", "$schema"}]
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get("name", x.get("field", x.get("key", x.get("id")))) for x in contract if isinstance(x, str) or isinstance(x, dict)]
    return []


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--case", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--table", help="original table; enables byte-hash verification")
    p.add_argument("--rules", help="rules used for the run; enables rule-hash verification")
    args = p.parse_args()
    out = Path(args.output)
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    try:
        case = load_json(args.case)
        result = load_json(out / "result.json")
        quality = load_json(out / "quality.json")
        manifest = load_json(out / "run_manifest.json")
        cleaned = load_csv(out / "cleaned.csv")
        archive = load_csv(out / "duplicate_archive.csv")
        quarantine = load_csv(out / "quarantine.csv")
        dedupe_report = load_json(out / "dedupe_report.json")
        ledger = [json.loads(line) for line in (out / "cell_ledger.jsonl").read_text(encoding="utf-8").splitlines() if line]
        source = [json.loads(line) for line in (out / "source_cells.jsonl").read_text(encoding="utf-8").splitlines() if line]
        check("case_id", result.get("case_id") == case.get("case_id", case.get("id")), result.get("case_id"))
        required = fields(case.get("output_contract", {}))
        check("contract_fields_present", all(k in result for k in required), {"required": required})
        check("row_conservation", len(cleaned) + len(archive) == quality.get("input_rows"), {"cleaned": len(cleaned), "archive": len(archive), "input": quality.get("input_rows")})
        check("source_cell_count", len(source) == quality.get("input_rows", 0) * quality.get("input_columns", 0), len(source))
        source_by_pos = {(str(x["source_row"]), x["column"]): x["raw"] for x in source}
        check("source_cells_unique", len(source_by_pos) == len(source), len(source))
        check("quarantine_is_subset", {r.get("__source_row") for r in quarantine} <= {r.get("__source_row") for r in cleaned}, len(quarantine))
        raw_ok = True
        for row in cleaned + archive:
            for (source_row, column), raw in source_by_pos.items():
                if source_row == str(row.get("__source_row")) and row.get(column) != raw:
                    raw_ok = False
        check("original_columns_unchanged", raw_ok, "all emitted original columns equal source_cells")

        recompute = {}
        arithmetic_errors = []
        ledger_by_pos = {}
        for item in ledger:
            col = item["column"]
            slot = recompute.setdefault(col, {"ledger_cells": 0, "missing": 0, "lod": 0, "invalid": 0, "qc": 0, "review": 0, "converted": 0})
            slot["ledger_cells"] += 1
            slot["missing"] += item.get("action") == "classified_missing"
            slot["lod"] += bool(item.get("lod"))
            slot["invalid"] += item.get("action") == "quarantined_value"
            slot["qc"] += bool(item.get("qc_flags"))
            slot["review"] += bool(item.get("issue"))
            slot["converted"] += item.get("action") == "converted"
            ledger_by_pos[(str(item["source_row"]), col)] = item
            if item.get("action") in {"parsed", "converted"}:
                try:
                    scale = Decimal(item["scale"])
                    offset = Decimal(item["offset"])
                    for component, raw_number in item.get("source_components", {}).items():
                        affine = component in {"center", "low", "high"} and item.get("metadata", {}).get(component, {}).get("offset_applied", False)
                        expected = Decimal(raw_number) * scale + (offset if affine else Decimal(0))
                        observed = Decimal(item["converted_components"][component])
                        if expected != observed:
                            arithmetic_errors.append([item["source_row"], col, component, str(expected), str(observed)])
                    converted = item.get("converted_components", {})
                    if "low" in converted and "high" in converted and Decimal(converted["low"]) > Decimal(converted["high"]):
                        arithmetic_errors.append([item["source_row"], col, "inverted_interval"])
                    if "pm" in converted and Decimal(converted["pm"]) < 0:
                        arithmetic_errors.append([item["source_row"], col, "negative_pm"])
                    if not item.get("lod") and item.get("normalized") != item["converted_components"].get("center", ""):
                        arithmetic_errors.append([item["source_row"], col, "derived_value_mismatch"])
                    limits = item.get("qc_limits", {})
                    values = [Decimal(converted[k]) for k in ("center", "low", "high") if k in converted]
                    flags = []
                    if values and not item.get("lod"):
                        if "min" in limits and any(v < Decimal(str(limits["min"])) for v in values):
                            flags.append("below_min")
                        if "max" in limits and any(v > Decimal(str(limits["max"])) for v in values):
                            flags.append("above_max")
                    if flags != item.get("qc_flags"):
                        arithmetic_errors.append([item["source_row"], col, "qc_mismatch", flags, item.get("qc_flags")])
                except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
                    arithmetic_errors.append([item["source_row"], col, "arithmetic_error", str(exc)])
        check("affine_arithmetic_and_qc_recomputed", not arithmetic_errors, arithmetic_errors)
        field_ok = True
        for col, item in quality.get("fields", {}).items():
            got = recompute.get(col, {})
            expected = {"ledger_cells": item["input_cells"], "missing": item["missing_cells"], "lod": item["lod_cells"], "invalid": item["invalid_cells"], "qc": item["qc_flagged_cells"], "review": item["review_cells"], "converted": item["converted_cells"]}
            if any(got.get(key) != value for key, value in expected.items()):
                field_ok = False
        check("field_counts_recomputed", field_ok, recompute)
        configured_positions = {(str(item["source_row"]), column) for item in ledger for column in [item["column"]]}
        check("ledger_covers_configured_source_cells", set(ledger_by_pos) == configured_positions and len(ledger_by_pos) == sum(x["input_cells"] for x in quality.get("fields", {}).values()), {"ledger": len(ledger_by_pos), "configured": sum(x["input_cells"] for x in quality.get("fields", {}).values())})

        derived_ok = True
        for row in cleaned + archive:
            pos = str(row.get("__source_row"))
            for column in quality.get("fields", {}):
                item = ledger_by_pos.get((pos, column))
                if item is None:
                    derived_ok = False
                    continue
                if item.get("action") == "classified_missing" and (row.get(column + "__value", "") or row.get(column + "__status") != "missing:" + str(item.get("reason"))):
                    derived_ok = False
                if item.get("action") == "quarantined_value" and not row.get(column + "__review"):
                    derived_ok = False
                if item.get("action") in {"parsed", "converted"} and row.get(column + "__value") != item.get("normalized"):
                    derived_ok = False
        check("derived_columns_match_ledger", derived_ok, "cleaned and archive rows")

        archived_statuses = {"exact_archived", "normalized_duplicate_archived"}
        duplicate_ok = all(r.get("__duplicate_status") in archived_statuses for r in archive)
        duplicate_ok &= all(r.get("__duplicate_status") not in archived_statuses for r in cleaned)
        duplicate_ok &= quality.get("archived_exact_duplicate_rows") == len(archive)
        report_ok = True
        rows_by_id = {str(r.get("__source_row")): r for r in cleaned + archive}
        for group in dedupe_report:
            members = group.get("source_rows", [])
            if any(str(row) not in rows_by_id for row in members):
                report_ok = False
            if group.get("decision") == "archive_redundant":
                if str(group.get("kept_source_row")) not in {str(x) for x in members}:
                    report_ok = False
                if sum(rows_by_id[str(x)].get("__duplicate_status") in archived_statuses for x in members) != len(members) - 1:
                    report_ok = False
        check("duplicate_dispositions_recomputed", duplicate_ok and report_ok, {"archive": len(archive), "groups": len(dedupe_report)})
        listed = result.get("artifacts", {})
        hash_ok = all((out / name).is_file() and digest(out / name) == value for name, value in listed.items())
        check("artifact_hashes", hash_ok, len(listed))
        check("status_is_honest", result.get("status") in {"success", "partial", "failed"} and not (result.get("status") == "success" and quality.get("review_items")), result.get("status"))
        if args.table:
            check("input_bytes_match_manifest", digest(args.table) == manifest.get("input", {}).get("sha256"), manifest.get("input", {}).get("sha256"))
        if args.rules:
            check("rules_bytes_match_manifest", digest(args.rules) == manifest.get("rules_sha256"), manifest.get("rules_sha256"))
        if args.table or args.rules:
            check("input_and_rules_verified", True, {"table": bool(args.table), "rules": bool(args.rules)})
    except Exception as exc:
        traceback.print_exc()
        check("readable_artifacts", False, str(exc))
    verdict = {"all_pass": all(x["pass"] for x in checks), "checks": checks}
    (out / "verification.json").write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"all_pass": verdict["all_pass"], "checks": len(checks)}, ensure_ascii=False))
    return 0 if verdict["all_pass"] else 3


if __name__ == "__main__":
    sys.exit(main())
