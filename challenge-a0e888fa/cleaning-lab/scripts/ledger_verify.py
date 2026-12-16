#!/usr/bin/env python3
"""Independently reconstruct and verify generic cleaning-lab artifacts.

This file intentionally has no import from ledger_clean.py.  Input CSV bytes and
external JSON rules, rather than ledgers or reports, are the source of truth.
"""
from __future__ import annotations

import argparse
import csv
import decimal
import hashlib
import json
import sys
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


KNOWN_FIELDS = {
    "cleaned_csv": "cleaned.csv",
    "cell_ledger": "cell_ledger.jsonl",
    "row_ledger": "row_ledger.json",
    "duplicate_archive": "duplicate_archive.csv",
    "quarantine": "quarantine.csv",
    "quality_report_json": "quality_report.json",
    "quality_report_md": "quality_report.md",
    "run_manifest": "run_manifest.json",
    "result": "result.json",
    "verification": "verification.json",
}
HASHED_FILES = [
    "cleaned.csv", "cell_ledger.jsonl", "row_ledger.json",
    "duplicate_archive.csv", "quarantine.csv", "quality_report.json",
    "quality_report.md",
]


def checked_at():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def json_read(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def json_write(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def csv_read(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames, list(reader)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite_decimal(text, label):
    require(isinstance(text, str), label + " must be a string")
    try:
        number = Decimal(text)
    except decimal.InvalidOperation:
        raise ValueError(label + " is invalid: " + text)
    require(number.is_finite(), label + " must be finite")
    return number


def multiply_exactly(number, factor):
    with decimal.localcontext() as context:
        context.prec = max(28, len(number.as_tuple().digits) + len(factor.as_tuple().digits) + 2)
        return number * factor


def key_text(source, key_columns):
    components = [unicodedata.normalize("NFKC", source[column].strip()).casefold() for column in key_columns]
    return json.dumps(components, ensure_ascii=False, separators=(",", ":"))


def requested_fields(contract):
    result = []

    def append(name):
        require(isinstance(name, str) and bool(name), "invalid empty output contract field")
        require(name not in result, "duplicate output contract field: " + name)
        result.append(name)

    def entry(item, fallback=None, mapping=False):
        if mapping:
            if isinstance(item, dict):
                append(item.get("field", item.get("name", fallback)))
            else:
                append(fallback)
            return
        if isinstance(item, str):
            append(item)
        elif isinstance(item, dict):
            candidate = item.get("field", item.get("name", fallback))
            if candidate is None and fallback is None and len(item) == 1:
                candidate = next(iter(item))
            append(candidate)
        else:
            raise ValueError("output contract entries must be strings or objects")

    if isinstance(contract, list):
        for item in contract:
            entry(item)
    elif isinstance(contract, dict):
        require(not ("fields" in contract and "properties" in contract), "ambiguous fields and properties")
        if "fields" in contract or "properties" in contract:
            body = contract.get("fields", contract.get("properties"))
            if isinstance(body, list):
                for item in body:
                    entry(item)
            elif isinstance(body, dict):
                for name, specification in body.items():
                    entry(specification, name, True)
            else:
                raise ValueError("fields/properties must be an object or array")
        elif "field" in contract or "name" in contract:
            entry(contract)
        else:
            for name, specification in contract.items():
                entry(specification, name, True)
    else:
        raise ValueError("output_contract must be an object or array")
    return result


def check_rules(rules):
    require(isinstance(rules, dict) and isinstance(rules.get("columns"), dict) and bool(rules["columns"]), "columns must be a nonempty object")
    columns = rules["columns"]
    derived = {"row_id", "normalized_key", "duplicate_status"}
    for name, specification in columns.items():
        require(bool(name) and isinstance(specification, dict), "invalid column specification")
        require(specification.get("type") in ("string", "decimal", "datetime"), "invalid type for " + name)
        if specification["type"] != "decimal":
            require(set(specification) == {"type"}, "non-decimal specification has unsupported keys: " + name)
            continue
        require(not set(specification) - {"type", "missing_tokens", "conversion", "ranges"}, "unsupported decimal keys for " + name)
        derived.update((name + "__status", name + "__conversion", name + "__qc"))
        tokens = specification.get("missing_tokens", {})
        require(isinstance(tokens, dict), "missing_tokens must be an object for " + name)
        for token, reason in tokens.items():
            require(isinstance(token, str) and isinstance(reason, str) and bool(reason), "invalid missing token/reason for " + name)
        conversion = specification.get("conversion")
        if conversion is not None:
            require(isinstance(conversion, dict), "conversion must be an object for " + name)
            require(not set(conversion) - {"from_unit", "to_unit", "multiplier", "unit_column"}, "unsupported conversion keys for " + name)
            require({"from_unit", "to_unit", "multiplier"} <= set(conversion), "incomplete conversion for " + name)
            require(isinstance(conversion["from_unit"], str) and bool(conversion["from_unit"]), "invalid from_unit for " + name)
            require(isinstance(conversion["to_unit"], str) and bool(conversion["to_unit"]), "invalid to_unit for " + name)
            finite_decimal(conversion["multiplier"], "multiplier for " + name)
        ranges = specification.get("ranges", {})
        require(isinstance(ranges, dict) and not set(ranges) - {"physical", "qc"}, "invalid ranges for " + name)
        for category, bounds in ranges.items():
            require(isinstance(bounds, dict) and not set(bounds) - {"min", "max"}, "invalid range for " + name + "." + category)
            for side in bounds:
                finite_decimal(bounds[side], "bound for " + name + "." + category + "." + side)
            if "min" in bounds and "max" in bounds:
                require(Decimal(bounds["min"]) <= Decimal(bounds["max"]), "reversed range for " + name + "." + category)
    require(not set(columns) & derived, "source/generated column collision")
    for name, specification in columns.items():
        conversion = specification.get("conversion") if specification["type"] == "decimal" else None
        if conversion and "unit_column" in conversion:
            unit = conversion["unit_column"]
            require(unit in columns and columns[unit]["type"] == "string", "invalid unit_column for " + name)
    duplicates = rules.get("duplicates")
    require(isinstance(duplicates, dict), "duplicates must be an object")
    required = {"key_columns", "payload_columns", "normalization", "keep", "exact_payload", "conflicting"}
    require(set(duplicates) == required, "duplicate configuration keys differ")
    require(duplicates["normalization"] == ["trim", "NFKC", "casefold"], "normalization must be trim/NFKC/casefold")
    require(duplicates["keep"] == "earliest_source_row", "keep policy differs")
    require(duplicates["exact_payload"] == "archive", "exact payload policy differs")
    require(duplicates["conflicting"] == "quarantine_retain_all", "conflict policy differs")
    for option in ("key_columns", "payload_columns"):
        values = duplicates[option]
        require(isinstance(values, list) and bool(values), option + " must be a nonempty array")
        require(all(isinstance(value, str) for value in values), option + " values must be strings")
        require(len(values) == len(set(values)) and all(value in columns for value in values), option + " references invalid columns")
    return columns, duplicates


def iso_datetime(value, column, row_id):
    text = value.strip()
    require(bool(text), "empty datetime at " + row_id + "." + column)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        raise ValueError("invalid ISO datetime at " + row_id + "." + column)


def md_text(value):
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def recompute_report(case_id, input_hash, cleaned, archived, quarantined, decimals):
    rows = cleaned + archived
    totals = {
        "input_rows": len(rows), "cleaned_rows": len(cleaned),
        "duplicate_archive_rows": len(archived), "quarantine_rows": len(quarantined),
        "unique_rows": sum(row["duplicate_status"] == "unique" for row in rows),
        "kept_rows": sum(row["duplicate_status"] == "kept" for row in rows),
        "exact_duplicate_rows": len(archived),
        "exact_duplicate_groups": len({row["normalized_key"] for row in archived}),
        "conflicting_duplicate_rows": sum(row["duplicate_status"] == "conflict_quarantined" for row in rows),
        "quarantine_groups": len({row["normalized_key"] for row in quarantined}),
        "qc_flagged_cells": 0,
    }
    per_field = {}
    for column in decimals:
        field = {
            "observed": 0, "missing_total": 0, "missing_reasons": {}, "observed_zero": 0,
            "conversions": {"converted": 0, "unchanged": 0, "not_configured": 0, "not_applicable": 0},
            "range_flags": {"physical_out_of_range": 0, "qc_out_of_range": 0, "flagged_cells": 0, "pass": 0, "not_applicable": 0},
        }
        for row in rows:
            conversion = row[column + "__conversion"]
            require(conversion in field["conversions"], "unknown emitted conversion state")
            field["conversions"][conversion] += 1
            if row[column] == "":
                field["missing_total"] += 1
                label = row[column + "__status"]
                field["missing_reasons"][label] = field["missing_reasons"].get(label, 0) + 1
            else:
                field["observed"] += 1
                if Decimal(row[column]) == 0:
                    field["observed_zero"] += 1
            qc = row[column + "__qc"]
            if qc in ("pass", "not_applicable"):
                field["range_flags"][qc] += 1
            else:
                flags = qc.split("|")
                require(flags and all(flag in ("physical_out_of_range", "qc_out_of_range") for flag in flags), "unknown emitted QC state")
                field["range_flags"]["flagged_cells"] += 1
                totals["qc_flagged_cells"] += 1
                for flag in flags:
                    field["range_flags"][flag] += 1
        field["missing_reasons"] = {key: field["missing_reasons"][key] for key in sorted(field["missing_reasons"])}
        per_field[column] = field
    conservation = {
        "equation": "input_rows = cleaned_rows + duplicate_archive_rows",
        "input_rows": len(rows), "cleaned_rows": len(cleaned),
        "duplicate_archive_rows": len(archived), "quarantine_rows": len(quarantined),
        "holds": len(rows) == len(cleaned) + len(archived),
        "quarantine_is_subset": {row["row_id"] for row in quarantined} <= {row["row_id"] for row in cleaned},
    }
    return {
        "case_id": case_id, "input_sha256": input_hash,
        "generated_from": ["cleaned.csv", "duplicate_archive.csv", "quarantine.csv"],
        "metrics": totals, "fields": per_field, "row_conservation": conservation,
        "notes": [
            "Canonical field metrics count cleaned plus archived rows exactly once; quarantine is a non-additive subset of cleaned.",
            "Observed zero is not missing. Missing tokens acquire only their explicitly declared reason.",
            "Ranges are inclusive and evaluated after conversion; flags never remove rows.",
            "Exact duplicates are excluded from cleaned.csv and archived; conflicting duplicates remain in cleaned.csv and are copied to quarantine.csv.",
        ],
    }


def render_markdown(report):
    conservation = report["row_conservation"]
    lines = [
        "# Quality report", "",
        "- Case: `" + str(report["case_id"]).replace("`", "\\`") + "`",
        "- Input SHA-256: `" + report["input_sha256"] + "`",
        "- Row conservation: `" + conservation["equation"] + "` — " + ("PASS" if conservation["holds"] else "FAIL"),
        "- Quarantine is a non-additive subset of cleaned: " + ("PASS" if conservation["quarantine_is_subset"] else "FAIL"),
        "", "## Global and duplicate metrics", "", "| Metric | Count |", "|---|---:|",
    ]
    for key, value in report["metrics"].items():
        lines.append("| " + md_text(key) + " | " + str(value) + " |")
    for column, field in report["fields"].items():
        lines.extend([
            "", "## Decimal field: " + md_text(column), "", "| Category | Metric | Count |", "|---|---|---:|",
            "| field | observed | " + str(field["observed"]) + " |",
            "| field | missing_total | " + str(field["missing_total"]) + " |",
        ])
        for reason, count in field["missing_reasons"].items():
            lines.append("| missing reason | " + md_text(reason) + " | " + str(count) + " |")
        lines.append("| field | observed_zero | " + str(field["observed_zero"]) + " |")
        for state, count in field["conversions"].items():
            lines.append("| conversion | " + md_text(state) + " | " + str(count) + " |")
        for flag, count in field["range_flags"].items():
            lines.append("| range/QC | " + md_text(flag) + " | " + str(count) + " |")
    lines.extend(["", "## Interpretation", ""] + ["- " + note for note in report["notes"]])
    return "\n".join(lines) + "\n"


def reconstruct(source_rows, columns, duplicate_rules):
    decimals = [name for name, specification in columns.items() if specification["type"] == "decimal"]
    fields = list(columns) + ["row_id", "normalized_key", "duplicate_status"]
    for name in decimals:
        fields.extend((name + "__status", name + "__conversion", name + "__qc"))
    all_items = []
    by_key = {}
    for number, source in enumerate(source_rows, 1):
        row_id = "r%06d" % number
        row = dict(source)
        states = {}
        unit_targets = {}
        for column in decimals:
            specification = columns[column]
            token = source[column].strip()
            missing_reason = specification.get("missing_tokens", {}).get(token)
            conversion_state = "not_applicable"
            flags = []
            if missing_reason is not None:
                state = missing_reason
                row[column] = ""
            else:
                state = "observed"
                number_value = finite_decimal(token, "observed decimal at " + row_id + "." + column)
                conversion = specification.get("conversion")
                if conversion is None:
                    conversion_state = "not_configured"
                else:
                    factor = Decimal(conversion["multiplier"])
                    unit_column = conversion.get("unit_column")
                    if unit_column is None:
                        number_value = multiply_exactly(number_value, factor)
                        conversion_state = "converted"
                    else:
                        unit = source[unit_column]
                        if unit == conversion["from_unit"]:
                            number_value = multiply_exactly(number_value, factor)
                            conversion_state = "converted"
                            unit_targets.setdefault(unit_column, set()).add(conversion["to_unit"])
                        elif unit == conversion["to_unit"]:
                            conversion_state = "unchanged"
                        else:
                            raise ValueError("unsupported unit at " + row_id + "." + unit_column)
                row[column] = format(number_value, "f")
                for category in ("physical", "qc"):
                    bounds = specification.get("ranges", {}).get(category, {})
                    if ("min" in bounds and number_value < Decimal(bounds["min"])) or ("max" in bounds and number_value > Decimal(bounds["max"])):
                        flags.append(category + "_out_of_range")
            states[column] = {
                "status": state, "conversion": conversion_state, "qc_flags": flags,
                "qc": "|".join(flags) if flags else ("pass" if missing_reason is None else "not_applicable"),
            }
        for unit_column, targets in unit_targets.items():
            require(len(targets) == 1, "conflicting shared unit targets at " + row_id)
            row[unit_column] = next(iter(targets))
        for column, specification in columns.items():
            if specification["type"] == "datetime":
                iso_datetime(source[column], column, row_id)
        key = key_text(source, duplicate_rules["key_columns"])
        row.update(row_id=row_id, normalized_key=key, duplicate_status="pending")
        for column in decimals:
            row[column + "__status"] = states[column]["status"]
            row[column + "__conversion"] = states[column]["conversion"]
            row[column + "__qc"] = states[column]["qc"]
        item = (source, row, states)
        all_items.append(item)
        by_key.setdefault(key, []).append(item)

    archived = []
    quarantined = []
    for members in by_key.values():
        if len(members) == 1:
            members[0][1]["duplicate_status"] = "unique"
            continue
        payload_columns = duplicate_rules["payload_columns"]
        payloads = {json.dumps([member[0][column] for column in payload_columns], ensure_ascii=False) for member in members}
        if len(payloads) > 1:
            for member in members:
                member[1]["duplicate_status"] = "conflict_quarantined"
                quarantined.append(member[1])
        else:
            members[0][1]["duplicate_status"] = "kept"
            for member in members[1:]:
                member[1]["duplicate_status"] = "exact_duplicate_archived"
                archived.append(member[1])
    archived.sort(key=lambda row: row["row_id"])
    quarantined.sort(key=lambda row: row["row_id"])
    cleaned = [item[1] for item in all_items if item[1]["duplicate_status"] != "exact_duplicate_archived"]

    expected_cells = []
    expected_rows = []
    for source, row, states in all_items:
        number = int(row["row_id"][1:])
        expected_rows.append({
            "row_id": row["row_id"], "source_row_number": number + 1,
            "normalized_key": row["normalized_key"], "duplicate_status": row["duplicate_status"],
            "fields": {column: {"status": states[column]["status"], "conversion": states[column]["conversion"], "qc": states[column]["qc"]} for column in decimals},
        })
        for column in columns:
            if column in states:
                state = states[column]
                if state["conversion"] == "not_applicable":
                    action = "missing:" + state["status"]
                elif state["conversion"] == "converted":
                    action = "unit_conversion"
                else:
                    action = "decimal_normalization"
                status = state["status"]
                conversion = state["conversion"]
                flags = state["qc_flags"]
            else:
                if source[column] != row[column]:
                    action = "unit_conversion"
                elif column in duplicate_rules["key_columns"]:
                    action = "key_normalized_separately"
                else:
                    action = "unchanged"
                status = "not_applicable"
                conversion = "not_applicable"
                flags = []
            expected_cells.append({
                "row_id": row["row_id"], "source_row_number": number + 1,
                "column": column, "before": source[column], "after": row[column], "action": action,
                "status": status, "conversion": conversion, "qc_flags": flags,
                "normalized_key": row["normalized_key"] if column in duplicate_rules["key_columns"] else None,
                "duplicate_status": row["duplicate_status"],
            })
    return fields, decimals, cleaned, archived, quarantined, expected_cells, expected_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case")
    parser.add_argument("--table", required=True)
    parser.add_argument("--rules", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--result", help="result.json to mark failed on mismatch or passed on success")
    args = parser.parse_args()
    table = Path(args.table).resolve()
    rules_path = Path(args.rules).resolve()
    case_path = Path(args.case).resolve() if args.case else None
    output = Path(args.output).resolve()
    result_path = Path(args.result).resolve() if args.result else None
    output.mkdir(parents=True, exist_ok=True)
    checks = []
    mismatches = []

    def check(name, condition, detail=""):
        condition = bool(condition)
        checks.append({"check": name, "status": "passed" if condition else "failed", "detail": detail})
        if not condition:
            mismatches.append(name + ((": " + detail) if detail else ""))

    input_hash = digest(table)
    try:
        case = json_read(case_path) if case_path else {}
        require(isinstance(case, dict), "case must be an object")
        case_id = case.get("case_id", "synthetic-local")
        require(isinstance(case_id, str) and bool(case_id), "invalid case_id")
        contract = case.get("output_contract", {})
        fields_requested = requested_fields(contract)
        unmapped = [name for name in fields_requested if name not in KNOWN_FIELDS]
        if case.get("input_sha256") is not None:
            check("case input_sha256", str(case["input_sha256"]).lower() == input_hash)
        rules = json_read(rules_path)
        columns, duplicate_rules = check_rules(rules)
        header, sources = csv_read(table)
        check("input header/order", header == list(columns), str(header))
        require(header == list(columns), "cannot reconstruct with mismatched input header")
        for source in sources:
            require(None not in source and all(value is not None for value in source.values()), "malformed source CSV")
        expected_header, decimals, expected_clean, expected_archive, expected_quarantine, expected_cells, expected_rows = reconstruct(sources, columns, duplicate_rules)
        actual_csvs = {}
        for filename, wanted in (("cleaned.csv", expected_clean), ("duplicate_archive.csv", expected_archive), ("quarantine.csv", expected_quarantine)):
            try:
                actual_header, actual_rows = csv_read(output / filename)
                actual_csvs[filename] = actual_rows
                check(filename + " generated header", actual_header == expected_header, str(actual_header))
                check(filename + " independent row/membership reconstruction", actual_rows == wanted, "expected %d rows, got %d" % (len(wanted), len(actual_rows)))
            except Exception as exc:
                actual_csvs[filename] = []
                check(filename + " readable", False, str(exc))
        check("row conservation equation", len(sources) == len(expected_clean) + len(expected_archive))
        check("quarantine non-additive subset", all(row in expected_clean for row in expected_quarantine))
        check("quarantine contains exactly all conflicts", len(expected_quarantine) == sum(row["duplicate_status"] == "conflict_quarantined" for row in expected_clean))
        check("archive contains exactly excluded exact duplicates", len(expected_archive) == len(sources) - len(expected_clean))
        try:
            with (output / "cell_ledger.jsonl").open(encoding="utf-8") as handle:
                actual_cells = [json.loads(line) for line in handle if line.strip()]
            check("cell ledger independent reconstruction", actual_cells == expected_cells, "expected %d cells, got %d" % (len(expected_cells), len(actual_cells)))
        except Exception as exc:
            check("cell ledger readable", False, str(exc))
        try:
            check("row ledger independent reconstruction", json_read(output / "row_ledger.json") == expected_rows)
        except Exception as exc:
            check("row ledger readable", False, str(exc))

        expected_report = recompute_report(case_id, input_hash, expected_clean, expected_archive, expected_quarantine, decimals)
        try:
            actual_report = recompute_report(case_id, input_hash, actual_csvs["cleaned.csv"], actual_csvs["duplicate_archive.csv"], actual_csvs["quarantine.csv"], decimals)
            check("metrics independently recomputed from emitted CSVs", actual_report == expected_report)
            check("quality JSON equals emitted-artifact recomputation", json_read(output / "quality_report.json") == actual_report)
            expected_md = render_markdown(actual_report)
            check("quality Markdown equals emitted-artifact recomputation", (output / "quality_report.md").read_text(encoding="utf-8") == expected_md)
        except Exception as exc:
            check("quality reports independently readable/recomputable", False, str(exc))

        expected_hashes = {}
        try:
            manifest = json_read(output / "run_manifest.json")
            rules_hash = digest(rules_path)
            expected_sources = {
                "table": {"path": str(table), "sha256": input_hash},
                "rules": {"path": str(rules_path), "sha256": rules_hash},
                "case": {"path": str(case_path), "sha256": digest(case_path)} if case_path else None,
            }
            check("manifest case", manifest.get("case_id") == case_id)
            check("manifest sources", manifest.get("sources") == expected_sources)
            check("manifest input hash", manifest.get("input_sha256") == input_hash)
            check("manifest rules hash", manifest.get("rules_sha256") == rules_hash)
            snapshot_name = manifest.get("input_snapshot")
            require(isinstance(snapshot_name, str) and bool(snapshot_name), "manifest snapshot path is missing")
            snapshot = Path(snapshot_name)
            snapshot_ok = manifest.get("snapshot_sha256") == input_hash
            snapshot_detail = "declared snapshot hash matches; scratch snapshot is not retained"
            if snapshot.is_file():
                snapshot_ok = snapshot_ok and digest(snapshot) == input_hash
                snapshot_detail = "retained snapshot bytes and declared hash match"
            check("manifest snapshot hash/retained bytes", snapshot_ok, snapshot_detail)
            for name in HASHED_FILES:
                expected_hashes[name] = digest(output / name)
                check("manifest output hash: " + name, manifest.get("outputs", {}).get(name) == expected_hashes[name])
            expected_hashes["run_manifest.json"] = digest(output / "run_manifest.json")
            check("manifest changes", manifest.get("changes") == {
                "metrics": expected_report["metrics"],
                "exact_duplicates_excluded_from_cleaned": True,
                "conflicting_duplicates_retained_in_cleaned": True,
            })
            check("manifest uncertainty retained", isinstance(manifest.get("uncertainty"), list) and bool(manifest["uncertainty"]))
        except Exception as exc:
            check("manifest readable/recomputable", False, str(exc))

        if result_path:
            try:
                result = json_read(result_path)
                expected_status = "partial" if expected_report["metrics"]["conflicting_duplicate_rows"] or expected_report["metrics"]["qc_flagged_cells"] or unmapped else "success"
                check("result success/partial status", result.get("status") == expected_status, str(result.get("status")))
                check("result case_id", result.get("case_id") == case_id)
                check("result input hash", result.get("input_sha256") == input_hash)
                check("result raw output contract", result.get("output_contract") == contract)
                check("result unmapped fields", result.get("unmapped_output_contract_fields") == unmapped)
                for name in fields_requested:
                    check("result contract field: " + name, result.get(name) == KNOWN_FIELDS.get(name))
                check("result sources", result.get("sources") == expected_sources)
                check("result changes", result.get("changes") == manifest.get("changes"))
                check("result artifact hashes", result.get("artifact_sha256") == expected_hashes)
                check("result uncertainty retained", isinstance(result.get("uncertainty"), list) and bool(result["uncertainty"]))
                check("result counts", result.get("row_count") == len(sources) and result.get("cleaned_row_count") == len(expected_clean) and result.get("duplicate_archive_row_count") == len(expected_archive) and result.get("quarantine_row_count") == len(expected_quarantine))
            except Exception as exc:
                check("result readable/recomputable", False, str(exc))
    except Exception as exc:
        check("independent reconstruction", False, str(exc))

    report = {
        "status": "failed" if mismatches else "passed", "checked_at": checked_at(),
        "input_sha256": input_hash, "checks": checks, "mismatches": mismatches,
    }
    verification_path = output / "verification.json"
    json_write(verification_path, report)
    if result_path:
        try:
            result = json_read(result_path)
            if mismatches:
                result["status"] = "failed"
                result["verification_status"] = "failed"
                result["error"] = "independent verification failed; see verification.json"
            else:
                # A successful verification never upgrades partial to success.
                result["verification_status"] = "passed"
                result["error"] = None
            result["verification_artifact"] = str(verification_path)
            result["verification_sha256"] = digest(verification_path)
            result["verified_at"] = report["checked_at"]
            json_write(result_path, result)
        except Exception as exc:
            print("ledger_verify: cannot update result: " + str(exc), file=sys.stderr)
            return 1
    if mismatches:
        print("ledger_verify: FAILED (%d mismatches); see %s" % (len(mismatches), verification_path), file=sys.stderr)
        return 1
    print("ledger_verify: passed (%d checks)" % len(checks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
