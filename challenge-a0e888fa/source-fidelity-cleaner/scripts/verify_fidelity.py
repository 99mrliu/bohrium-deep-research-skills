#!/usr/bin/env python3
"""Independent artifact checks for fidelity_clean.py; no cleaner imports."""
import argparse
import csv
import hashlib
import json
import sys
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
    args = p.parse_args()
    out = Path(args.output)
    checks = []
    def check(name, ok, detail):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})
    try:
        case = load_json(args.case)
        result = load_json(out / "result.json")
        quality = load_json(out / "quality.json")
        cleaned = load_csv(out / "cleaned.csv")
        archive = load_csv(out / "duplicate_archive.csv")
        quarantine = load_csv(out / "quarantine.csv")
        ledger = [json.loads(line) for line in (out / "cell_ledger.jsonl").read_text(encoding="utf-8").splitlines() if line]
        source = [json.loads(line) for line in (out / "source_cells.jsonl").read_text(encoding="utf-8").splitlines() if line]
        check("case_id", result.get("case_id") == case.get("case_id", case.get("id")), result.get("case_id"))
        required = fields(case.get("output_contract", {}))
        check("contract_fields_present", all(k in result for k in required), {"required": required})
        check("row_conservation", len(cleaned) + len(archive) == quality.get("input_rows"), {"cleaned": len(cleaned), "archive": len(archive), "input": quality.get("input_rows")})
        check("source_cell_count", len(source) == quality.get("input_rows", 0) * quality.get("input_columns", 0), len(source))
        check("quarantine_is_subset", {r.get("__source_row") for r in quarantine} <= {r.get("__source_row") for r in cleaned}, len(quarantine))
        source_by_pos = {(str(x["source_row"]), x["column"]): x["raw"] for x in source}
        raw_ok = True
        for row in cleaned + archive:
            for column, raw in source_by_pos.items():
                if column[0] == str(row.get("__source_row")) and row.get(column[1]) != raw:
                    raw_ok = False
        check("original_columns_unchanged", raw_ok, "all emitted original columns equal source_cells")
        recompute = {}
        for item in ledger:
            col = item["column"]
            slot = recompute.setdefault(col, {"ledger_cells": 0, "missing": 0, "qc": 0, "review": 0})
            slot["ledger_cells"] += 1
            if item.get("action") == "classified_missing":
                slot["missing"] += 1
            slot["qc"] += len(item.get("qc_flags", [])) > 0
            slot["review"] += bool(item.get("issue"))
        field_ok = True
        for col, item in quality.get("fields", {}).items():
            got = recompute.get(col, {})
            if got.get("ledger_cells") != item["input_cells"] or got.get("missing", 0) != item["missing_cells"] or got.get("qc", 0) != item["qc_flagged_cells"]:
                field_ok = False
        check("field_counts_recomputed", field_ok, recompute)
        listed = result.get("artifacts", {})
        hash_ok = all((out / name).is_file() and digest(out / name) == value for name, value in listed.items())
        check("artifact_hashes", hash_ok, len(listed))
        check("status_is_honest", result.get("status") in {"success", "partial", "failed"} and not (result.get("status") == "success" and quality.get("review_items")), result.get("status"))
    except Exception as exc:
        check("readable_artifacts", False, str(exc))
    verdict = {"all_pass": all(x["pass"] for x in checks), "checks": checks}
    (out / "verification.json").write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"all_pass": verdict["all_pass"], "checks": len(checks)}, ensure_ascii=False))
    return 0 if verdict["all_pass"] else 3


if __name__ == "__main__":
    sys.exit(main())
