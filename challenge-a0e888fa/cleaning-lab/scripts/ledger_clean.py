#!/usr/bin/env python3
"""Generic explicit-schema CSV cleaner with an auditable semantic ledger.

Only Python's standard library is used.  The companion ledger_verify.py is a
separate implementation and deliberately is not imported here.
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


ARTIFACTS = {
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
HASHED_OUTPUTS = [
    "cleaned.csv", "cell_ledger.jsonl", "row_ledger.json",
    "duplicate_archive.csv", "quarantine.csv", "quality_report.json",
    "quality_report.md",
]
UNCERTAINTY = [
    "The outputs enforce the declared rules and internal consistency; they do not establish external measurement truth or provenance.",
    "Datetime cells are validated as ISO 8601 and retained verbatim; no timezone normalization is performed.",
    "result.json and verification.json are excluded from run_manifest.json output hashes to avoid self-reference.",
]


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def fail(message):
    raise ValueError(message)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        return reader.fieldnames, rows


def decimal_value(text, label):
    if not isinstance(text, str):
        fail(label + " must be a decimal string")
    try:
        value = Decimal(text)
    except decimal.InvalidOperation:
        fail(label + " is not a valid decimal: " + text)
    if not value.is_finite():
        fail(label + " must be finite")
    return value


def exact_product(value, multiplier):
    # A product needs at most the sum of the operands' significant digits.
    with decimal.localcontext() as context:
        context.prec = max(28, len(value.as_tuple().digits) + len(multiplier.as_tuple().digits) + 2)
        return value * multiplier


def normalized(value):
    return unicodedata.normalize("NFKC", value.strip()).casefold()


def normalized_key(source, key_columns):
    # JSON array encoding is unambiguous even when a value contains punctuation.
    return json.dumps([normalized(source[column]) for column in key_columns], ensure_ascii=False, separators=(",", ":"))


def parse_contract(contract):
    """Return field names from direct maps, field/default maps, lists, or properties."""
    names = []

    def add(name):
        if not isinstance(name, str) or not name:
            fail("every output_contract field name must be a nonempty string")
        if name in names:
            fail("duplicate output_contract field: " + name)
        names.append(name)

    def add_item(item, fallback=None, mapping=False):
        if mapping:
            if isinstance(item, dict):
                add(item.get("field", item.get("name", fallback)))
            else:
                add(fallback)
            return
        if isinstance(item, str):
            add(item)
        elif isinstance(item, dict):
            candidate = item.get("field", item.get("name", fallback))
            if candidate is None and fallback is None and len(item) == 1:
                candidate = next(iter(item))
            add(candidate)
        else:
            fail("output_contract field entries must be strings or objects")

    if isinstance(contract, list):
        for item in contract:
            add_item(item)
    elif isinstance(contract, dict):
        if "fields" in contract and "properties" in contract:
            fail("output_contract cannot contain both fields and properties")
        if "fields" in contract or "properties" in contract:
            container = contract.get("fields", contract.get("properties"))
            if isinstance(container, list):
                for item in container:
                    add_item(item)
            elif isinstance(container, dict):
                for key, specification in container.items():
                    add_item(specification, key, mapping=True)
            else:
                fail("output_contract fields/properties must be an object or array")
        elif "field" in contract or "name" in contract:
            add_item(contract)
        else:
            # Direct map: {field_name: default/specification, ...}.
            for key, specification in contract.items():
                add_item(specification, key, mapping=True)
    else:
        fail("output_contract must be an object or array")
    return names


def validate_rules(rules):
    if not isinstance(rules, dict) or not isinstance(rules.get("columns"), dict) or not rules["columns"]:
        fail("rules.columns must be a nonempty insertion-ordered object")
    columns = rules["columns"]
    generated = {"row_id", "normalized_key", "duplicate_status"}
    for name, spec in columns.items():
        if not name or not isinstance(spec, dict) or spec.get("type") not in ("string", "decimal", "datetime"):
            fail("each column needs an explicit string, decimal, or datetime type: " + str(name))
        if spec["type"] == "decimal":
            if set(spec) - {"type", "missing_tokens", "conversion", "ranges"}:
                fail("unsupported decimal specification keys for " + name)
            generated.update((name + "__status", name + "__conversion", name + "__qc"))
            tokens = spec.get("missing_tokens", {})
            if not isinstance(tokens, dict):
                fail("missing_tokens must be an object for " + name)
            for token, reason in tokens.items():
                if not isinstance(token, str) or not isinstance(reason, str) or not reason:
                    fail("missing tokens must be strings mapped to nonempty reasons for " + name)
            conversion = spec.get("conversion")
            if conversion is not None:
                if not isinstance(conversion, dict) or set(conversion) - {"from_unit", "to_unit", "multiplier", "unit_column"}:
                    fail("invalid conversion object for " + name)
                if not {"from_unit", "to_unit", "multiplier"} <= set(conversion):
                    fail("conversion requires from_unit, to_unit, and multiplier for " + name)
                if not isinstance(conversion["from_unit"], str) or not conversion["from_unit"] or not isinstance(conversion["to_unit"], str) or not conversion["to_unit"]:
                    fail("conversion units must be nonempty strings for " + name)
                decimal_value(conversion["multiplier"], "conversion multiplier for " + name)
            ranges = spec.get("ranges", {})
            if not isinstance(ranges, dict) or set(ranges) - {"physical", "qc"}:
                fail("ranges may contain only physical and qc for " + name)
            for kind, bounds in ranges.items():
                if not isinstance(bounds, dict) or set(bounds) - {"min", "max"}:
                    fail("each range may contain only inclusive min/max for " + name + "." + kind)
                for bound in bounds:
                    decimal_value(bounds[bound], "range bound for " + name + "." + kind + "." + bound)
                if "min" in bounds and "max" in bounds and Decimal(bounds["min"]) > Decimal(bounds["max"]):
                    fail("range min exceeds max for " + name + "." + kind)
        elif set(spec) != {"type"}:
            fail("string/datetime specifications may contain only type: " + name)
    overlap = set(columns) & generated
    if overlap:
        fail("source columns collide with generated columns: " + ", ".join(sorted(overlap)))
    for name, spec in columns.items():
        conversion = spec.get("conversion") if spec["type"] == "decimal" else None
        if conversion and "unit_column" in conversion:
            unit_column = conversion["unit_column"]
            if unit_column not in columns or columns[unit_column]["type"] != "string":
                fail("unit_column must name a declared string column for " + name)
    duplicates = rules.get("duplicates")
    if not isinstance(duplicates, dict):
        fail("rules.duplicates must be an object")
    required = {
        "key_columns", "payload_columns", "normalization", "keep",
        "exact_payload", "conflicting",
    }
    if set(duplicates) != required:
        fail("duplicates must explicitly contain exactly " + ", ".join(sorted(required)))
    if duplicates["normalization"] != ["trim", "NFKC", "casefold"]:
        fail("duplicates.normalization must be exactly trim/NFKC/casefold")
    if duplicates["keep"] != "earliest_source_row" or duplicates["exact_payload"] != "archive" or duplicates["conflicting"] != "quarantine_retain_all":
        fail("unsupported duplicate disposition policy")
    for option in ("key_columns", "payload_columns"):
        values = duplicates[option]
        if not isinstance(values, list) or not values or any(not isinstance(value, str) for value in values):
            fail("duplicates." + option + " must be a nonempty string array")
        if len(set(values)) != len(values) or any(value not in columns for value in values):
            fail("duplicates." + option + " contains a duplicate or undeclared column")
    return columns, duplicates


def validate_datetime(value, column, row_id):
    text = value.strip()
    if not text:
        fail("empty datetime at " + row_id + "." + column)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        fail("datetime must be ISO 8601 at " + row_id + "." + column)


def markdown_cell(value):
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def summarize(case_id, input_hash, cleaned, archive, quarantine, decimal_columns):
    canonical = cleaned + archive
    metrics = {
        "input_rows": len(canonical),
        "cleaned_rows": len(cleaned),
        "duplicate_archive_rows": len(archive),
        "quarantine_rows": len(quarantine),
        "unique_rows": sum(row["duplicate_status"] == "unique" for row in canonical),
        "kept_rows": sum(row["duplicate_status"] == "kept" for row in canonical),
        "exact_duplicate_rows": len(archive),
        "exact_duplicate_groups": len({row["normalized_key"] for row in archive}),
        "conflicting_duplicate_rows": sum(row["duplicate_status"] == "conflict_quarantined" for row in canonical),
        "quarantine_groups": len({row["normalized_key"] for row in quarantine}),
        "qc_flagged_cells": 0,
    }
    fields = {}
    for column in decimal_columns:
        status_column = column + "__status"
        conversion_column = column + "__conversion"
        qc_column = column + "__qc"
        detail = {
            "observed": 0,
            "missing_total": 0,
            "missing_reasons": {},
            "observed_zero": 0,
            "conversions": {"converted": 0, "unchanged": 0, "not_configured": 0, "not_applicable": 0},
            "range_flags": {
                "physical_out_of_range": 0,
                "qc_out_of_range": 0,
                "flagged_cells": 0,
                "pass": 0,
                "not_applicable": 0,
            },
        }
        for row in canonical:
            conversion = row[conversion_column]
            if conversion not in detail["conversions"]:
                fail("unexpected conversion status in emitted artifact: " + conversion)
            detail["conversions"][conversion] += 1
            if row[column] == "":
                detail["missing_total"] += 1
                reason = row[status_column]
                detail["missing_reasons"][reason] = detail["missing_reasons"].get(reason, 0) + 1
            else:
                detail["observed"] += 1
                if Decimal(row[column]) == 0:
                    detail["observed_zero"] += 1
            qc = row[qc_column]
            if qc == "not_applicable":
                detail["range_flags"]["not_applicable"] += 1
                continue
            if qc == "pass":
                detail["range_flags"]["pass"] += 1
                continue
            flags = qc.split("|")
            if not flags or any(flag not in ("physical_out_of_range", "qc_out_of_range") for flag in flags):
                fail("unexpected QC status in emitted artifact: " + qc)
            detail["range_flags"]["flagged_cells"] += 1
            metrics["qc_flagged_cells"] += 1
            for flag in flags:
                detail["range_flags"][flag] += 1
        detail["missing_reasons"] = {key: detail["missing_reasons"][key] for key in sorted(detail["missing_reasons"])}
        fields[column] = detail
    cleaned_ids = {row["row_id"] for row in cleaned}
    quarantine_ids = {row["row_id"] for row in quarantine}
    conservation = {
        "equation": "input_rows = cleaned_rows + duplicate_archive_rows",
        "input_rows": len(canonical),
        "cleaned_rows": len(cleaned),
        "duplicate_archive_rows": len(archive),
        "quarantine_rows": len(quarantine),
        "holds": len(canonical) == len(cleaned) + len(archive),
        "quarantine_is_subset": quarantine_ids <= cleaned_ids,
    }
    return {
        "case_id": case_id,
        "input_sha256": input_hash,
        "generated_from": ["cleaned.csv", "duplicate_archive.csv", "quarantine.csv"],
        "metrics": metrics,
        "fields": fields,
        "row_conservation": conservation,
        "notes": [
            "Canonical field metrics count cleaned plus archived rows exactly once; quarantine is a non-additive subset of cleaned.",
            "Observed zero is not missing. Missing tokens acquire only their explicitly declared reason.",
            "Ranges are inclusive and evaluated after conversion; flags never remove rows.",
            "Exact duplicates are excluded from cleaned.csv and archived; conflicting duplicates remain in cleaned.csv and are copied to quarantine.csv.",
        ],
    }


def quality_markdown(report):
    metrics = report["metrics"]
    conservation = report["row_conservation"]
    lines = [
        "# Quality report", "",
        "- Case: `" + str(report["case_id"]).replace("`", "\\`") + "`",
        "- Input SHA-256: `" + report["input_sha256"] + "`",
        "- Row conservation: `" + conservation["equation"] + "` — " + ("PASS" if conservation["holds"] else "FAIL"),
        "- Quarantine is a non-additive subset of cleaned: " + ("PASS" if conservation["quarantine_is_subset"] else "FAIL"),
        "", "## Global and duplicate metrics", "", "| Metric | Count |", "|---|---:|",
    ]
    for key, value in metrics.items():
        lines.append("| " + markdown_cell(key) + " | " + str(value) + " |")
    for column, detail in report["fields"].items():
        lines.extend([
            "", "## Decimal field: " + markdown_cell(column), "",
            "| Category | Metric | Count |", "|---|---|---:|",
            "| field | observed | " + str(detail["observed"]) + " |",
            "| field | missing_total | " + str(detail["missing_total"]) + " |",
        ])
        for reason, count in detail["missing_reasons"].items():
            lines.append("| missing reason | " + markdown_cell(reason) + " | " + str(count) + " |")
        lines.append("| field | observed_zero | " + str(detail["observed_zero"]) + " |")
        for status, count in detail["conversions"].items():
            lines.append("| conversion | " + markdown_cell(status) + " | " + str(count) + " |")
        for flag, count in detail["range_flags"].items():
            lines.append("| range/QC | " + markdown_cell(flag) + " | " + str(count) + " |")
    lines.extend(["", "## Interpretation", ""] + ["- " + note for note in report["notes"]])
    return "\n".join(lines) + "\n"


def write_csv(path, fieldnames, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case")
    parser.add_argument("--table", required=True)
    parser.add_argument("--rules", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    table = Path(args.table).resolve()
    rules_path = Path(args.rules).resolve()
    case_path = Path(args.case).resolve() if args.case else None
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    reserved = {output / filename for filename in set(ARTIFACTS.values())}
    reserved |= {work / "input_snapshot.csv", work / "input_snapshot.json"}
    sources_paths = {table, rules_path} | ({case_path} if case_path else set())
    if sources_paths & reserved:
        print("ledger_clean: an input path collides with a work/output artifact", file=sys.stderr)
        return 1
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    result_path = output / "result.json"
    started = timestamp()
    result = {
        "status": "running", "case_id": "synthetic-local", "started_at": started,
        "finished_at": None, "error": None, "verification_status": "not_run",
        "sources": {}, "uncertainty": UNCERTAINTY, "changes": {}, "artifact_sha256": {},
        "output_contract": {}, "unmapped_output_contract_fields": [],
        "artifacts": dict(ARTIFACTS),
    }
    write_json(result_path, result)
    try:
        case = read_json(case_path) if case_path else {}
        if not isinstance(case, dict):
            fail("case must be an object")
        case_id = case.get("case_id", "synthetic-local")
        if not isinstance(case_id, str) or not case_id:
            fail("case_id must be a nonempty string")
        contract = case.get("output_contract", {})
        contract_names = parse_contract(contract)
        unmapped = [name for name in contract_names if name not in ARTIFACTS]
        for name in contract_names:
            result[name] = ARTIFACTS.get(name)
        result.update({
            "case_id": case_id, "output_contract": contract,
            "unmapped_output_contract_fields": unmapped,
        })
        # This early write exposes every requested contract field before processing.
        write_json(result_path, result)
        raw = table.read_bytes()
        input_hash = hashlib.sha256(raw).hexdigest()
        rules_hash = sha256(rules_path)
        case_hash = sha256(case_path) if case_path else None
        expected_hash = case.get("input_sha256")
        if expected_hash is not None:
            if not isinstance(expected_hash, str) or len(expected_hash) != 64 or any(character not in "0123456789abcdefABCDEF" for character in expected_hash):
                fail("case input_sha256 must be 64 hexadecimal characters")
            if expected_hash.lower() != input_hash:
                fail("input_sha256 mismatch")
        snapshot = work / "input_snapshot.csv"
        snapshot.write_bytes(raw)
        if sha256(snapshot) != input_hash:
            fail("input snapshot hash mismatch")
        write_json(work / "input_snapshot.json", {
            "source": str(table), "snapshot": str(snapshot), "sha256": input_hash,
            "bytes": len(raw), "captured_at": started,
        })
        result["sources"] = {
            "table": {"path": str(table), "sha256": input_hash},
            "rules": {"path": str(rules_path), "sha256": rules_hash},
            "case": {"path": str(case_path), "sha256": case_hash} if case_path else None,
        }
        result["input_sha256"] = input_hash
        write_json(result_path, result)

        rules = read_json(rules_path)
        columns, duplicate_rules = validate_rules(rules)
        header, source_rows = read_csv(table)
        if header != list(columns):
            fail("CSV header must exactly equal rules.columns insertion order")
        for source in source_rows:
            if None in source or any(value is None for value in source.values()):
                fail("malformed CSV row")
        decimal_columns = [name for name, spec in columns.items() if spec["type"] == "decimal"]
        output_fields = list(columns) + ["row_id", "normalized_key", "duplicate_status"]
        for name in decimal_columns:
            output_fields.extend((name + "__status", name + "__conversion", name + "__qc"))

        items = []
        groups = {}
        for index, source in enumerate(source_rows, 1):
            row_id = "r%06d" % index
            clean = dict(source)
            decimal_details = {}
            unit_updates = {}
            for column in decimal_columns:
                spec = columns[column]
                raw_value = source[column]
                token = raw_value.strip()
                reason = spec.get("missing_tokens", {}).get(token)
                conversion_state = "not_applicable"
                flags = []
                if reason is not None:
                    status = reason
                    clean[column] = ""
                else:
                    status = "observed"
                    value = decimal_value(token, "observed decimal at " + row_id + "." + column)
                    conversion = spec.get("conversion")
                    if conversion is None:
                        conversion_state = "not_configured"
                    else:
                        multiplier = Decimal(conversion["multiplier"])
                        unit_column = conversion.get("unit_column")
                        if unit_column is None:
                            value = exact_product(value, multiplier)
                            conversion_state = "converted"
                        else:
                            unit = source[unit_column]
                            if unit == conversion["from_unit"]:
                                value = exact_product(value, multiplier)
                                conversion_state = "converted"
                                unit_updates.setdefault(unit_column, set()).add(conversion["to_unit"])
                            elif unit == conversion["to_unit"]:
                                conversion_state = "unchanged"
                            else:
                                fail("unsupported unit at " + row_id + "." + unit_column + ": " + unit)
                    clean[column] = format(value, "f")
                    for kind in ("physical", "qc"):
                        bounds = spec.get("ranges", {}).get(kind, {})
                        if ("min" in bounds and value < Decimal(bounds["min"])) or ("max" in bounds and value > Decimal(bounds["max"])):
                            flags.append(kind + "_out_of_range")
                decimal_details[column] = {
                    "status": status, "conversion": conversion_state,
                    "qc": "|".join(flags) if flags else ("pass" if reason is None else "not_applicable"),
                    "qc_flags": flags,
                }
            for unit_column, targets in unit_updates.items():
                if len(targets) != 1:
                    fail("conflicting target units for shared unit column " + unit_column + " at " + row_id)
                clean[unit_column] = next(iter(targets))
            for column, spec in columns.items():
                if spec["type"] == "datetime":
                    validate_datetime(source[column], column, row_id)
            key = normalized_key(source, duplicate_rules["key_columns"])
            clean.update({
                "row_id": row_id, "normalized_key": key, "duplicate_status": "pending",
            })
            for column in decimal_columns:
                detail = decimal_details[column]
                clean[column + "__status"] = detail["status"]
                clean[column + "__conversion"] = detail["conversion"]
                clean[column + "__qc"] = detail["qc"]
            item = {"source": source, "clean": clean, "details": decimal_details, "key": key}
            items.append(item)
            groups.setdefault(key, []).append(item)

        archive = []
        quarantine = []
        for key in groups:
            members = groups[key]
            if len(members) == 1:
                members[0]["clean"]["duplicate_status"] = "unique"
                continue
            signatures = {
                json.dumps([member["source"][column] for column in duplicate_rules["payload_columns"]], ensure_ascii=False)
                for member in members
            }
            if len(signatures) > 1:
                for member in members:
                    member["clean"]["duplicate_status"] = "conflict_quarantined"
                    quarantine.append(member["clean"])
            else:
                members[0]["clean"]["duplicate_status"] = "kept"
                for member in members[1:]:
                    member["clean"]["duplicate_status"] = "exact_duplicate_archived"
                    archive.append(member["clean"])
        # Archive/quarantine are emitted in source order, independent of key sorting.
        archive.sort(key=lambda row: row["row_id"])
        quarantine.sort(key=lambda row: row["row_id"])
        cleaned = [item["clean"] for item in items if item["clean"]["duplicate_status"] != "exact_duplicate_archived"]

        cells = []
        row_ledger = []
        for item in items:
            source = item["source"]
            clean = item["clean"]
            details = item["details"]
            row_ledger.append({
                "row_id": clean["row_id"], "source_row_number": int(clean["row_id"][1:]) + 1,
                "normalized_key": clean["normalized_key"], "duplicate_status": clean["duplicate_status"],
                "fields": {
                    column: {
                        "status": details[column]["status"], "conversion": details[column]["conversion"],
                        "qc": details[column]["qc"],
                    } for column in decimal_columns
                },
            })
            for column in columns:
                before = source[column]
                after = clean[column]
                if column in details:
                    detail = details[column]
                    if detail["conversion"] == "not_applicable":
                        action = "missing:" + detail["status"]
                    elif detail["conversion"] == "converted":
                        action = "unit_conversion"
                    else:
                        action = "decimal_normalization"
                    status = detail["status"]
                    conversion = detail["conversion"]
                    flags = detail["qc_flags"]
                else:
                    if before != after:
                        action = "unit_conversion"
                    elif column in duplicate_rules["key_columns"]:
                        action = "key_normalized_separately"
                    else:
                        action = "unchanged"
                    status = "not_applicable"
                    conversion = "not_applicable"
                    flags = []
                cells.append({
                    "row_id": clean["row_id"], "source_row_number": int(clean["row_id"][1:]) + 1,
                    "column": column, "before": before, "after": after, "action": action,
                    "status": status, "conversion": conversion, "qc_flags": flags,
                    "normalized_key": clean["normalized_key"] if column in duplicate_rules["key_columns"] else None,
                    "duplicate_status": clean["duplicate_status"],
                })

        write_csv(output / "cleaned.csv", output_fields, cleaned)
        write_csv(output / "duplicate_archive.csv", output_fields, archive)
        write_csv(output / "quarantine.csv", output_fields, quarantine)
        with (output / "cell_ledger.jsonl").open("w", encoding="utf-8") as stream:
            for cell in cells:
                stream.write(json.dumps(cell, ensure_ascii=False, sort_keys=True) + "\n")
        write_json(output / "row_ledger.json", row_ledger)

        # Reports are derived by reading emitted CSV artifacts, not in-memory metrics.
        _, emitted_cleaned = read_csv(output / "cleaned.csv")
        _, emitted_archive = read_csv(output / "duplicate_archive.csv")
        _, emitted_quarantine = read_csv(output / "quarantine.csv")
        report = summarize(case_id, input_hash, emitted_cleaned, emitted_archive, emitted_quarantine, decimal_columns)
        if report["metrics"]["input_rows"] != len(source_rows) or not report["row_conservation"]["holds"] or not report["row_conservation"]["quarantine_is_subset"]:
            fail("emitted artifact row conservation failed")
        write_json(output / "quality_report.json", report)
        (output / "quality_report.md").write_text(quality_markdown(report), encoding="utf-8")

        changes = {
            "metrics": report["metrics"],
            "exact_duplicates_excluded_from_cleaned": True,
            "conflicting_duplicates_retained_in_cleaned": True,
        }
        manifest = {
            "case_id": case_id, "started_at": started, "finished_at": timestamp(),
            "sources": result["sources"], "input_sha256": input_hash,
            "input_snapshot": str(snapshot), "snapshot_sha256": sha256(snapshot),
            "rules_sha256": rules_hash, "changes": changes, "uncertainty": UNCERTAINTY,
            "outputs": {name: sha256(output / name) for name in HASHED_OUTPUTS},
        }
        write_json(output / "run_manifest.json", manifest)
        artifact_hashes = dict(manifest["outputs"])
        artifact_hashes["run_manifest.json"] = sha256(output / "run_manifest.json")
        review_items = {
            "conflicting_duplicate_rows": report["metrics"]["conflicting_duplicate_rows"],
            "qc_flagged_cells": report["metrics"]["qc_flagged_cells"],
            "unmapped_output_contract_fields": len(unmapped),
        }
        status = "partial" if any(review_items.values()) else "success"
        result.update({
            "status": status, "finished_at": timestamp(), "error": None,
            "row_count": len(source_rows), "cleaned_row_count": len(cleaned),
            "duplicate_archive_row_count": len(archive), "quarantine_row_count": len(quarantine),
            "changes": changes, "review_items": review_items, "artifact_sha256": artifact_hashes,
        })
        write_json(result_path, result)
    except Exception as exc:
        result.update({"status": "failed", "finished_at": timestamp(), "error": str(exc)})
        write_json(result_path, result)
        print("ledger_clean: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
