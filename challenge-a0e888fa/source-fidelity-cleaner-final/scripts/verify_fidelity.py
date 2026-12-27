#!/usr/bin/env python3
"""Independent artifact, arithmetic, lineage and duplicate checks.

This verifier deliberately does not import the cleaner.  It re-reads emitted
artifacts, re-computes counts, affine arithmetic, LOD semantics, duplicate
decisions and provenance from the cell ledger, source snapshot, rules and the
reported table.  Optional --table/--rules enable byte-hash and normalized
equivalence checks; without them the artifact-internal checks still run.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import traceback
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

NORMALIZERS = {"nfkc", "strip", "collapse_whitespace", "casefold"}
ARCHIVED = {"exact_archived", "normalized_duplicate_archived"}
KEPT = {"exact_kept", "normalized_duplicate_kept"}
DECIMAL_SUFFIXES = ("__value", "__unit", "__status", "__qc", "__review", "__lod_limit", "__pm", "__interval_low", "__interval_high", "__scale", "__offset", "__significant_digits", "__decimal_exponent", "__scientific_exponent")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_header(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return next(csv.reader(handle), [])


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


def normalize_text(value, operations):
    out = str(value)
    for operation in operations:
        if operation == "nfkc":
            out = unicodedata.normalize("NFKC", out)
        elif operation == "strip":
            out = out.strip()
        elif operation == "collapse_whitespace":
            out = " ".join(out.split())
        elif operation == "casefold":
            out = out.casefold()
        else:
            raise ValueError("unknown normalization " + str(operation))
    return out


def canonical(text):
    if text is None or text == "":
        return ""
    try:
        number = Decimal(str(text))
    except (InvalidOperation, ValueError):
        return str(text)
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--table", help="original table; enables byte-hash verification")
    parser.add_argument("--rules", help="rules used for the run; enables rule-hash and normalized duplicate checks")
    args = parser.parse_args()
    out = Path(args.output)
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    try:
        case = load_json(args.case)
        rules = load_json(args.rules) if args.rules else None
        result = load_json(out / "result.json")
        quality = load_json(out / "quality.json")
        manifest = load_json(out / "run_manifest.json")
        analysis = load_json(out / "analysis_readiness.json")
        chart = load_json(out / "chart_spec.json")
        cleaned = load_csv(out / "cleaned.csv")
        archive = load_csv(out / "duplicate_archive.csv")
        quarantine = load_csv(out / "quarantine.csv")
        dedupe_report = load_json(out / "dedupe_report.json")
        ledger = [json.loads(line) for line in (out / "cell_ledger.jsonl").read_text(encoding="utf-8").splitlines() if line]
        source = [json.loads(line) for line in (out / "source_cells.jsonl").read_text(encoding="utf-8").splitlines() if line]
        cleaned_header = read_header(out / "cleaned.csv")
        archive_header = read_header(out / "duplicate_archive.csv")
        quarantine_header = read_header(out / "quarantine.csv")

        # ---- contract and provenance ----
        check("case_id", result.get("case_id") == case.get("case_id", case.get("id")), result.get("case_id"))
        required = fields(case.get("output_contract", {}))
        check("contract_fields_present", all(k in result for k in required), {"required": required})
        check("contract_fields_non_null", all(result.get(k) is not None for k in required), {k: type(result.get(k)).__name__ for k in required})
        check("provenance_integrity", isinstance(result.get("provenance"), dict) and result["provenance"].get("input_sha256") == manifest.get("input", {}).get("sha256") and isinstance(result.get("sources"), list) and any(x.get("sha256") == manifest.get("input", {}).get("sha256") for x in result.get("sources", [])) and isinstance(result.get("uncertainties"), list) and isinstance(result.get("changes"), list) and result.get("quality_summary") == quality and result.get("analysis_readiness") == analysis and sorted(result.get("output_files", [])) == sorted(result.get("artifacts", {})) and result.get("summary", {}).get("status") == result.get("status"), "provenance/summary/searchable evidence")

        # ---- source snapshot and row lineage ----
        source_rows = sorted({str(x["source_row"]) for x in source}, key=lambda x: (len(x), x))
        headers = []
        for item in source:
            if item["column"] not in headers:
                headers.append(item["column"])
        source_by_pos = {(str(x["source_row"]), x["column"]): x["raw"] for x in source}
        check("source_cell_count", len(source) == quality.get("input_rows", 0) * quality.get("input_columns", 0) and len(headers) == quality.get("input_columns") and len(source_rows) == quality.get("input_rows"), {"cells": len(source), "rows": len(source_rows), "columns": len(headers)})
        check("source_cells_unique", len(source_by_pos) == len(source), len(source))
        rows_by_pos = {str(r.get("__source_row")): r for r in cleaned + archive}
        quarantine_by_pos = {str(r.get("__source_row")): r for r in quarantine}
        lineage_ok = all(r.get("__source_row") not in (None, "") for r in cleaned + archive) and len(rows_by_pos) == len(cleaned) + len(archive) and set(rows_by_pos) == set(source_rows)
        check("source_row_unique_nonempty", lineage_ok, {"emitted": len(cleaned) + len(archive), "source": len(source_rows)})
        check("row_conservation", len(cleaned) + len(archive) == quality.get("input_rows") and quality.get("cleaned_rows") == len(cleaned) and quality.get("archived_exact_duplicate_rows") == len(archive), {"cleaned": len(cleaned), "archive": len(archive), "input": quality.get("input_rows")})
        check("quarantine_is_subset", set(quarantine_by_pos) <= set(rows_by_pos) and quality.get("quarantine_rows_subset") == len(quarantine), len(quarantine))
        raw_ok = True
        for row in cleaned + archive + quarantine:
            pos = str(row.get("__source_row"))
            for column in headers:
                if source_by_pos.get((pos, column)) != row.get(column):
                    raw_ok = False
        check("original_columns_unchanged", raw_ok, "cleaned/archive/quarantine original columns equal source_cells")
        header_ok = cleaned_header[:len(headers)] == headers and archive_header[:len(headers)] == headers and quarantine_header[:len(headers)] == headers
        check("original_header_order_preserved", header_ok, {"expected": headers, "cleaned": cleaned_header[:len(headers)]})

        # ---- ledger coverage and arithmetic ----
        ledger_by_pos = {}
        recompute = {}
        arithmetic_errors = []
        lod_errors = []
        unit_errors = []
        for item in ledger:
            col = item["column"]
            pos = str(item["source_row"])
            slot = recompute.setdefault(col, {"ledger_cells": 0, "missing": 0, "lod": 0, "invalid": 0, "qc": 0, "review": 0, "converted": 0})
            slot["ledger_cells"] += 1
            slot["missing"] += item.get("action") == "classified_missing"
            slot["lod"] += item.get("action") == "classified_lod"
            slot["invalid"] += item.get("action") == "quarantined_value"
            slot["qc"] += bool(item.get("qc_flags"))
            slot["review"] += bool(item.get("issue")) or item.get("action") == "quarantined_value"
            slot["converted"] += item.get("action") == "converted"
            ledger_by_pos[(pos, col)] = item
            row = rows_by_pos.get(pos)
            if row is None:
                arithmetic_errors.append([pos, col, "missing_row_for_ledger"])
                continue
            if item.get("action") in {"parsed", "converted", "classified_lod"}:
                try:
                    scale = Decimal(item["scale"])
                    offset = Decimal(item["offset"])
                    for component, raw_number in item.get("source_components", {}).items():
                        affine = bool(item.get("metadata", {}).get(component, {}).get("offset_applied", False))
                        expected = Decimal(raw_number) * scale + (offset if affine else Decimal(0))
                        observed = Decimal(item["converted_components"][component])
                        if expected != observed:
                            arithmetic_errors.append([item["source_row"], col, component, str(expected), str(observed)])
                    converted = item.get("converted_components", {})
                    if "low" in converted and "high" in converted and Decimal(converted["low"]) > Decimal(converted["high"]):
                        arithmetic_errors.append([item["source_row"], col, "inverted_interval"])
                    if "pm" in converted and Decimal(converted["pm"]) < 0:
                        arithmetic_errors.append([item["source_row"], col, "negative_pm"])
                    if item["action"] != "classified_lod":
                        if not item.get("lod") and item.get("normalized") != converted.get("center", ""):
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
                    # unit/type consistency for parsed quantities
                    if not item.get("unit") or not item.get("target_unit"):
                        unit_errors.append([item["source_row"], col, "missing_unit_evidence"])
                    elif row.get(col + "__unit") != item.get("target_unit") or row.get(col + "__scale") != item.get("scale") or row.get(col + "__offset") != item.get("offset"):
                        unit_errors.append([item["source_row"], col, "derived_unit_factor_mismatch"])
                    if rules and rules.get("columns", {}).get(col, {}).get("data_type") == "integer":
                        for component, value in converted.items():
                            if Decimal(value) != Decimal(value).to_integral_value():
                                unit_errors.append([item["source_row"], col, "non_integral_converted", component, value])
                except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
                    arithmetic_errors.append([item["source_row"], col, "arithmetic_error", str(exc)])
            # LOD semantics
            if item.get("action") == "classified_lod":
                if row.get(col + "__status") != "below_lod" or row.get(col + "__value") != "":
                    lod_errors.append([item["source_row"], col, "lod_must_not_have_value"])
                if row.get(col + "__lod_limit") != str(item.get("lod_limit", "")):
                    lod_errors.append([item["source_row"], col, "lod_limit_mismatch", row.get(col + "__lod_limit"), item.get("lod_limit")])
                if item.get("lod_limit_numeric"):
                    if Decimal(str(item.get("lod_limit"))) != Decimal(item.get("converted_components", {}).get("lod", "NaN")):
                        lod_errors.append([item["source_row"], col, "lod_limit_arithmetic"])
                elif not item.get("lod_limit_raw") or item.get("lod_limit") != item.get("lod_limit_raw"):
                    lod_errors.append([item["source_row"], col, "symbolic_lod_limit_mismatch"])
            elif item.get("action") == "quarantined_value" and item.get("lod"):
                if row.get(col + "__status") != "invalid_or_unresolved":
                    lod_errors.append([item["source_row"], col, "invalid_lod_status"])
            elif item.get("lod") or item.get("lod_limit"):
                lod_errors.append([item["source_row"], col, "unexpected_lod_flag"])
        check("affine_arithmetic_and_qc_recomputed", not arithmetic_errors, arithmetic_errors[:10])
        check("lod_semantics_recomputed", not lod_errors, lod_errors[:10])
        check("unit_and_type_consistency", not unit_errors, unit_errors[:10])

        field_ok = True
        for col, item in quality.get("fields", {}).items():
            got = recompute.get(col, {})
            expected = {"ledger_cells": item["input_cells"], "missing": item["missing_cells"], "lod": item["lod_cells"], "invalid": item["invalid_cells"], "qc": item["qc_flagged_cells"], "review": item["review_cells"], "converted": item["converted_cells"]}
            if any(got.get(key) != value for key, value in expected.items()):
                field_ok = False
        check("field_counts_recomputed", field_ok, recompute)
        configured_positions = {(pos, column) for pos in source_rows for column in quality.get("fields", {})}
        check("ledger_covers_configured_source_cells", set(ledger_by_pos) == configured_positions and len(ledger_by_pos) == sum(x["input_cells"] for x in quality.get("fields", {}).values()), {"ledger": len(ledger_by_pos), "configured": len(configured_positions)})

        # ---- derived columns ----
        derived_ok = True
        derived_detail = []
        for row in cleaned + archive:
            pos = str(row.get("__source_row"))
            for column in quality.get("fields", {}):
                item = ledger_by_pos.get((pos, column))
                if item is None:
                    derived_ok = False
                    derived_detail.append([pos, column, "missing_ledger"])
                    continue
                action = item.get("action")
                if action == "classified_missing":
                    want = "missing:" + str(item.get("reason"))
                    if row.get(column + "__value", "") != "" or row.get(column + "__status") != want or row.get(column + "__review", "") != "":
                        derived_ok = False
                        derived_detail.append([pos, column, "missing_derived"])
                elif action == "quarantined_value":
                    if row.get(column + "__value", "") != "" or row.get(column + "__review") != str(item.get("issue", "")) or row.get(column + "__status") != "invalid_or_unresolved":
                        derived_ok = False
                        derived_detail.append([pos, column, "review_derived"])
                elif action == "classified_lod":
                    if row.get(column + "__value", "") != "" or row.get(column + "__status") != "below_lod" or row.get(column + "__review", "") != "":
                        derived_ok = False
                        derived_detail.append([pos, column, "lod_derived"])
                elif action in {"parsed", "converted"}:
                    if row.get(column + "__value") != item.get("normalized") or row.get(column + "__status") != "observed" or row.get(column + "__review", "") != "" or row.get(column + "__qc", "") != ";".join(item.get("qc_flags", [])):
                        derived_ok = False
                        derived_detail.append([pos, column, "observed_derived"])
                elif action == "preserved_source":
                    if row.get(column + "__normalized") != item.get("normalized"):
                        derived_ok = False
                        derived_detail.append([pos, column, "text_derived"])
        check("derived_columns_match_ledger", derived_ok, derived_detail[:10])

        # ---- duplicate dispositions ----
        archived_statuses = ARCHIVED
        duplicate_ok = all(r.get("__duplicate_status") in archived_statuses for r in archive)
        duplicate_ok &= all(r.get("__duplicate_status") not in archived_statuses for r in cleaned)
        duplicate_ok &= quality.get("archived_exact_duplicate_rows") == len(archive)
        report_ok = True
        for group in dedupe_report:
            members = group.get("source_rows", [])
            if any(str(row) not in rows_by_pos for row in members):
                report_ok = False
            if group.get("decision") == "archive_redundant":
                if str(group.get("kept_source_row")) not in {str(x) for x in members}:
                    report_ok = False
                if sum(rows_by_pos[str(x)].get("__duplicate_status") in archived_statuses for x in members) != len(members) - 1:
                    report_ok = False
        check("duplicate_dispositions_recomputed", duplicate_ok and report_ok, {"archive": len(archive), "groups": len(dedupe_report)})

        # ---- quality totals and report consistency ----
        report_groups = dedupe_report
        conflict_groups_expected = sum(g.get("reason") == "conflicting_payload" for g in report_groups)
        missing_key_rows_expected = sum(r.get("__duplicate_status") == "missing_key_retained" for r in cleaned + archive)
        normalized_groups_expected = sum(g.get("decision") == "archive_redundant" and g.get("reason") == "explicit_normalized_equivalence" for g in report_groups)
        duplicate_groups_expected = sum(len(g.get("source_rows", [])) > 1 and g.get("reason") != "missing_dedupe_key" for g in report_groups)
        totals_ok = (
            quality.get("conflict_groups") == conflict_groups_expected
            and quality.get("missing_key_rows") == missing_key_rows_expected
            and quality.get("normalized_duplicate_groups") == normalized_groups_expected
            and quality.get("duplicate_groups") == duplicate_groups_expected
            and quality.get("row_conservation") == (len(cleaned) + len(archive) == quality.get("input_rows"))
        )
        check("quality_totals_recomputed", totals_ok, {"duplicate_groups": duplicate_groups_expected, "conflict_groups": conflict_groups_expected, "missing_key_rows": missing_key_rows_expected, "normalized_groups": normalized_groups_expected})
        report_text = (out / "quality_report.md").read_text(encoding="utf-8") if (out / "quality_report.md").is_file() else ""
        md_ok = True
        md_detail = []
        wanted = {
            "Status": quality.get("status"), "Input rows": quality.get("input_rows"), "Blank records skipped (all cells empty)": quality.get("blank_records_skipped"),
            "Cleaned rows": quality.get("cleaned_rows"), "Redundant duplicate rows archived": quality.get("archived_exact_duplicate_rows"),
            "Normalized duplicate groups": quality.get("normalized_duplicate_groups"), "Conflict groups retained for review": quality.get("conflict_groups"),
            "Rows retained for missing dedupe key": quality.get("missing_key_rows"), "Unresolved cell/group reviews": len(quality.get("review_items", [])),
            "Unconfigured source columns preserved verbatim": len(quality.get("unconfigured_columns", [])),
        }
        for label, value in wanted.items():
            match = re.search(r"^- " + re.escape(label) + r": (.+)$", report_text, re.M)
            if not match or match.group(1).strip() != str(value):
                md_ok = False
                md_detail.append([label, value, match.group(1) if match else None])
        md_fields = {}
        for match in re.finditer(r"^\| ([^|]+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|$", report_text, re.M):
            md_fields[match.group(1).strip()] = [int(match.group(i)) for i in range(2, 8)]
        for column, item in quality.get("fields", {}).items():
            expected = [item["missing_cells"], item["lod_cells"], item["invalid_cells"], item["qc_flagged_cells"], item["converted_cells"], item["review_cells"]]
            if md_fields.get(column) != expected:
                md_ok = False
                md_detail.append([column, expected, md_fields.get(column)])
        check("markdown_report_matches_quality", md_ok, md_detail[:10])

        # ---- analysis and chart readiness ----
        usable = {}
        for col, item in quality.get("fields", {}).items():
            if item.get("derived_type") == "text":
                continue
            usable[col] = sum(1 for r in cleaned if r.get(col + "__value") or r.get(col + "__interval_low"))
        rows_qc = sum(1 for r in cleaned if any(r.get(col + "__qc") for col, item in quality.get("fields", {}).items() if item.get("derived_type") != "text"))
        rows_review = len({str(item["source_row"]) for item in ledger if item.get("issue") or item.get("action") == "quarantined_value"})
        analysis_ok = analysis.get("usable_numeric_cells") == usable and analysis.get("rows_with_qc_flags") == rows_qc and analysis.get("rows_with_any_review") == rows_review and analysis.get("imputation") == "none" and analysis.get("population_inference") == "not performed"
        if rules:
            for col, item in quality.get("fields", {}).items():
                if item.get("derived_type") != "text":
                    spec = rules.get("columns", {}).get(col, {})
                    if analysis.get("target_units", {}).get(col) != spec.get("target_unit", ""):
                        analysis_ok = False
        chart_ok = chart.get("status") == "specification_only" and chart.get("data_source") == "quality.json" and chart.get("not_a_rendered_figure") is True
        check("analysis_and_chart_readiness_consistent", analysis_ok and chart_ok, {"usable": usable, "rows_qc": rows_qc, "rows_review": rows_review})

        # ---- change log reconciliation ----
        change_ok = True
        change_detail = []
        by_action = defaultdict(list)
        for change in result.get("changes", []):
            by_action[change.get("action")].append(change)
        def one(action):
            return by_action.get(action, [{}])[0] if by_action.get(action) else None
        missing_change = one("classify_missing")
        lod_change = one("classify_lod")
        qc_change = one("flag_qc")
        dedupe_change = one("deduplicate")
        expected_checks = [
            ("missing", missing_change and missing_change.get("cells") == sum(x.get("missing_cells", 0) for x in quality.get("fields", {}).values())),
            ("lod", lod_change and lod_change.get("cells") == sum(x.get("lod_cells", 0) for x in quality.get("fields", {}).values()) and lod_change.get("symbolic_limits") == sum(x.get("lod_symbolic_limit_cells", 0) for x in quality.get("fields", {}).values())),
            ("qc", qc_change and qc_change.get("cells") == sum(x.get("qc_flagged_cells", 0) for x in quality.get("fields", {}).values())),
            ("dedupe", dedupe_change and dedupe_change.get("duplicate_groups") == quality.get("duplicate_groups") and dedupe_change.get("archived_rows") == quality.get("archived_exact_duplicate_rows") and dedupe_change.get("conflict_groups") == quality.get("conflict_groups")),
        ]
        for label, ok in expected_checks:
            if not ok:
                change_ok = False
                change_detail.append(label)
        for col in quality.get("fields", {}):
            converted = sum(1 for c in by_action.get(None, []) if c.get("column") == col)
            if converted != sum(1 for item in ledger if item["column"] == col and item.get("action") == "converted"):
                change_ok = False
                change_detail.append(["converted_changes", col, converted])
            lod_events = sum(1 for c in by_action.get("below_lod", []) if c.get("column") == col)
            if lod_events != recompute.get(col, {}).get("lod", 0):
                change_ok = False
                change_detail.append(["lod_changes", col, lod_events])
        check("changes_match_ledger", change_ok, change_detail[:10])

        # ---- independent duplicate-equivalence recomputation (rules required) ----
        if rules:
            equivalence_ok = True
            eq_detail = []
            columns = rules.get("columns", {})
            dedupe = rules.get("dedupe", {})
            key_columns = dedupe.get("key", [])
            compare_columns = dedupe.get("compare", headers)
            near = {x["column"]: x for x in dedupe.get("near_duplicates", [])}
            def raw_of(pos):
                return {col: source_by_pos.get((pos, col), "") for col in headers}
            def payload_of(pos, col):
                if not dedupe.get("compare_normalized"):
                    return raw_of(pos)[col]
                spec = columns.get(col, {})
                row = rows_by_pos[pos]
                if spec.get("kind", "decimal") != "text" and spec.get("unit_column") == col:
                    pass
                unit_columns = {f["unit_column"] for n, f in columns.items() if f.get("kind", "decimal") != "text" and f.get("unit_column")}
                if col in unit_columns:
                    return ["units", sorted([n, row.get(n + "__unit", ""), row.get(n + "__status", "")] for n, f in columns.items() if f.get("kind", "decimal") != "text" and f.get("unit_column") == col)]
                if col not in columns:
                    return raw_of(pos)[col]
                if spec.get("kind", "decimal") == "text":
                    return row.get(col + "__normalized", "")
                status = row.get(col + "__status", "")
                if status == "observed":
                    return ["observed", canonical(row.get(col + "__value", "")), row.get(col + "__unit", ""), canonical(row.get(col + "__pm", "")), canonical(row.get(col + "__interval_low", "")), canonical(row.get(col + "__interval_high", ""))]
                if status == "below_lod":
                    limit = row.get(col + "__lod_limit", "")
                    return ["below_lod", canonical(limit) if re.match(r"^[+\-.\d]", limit) else limit]
                if status.startswith("missing:"):
                    return [status]
                return [status, raw_of(pos)[col], row.get(col + "__review", "")]
            def equivalent(members):
                payloads = [[payload_of(pos, col) for col in compare_columns] for pos in members]
                if all(payload == payloads[0] for payload in payloads[1:]):
                    return True
                if not dedupe.get("compare_normalized"):
                    return False
                for index, col in enumerate(compare_columns):
                    values = [payload[index] for payload in payloads]
                    if all(value == values[0] for value in values[1:]):
                        continue
                    tolerance = near.get(col)
                    if tolerance is None or not all(isinstance(v, list) and len(v) == 6 and v[0] == "observed" and v[1] for v in values):
                        return False
                    try:
                        numbers = [Decimal(v[1]) for v in values]
                        absolute = Decimal(str(tolerance.get("absolute_tolerance", "0")))
                        relative = Decimal(str(tolerance.get("relative_tolerance", "0")))
                    except (InvalidOperation, ValueError):
                        return False
                    largest = max(abs(number) for number in numbers)
                    if max(numbers) - min(numbers) > max(absolute, relative * largest):
                        return False
                return True
            expected = {}
            if key_columns:
                groups = defaultdict(list)
                for pos in source_rows:
                    values = [normalize_text(raw_of(pos)[key], columns.get(key, {}).get("normalize", ["strip", "nfkc", "casefold"])) for key in key_columns]
                    literal = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
                    groups[literal].append(pos)
                for literal, members in groups.items():
                    group_id = hashlib.sha256(literal.encode("utf-8")).hexdigest()[:16]
                    missing_key = any(not normalize_text(raw_of(pos)[key], columns.get(key, {}).get("normalize", ["strip", "nfkc", "casefold"])) for pos in members for key in key_columns)
                    if missing_key:
                        expected[group_id] = ("retain_all", "missing_dedupe_key", None)
                    elif len(members) == 1:
                        expected[group_id] = ("keep", "unique_key", None)
                    elif equivalent(members):
                        raw_payloads = {json.dumps(raw_of(pos), ensure_ascii=False, separators=(",", ":")) for pos in members}
                        reason = "exact_payload_equality" if len(raw_payloads) == 1 else "explicit_normalized_equivalence"
                        representatives = sorted(members, key=lambda pos: (hashlib.sha256(json.dumps(raw_of(pos), ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest(), int(pos) if str(pos).isdigit() else str(pos)))
                        expected[group_id] = ("archive_redundant", reason, representatives[0])
                    else:
                        expected[group_id] = ("retain_all", "conflicting_payload", None)
                report_by_id = {g.get("group_id"): g for g in dedupe_report}
                if set(report_by_id) != set(expected):
                    equivalence_ok = False
                    eq_detail.append(["group_id_set", sorted(set(report_by_id) ^ set(expected))[:5]])
                for group_id, (decision, reason, kept) in expected.items():
                    group = report_by_id.get(group_id)
                    if group is None:
                        continue
                    if group.get("decision") != decision or group.get("reason") != reason:
                        equivalence_ok = False
                        eq_detail.append([group_id, "decision", decision, reason, group.get("decision"), group.get("reason")])
                    if kept is not None and str(group.get("kept_source_row")) != kept:
                        equivalence_ok = False
                        eq_detail.append([group_id, "kept", kept, group.get("kept_source_row")])
                    statuses = {str(pos): rows_by_pos[str(pos)].get("__duplicate_status") for pos in group.get("source_rows", []) if str(pos) in rows_by_pos}
                    if decision == "archive_redundant":
                        if sum(status in ARCHIVED for status in statuses.values()) != len(statuses) - 1 or sum(status in KEPT for status in statuses.values()) != 1:
                            equivalence_ok = False
                            eq_detail.append([group_id, "archive_statuses", statuses])
                    elif decision == "retain_all" and reason == "conflicting_payload":
                        if any(status != "conflict_retained" for status in statuses.values()) or any(str(pos) not in quarantine_by_pos for pos in group.get("source_rows", [])):
                            equivalence_ok = False
                            eq_detail.append([group_id, "conflict_statuses", statuses])
                    elif decision == "retain_all" and reason == "missing_dedupe_key":
                        if any(status != "missing_key_retained" for status in statuses.values()):
                            equivalence_ok = False
                            eq_detail.append([group_id, "missing_key_statuses", statuses])
                    elif decision == "keep":
                        if any(status != "unique" for status in statuses.values()):
                            equivalence_ok = False
                            eq_detail.append([group_id, "unique_statuses", statuses])
            else:
                if any(r.get("__duplicate_status") != "not_checked" for r in cleaned + archive):
                    equivalence_ok = False
                    eq_detail.append("key_columns_empty_status")
                if dedupe_report:
                    equivalence_ok = False
                    eq_detail.append("key_columns_empty_report_not_empty")
            check("duplicate_equivalence_recomputed_with_rules", equivalence_ok, eq_detail[:10])

        # ---- artifacts, hashes and status ----
        listed = result.get("artifacts", {})
        hash_ok = all((out / name).is_file() and digest(out / name) == value for name, value in listed.items())
        check("artifact_hashes", hash_ok, len(listed))
        check("status_is_honest", result.get("status") in {"success", "partial", "failed"} and not (result.get("status") == "success" and (quality.get("review_items") or quality.get("status") != "success")) and not (quality.get("status") == "partial" and result.get("status") == "success"), result.get("status"))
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
