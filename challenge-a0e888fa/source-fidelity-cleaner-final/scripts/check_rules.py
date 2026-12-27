#!/usr/bin/env python3
"""Preflight a rules.json against the actual table, then run a work-only preview.

The preview is written under --work, never under the final output directory.
This is a convenience for catching a mistyped key, an unmapped unit, an
unclassified sentinel or an uncovered column before producing final results.
The final run must still write to /app/output and be checked by verify_fidelity.py.
"""
import argparse
import contextlib
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fidelity_clean as fc  # noqa: E402


def static_coverage(rules, headers, rows):
    columns = rules.get("columns", {})
    report = {"unconfigured_columns": [column for column in headers if column not in columns], "fields": {}}
    for name, field in columns.items():
        if field.get("kind", "decimal") == "text" or name not in headers:
            continue
        units = Counter()
        unlisted_nonnumeric = Counter()
        missing_configured_not_seen = Counter()
        seen_tokens = Counter()
        unit_ops = field.get("unit_normalize", ["strip", "nfkc"])
        for _, row in rows:
            raw_row = dict(zip(headers, row))
            token = raw_row[name].strip() if field.get("strip", True) else raw_row[name]
            seen_tokens[token] += 1
            missing = field.get("missing_tokens", {})
            if token in missing:
                continue
            if token == "" and field.get("blank_missing", False):
                continue
            lod_prefix = next((prefix for prefix in field.get("lod_prefixes", []) if token.startswith(prefix)), None)
            probe = token[len(lod_prefix):].strip() if lod_prefix is not None else token
            if lod_prefix is not None:
                try:
                    fc.parse_decimal(probe, field)
                except ValueError:
                    # Symbolic LOD such as <LOD is a supported classification,
                    # not an unclassified token.
                    raw_unit = raw_row[field["unit_column"]] if field.get("unit_column") else field.get("unit", field.get("target_unit", ""))
                    units[fc.normalize_text(str(raw_unit), unit_ops)] += 1
                    continue
            else:
                try:
                    components = fc.split_quantity(probe, field)
                    for component in components.values():
                        fc.parse_decimal(component, field)
                except ValueError:
                    unlisted_nonnumeric[token] += 1
            raw_unit = raw_row[field["unit_column"]] if field.get("unit_column") else field.get("unit", field.get("target_unit", ""))
            unit = fc.normalize_text(str(raw_unit), unit_ops)
            units[unit] += 1
        unmapped = []
        for unit in units:
            try:
                target, scale, offset, conversion = fc.get_conversion(field, unit)
                if field.get("unit_required", True) and not target:
                    unmapped.append({"unit": unit, "reason": "no target unit declared"})
            except ValueError as exc:
                unmapped.append({"unit": unit, "reason": str(exc)})
        for token in field.get("missing_tokens", {}):
            if token and seen_tokens[token] == 0:
                missing_configured_not_seen[token] += 1
        report["fields"][name] = {
            "units_seen": dict(units),
            "unmapped_or_missing_units": unmapped,
            "unlisted_nonnumeric_tokens": dict(unlisted_nonnumeric),
            "configured_missing_tokens_not_seen": list(missing_configured_not_seen),
        }
    dedupe = rules.get("dedupe", {})
    key_columns = dedupe.get("key", [])
    if key_columns:
        groups = defaultdict(list)
        missing_key_rows = 0
        for ordinal, row in rows:
            raw_row = dict(zip(headers, row))
            key_values = []
            for key in key_columns:
                spec = columns.get(key, {})
                value = fc.normalize_text(raw_row[key], spec.get("normalize", ["strip", "nfkc", "casefold"]))
                key_values.append(value)
            if any(not value for value in key_values):
                missing_key_rows += 1
            groups[json.dumps(key_values, ensure_ascii=False, separators=(",", ":"))].append(ordinal)
        report["dedupe"] = {
            "key": key_columns,
            "rows_with_duplicate_key_values": sum(len(value) for value in groups.values() if len(value) > 1),
            "key_groups": sum(len(value) > 1 for value in groups.values()),
            "rows_with_missing_key": missing_key_rows,
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--table", required=True)
    parser.add_argument("--rules", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--strict", action="store_true", help="exit 3 when the preview would end partial")
    args = parser.parse_args()
    work = Path(args.work)
    preview = work / "preflight"
    report = {"preview_dir": str(preview), "scientific_values_emitted": False, "final_run_still_required": True}
    try:
        rules = fc.read_json(args.rules)
        fc.validate_rules(rules)
        raw = Path(args.table).read_bytes()
        text, decode_evidence = fc.decode_input(raw, rules)
        delimiter, delimiter_evidence = fc.choose_delimiter(text, rules.get("delimiter"))
        records = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        indexed = [(index, row) for index, row in enumerate(records, 1) if row and any(cell != "" for cell in row)]
        if not indexed:
            raise ValueError("empty table")
        headers = indexed[0][1]
        rows = indexed[1:]
        if not rows:
            raise ValueError("table has no data rows")
        if any(len(row) != len(headers) for _, row in rows):
            raise ValueError("ragged rows; resolve layout explicitly before rules can be checked")
        fc.validate_rules_columns(rules, headers)
        report["input"] = {"sha256": fc.sha256(raw), "bytes": len(raw), "decode": decode_evidence, "delimiter": delimiter_evidence}
        report["coverage"] = static_coverage(rules, headers, rows)
        namespace = argparse.Namespace(case=args.case, table=args.table, rules=args.rules, work=str(work / "preflight_work"), output=str(preview))
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            fc.run(namespace)
        quality = fc.read_json(preview / "quality.json")
        result = fc.read_json(preview / "result.json")
        report["preview_status"] = result.get("status")
        report["predicted_review_count"] = len(quality.get("review_items", []))
        report["predicted_reviews"] = quality.get("review_items", [])[:20]
        report["quality_counts"] = {
            key: quality.get(key)
            for key in ("input_rows", "input_columns", "cleaned_rows", "archived_exact_duplicate_rows", "duplicate_groups", "normalized_duplicate_groups", "conflict_groups", "missing_key_rows", "blank_records_skipped")
        }
        report["field_counts"] = {
            name: {key: item.get(key) for key in ("missing_cells", "observed_cells", "lod_cells", "lod_numeric_limit_cells", "lod_symbolic_limit_cells", "invalid_cells", "qc_flagged_cells", "converted_cells", "review_cells", "target_units", "raw_units")}
            for name, item in quality.get("fields", {}).items()
        }
        report["preview_verifier_note"] = "Run verify_fidelity.py on the final /app/output after the final cleaner run; this preview is not a deliverable."
    except Exception as exc:
        report["error"] = str(exc)
        report["error_type"] = type(exc).__name__
        work.mkdir(parents=True, exist_ok=True)
        (work / "rules_check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    work.mkdir(parents=True, exist_ok=True)
    (work / "rules_check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    compact = {
        "rules_check": str(work / "rules_check.json"),
        "preview_dir": str(preview),
        "preview_status": report.get("preview_status"),
        "predicted_review_count": report.get("predicted_review_count"),
        "predicted_reviews": report.get("predicted_reviews"),
        "quality_counts": report.get("quality_counts"),
        "unconfigured_columns": report["coverage"]["unconfigured_columns"],
        "coverage": report["coverage"]["fields"],
        "dedupe": report["coverage"].get("dedupe"),
        "next": "Fix rules if coverage flags an unmapped unit or unlisted sentinel, then run the cleaner into /app/output and verify_fidelity.py.",
    }
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 3 if args.strict and report.get("preview_status") == "partial" else 0


if __name__ == "__main__":
    sys.exit(main())
