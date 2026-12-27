#!/usr/bin/env python3
"""Local regression, failure reproduction and determinism checks (synthetic only)."""
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "synthetic"
CLEAN = ROOT / "scripts" / "fidelity_clean.py"
VERIFY = ROOT / "scripts" / "verify_fidelity.py"
INSPECT = ROOT / "scripts" / "inspect_case.py"
CHECK_RULES = ROOT / "scripts" / "check_rules.py"
PORTABLE = ["cleaned.csv", "duplicate_archive.csv", "quarantine.csv", "dedupe_report.json", "source_cells.jsonl", "cell_ledger.jsonl", "quality.json", "quality_report.md", "analysis_readiness.json", "chart_spec.json"]


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_clean(case, table, rules, work, output, expected=0):
    proc = subprocess.run([sys.executable, str(CLEAN), "--case", str(case), "--table", str(table), "--rules", str(rules), "--work", str(work), "--output", str(output)], text=True, capture_output=True)
    assert proc.returncode == expected, (proc.returncode, proc.stdout, proc.stderr)
    return proc


def run_verify(case, table, rules, output, expected=0):
    proc = subprocess.run([sys.executable, str(VERIFY), "--case", str(case), "--table", str(table), "--rules", str(rules), "--output", str(output)], text=True, capture_output=True)
    assert proc.returncode == expected, (proc.returncode, proc.stdout, proc.stderr)
    return json.loads((output / "verification.json").read_text(encoding="utf-8"))


def rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def portable_hashes(output):
    return {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in PORTABLE}


def main():
    report = {"synthetic_only": True, "tests": []}
    with tempfile.TemporaryDirectory(prefix="fidelity-regression-") as tmp:
        tmp = Path(tmp)
        case = EXAMPLE / "case.json"
        rules = json.loads((EXAMPLE / "rules.json").read_text(encoding="utf-8"))
        table = tmp / "table.csv"
        shutil.copyfile(EXAMPLE / "table_utf8.csv", table)

        # 1. Baseline end to end, including the newly enforced source-row lineage.
        out = tmp / "baseline"
        run_clean(case, table, EXAMPLE / "rules.json", tmp / "work1", out)
        verdict = run_verify(case, table, EXAMPLE / "rules.json", out)
        assert verdict["all_pass"] and len(verdict["checks"]) >= 15
        cleaned = rows(out / "cleaned.csv")
        assert len(cleaned) == 11 and len(rows(out / "duplicate_archive.csv")) == 1
        assert len({r["__source_row"] for r in cleaned}) == 11 and all(r["__source_row"] for r in cleaned)
        first = next(r for r in cleaned if r["sample_id"] == "001")
        assert first["temp_error__value"] == "0.5" and first["temp_error__unit"] == "K"
        assert first["temp__value"] == "298.15" and first["temp__pm"] == "0.5"
        report["tests"].append({"name": "baseline_e2e_and_lineage", "pass": True, "checks": len(verdict["checks"])})

        # 2. Determinism across independent work/output directories.
        out2 = tmp / "baseline2"
        run_clean(case, table, EXAMPLE / "rules.json", tmp / "work2", out2)
        run_verify(case, table, EXAMPLE / "rules.json", out2)
        assert portable_hashes(out) == portable_hashes(out2)
        report["tests"].append({"name": "byte_determinism", "pass": True, "files": len(PORTABLE)})

        # 3. Failure reproduction: stale hash, corrupt candidate, and missing unit zero.
        bad_rules = dict(rules)
        bad_rules["input_sha256"] = "0" * 64
        bad_rules_path = tmp / "bad-rules.json"
        write_json(bad_rules_path, bad_rules)
        failed = tmp / "failed"
        run_clean(case, table, bad_rules_path, tmp / "badwork", failed, expected=2)
        assert json.loads((failed / "result.json").read_text())["status"] == "failed"
        report["tests"].append({"name": "stale_hash_failure", "pass": True})
        stale = tmp / "stale-output"
        shutil.copytree(out, stale)
        run_clean(case, table, bad_rules_path, tmp / "badwork2", stale, expected=2)
        assert json.loads((stale / "result.json").read_text())["status"] == "failed"
        assert not (stale / "cleaned.csv").exists()
        report["tests"].append({"name": "failed_rerun_removes_stale_success_artifacts", "pass": True})
        corrupt = tmp / "corrupt"
        shutil.copytree(out, corrupt)
        target = corrupt / "cleaned.csv"
        target.write_text(target.read_text(encoding="utf-8").replace("298.15", "9.9", 1), encoding="utf-8")
        run_verify(case, table, EXAMPLE / "rules.json", corrupt, expected=3)
        report["tests"].append({"name": "candidate_tamper_detected", "pass": True})
        unit_rows = rows(table)
        extra = dict(unit_rows[0])
        extra.update(sample_id="unit-zero", value="0", unit="")
        with table.open("a", encoding="utf-8", newline="") as handle:
            csv.DictWriter(handle, fieldnames=list(unit_rows[0]), lineterminator="\n").writerow(extra)
        unit_out = tmp / "unit-zero"
        run_clean(case, table, EXAMPLE / "rules.json", tmp / "unitwork", unit_out)
        unit_cleaned = {r["sample_id"]: r for r in rows(unit_out / "cleaned.csv")}
        assert unit_cleaned["unit-zero"]["value__status"] == "invalid_or_unresolved"
        assert unit_cleaned["unit-zero"]["value__value"] == ""
        assert json.loads((unit_out / "result.json").read_text())["status"] == "partial"
        report["tests"].append({"name": "missing_unit_zero_not_observed", "pass": True})
        shutil.copyfile(EXAMPLE / "table_utf8.csv", table)

        # 4. Normalized/near duplicates and missing primary keys.
        near_rules = json.loads(json.dumps(rules))
        near_rules["dedupe"]["compare_normalized"] = True
        near_rules["dedupe"]["near_duplicates"] = [{"column": "value", "absolute_tolerance": "0.0001"}]
        near_path = tmp / "near-rules.json"
        write_json(near_path, near_rules)
        near_rows = rows(table)
        base = next(r for r in near_rows if r["sample_id"] == "004")
        near1 = dict(base, sample_id="n010", analyte="  X ", value="1000.05", unit="ug/L")
        near2 = dict(base, sample_id="n010", analyte="x", value="1", unit="mg/L")
        conflict = dict(base, sample_id="n011", value="2", unit="mg/L")
        conflict2 = dict(base, sample_id="n011", value="3", unit="mg/L")
        missing1 = dict(base, sample_id="", value="3", unit="mg/L")
        missing2 = dict(base, sample_id=" ", value="4", unit="mg/L")
        with table.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(near_rows[0]), lineterminator="\n")
            for row in (near1, near2, conflict, conflict2, missing1, missing2):
                writer.writerow(row)
        near_out = tmp / "near"
        run_clean(case, table, near_path, tmp / "nearwork", near_out)
        run_verify(case, table, near_path, near_out)
        near_cleaned = rows(near_out / "cleaned.csv")
        assert len(rows(near_out / "duplicate_archive.csv")) == 2, (len(rows(near_out / "duplicate_archive.csv")), json.loads((near_out / "quality.json").read_text())["review_items"], rows(near_out / "duplicate_archive.csv"))  # baseline exact + one normalized
        assert len([r for r in near_cleaned if r["sample_id"].strip() == "n010"]) == 1
        assert len([r for r in near_cleaned if r["sample_id"].strip() == "n011"]) == 2
        assert len([r for r in near_cleaned if not r["sample_id"].strip()]) == 2
        assert all(r["__duplicate_status"] == "missing_key_retained" for r in near_cleaned if not r["sample_id"].strip())
        report["tests"].append({"name": "normalized_near_duplicate_conflict_missing_key", "pass": True})
        shutil.copyfile(EXAMPLE / "table_utf8.csv", table)

        # 5. Invalid interval, negative uncertainty and integer type consistency.
        invalid_rows = rows(table)
        inv1 = dict(invalid_rows[0], sample_id="bad-range", temp_range="30..20 degC")
        inv2 = dict(invalid_rows[0], sample_id="bad-pm", temp_error="-1 degC")
        with table.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(invalid_rows[0]), lineterminator="\n")
            writer.writerows([inv1, inv2])
        invalid_out = tmp / "invalid"
        run_clean(case, table, EXAMPLE / "rules.json", tmp / "invalidwork", invalid_out)
        run_verify(case, table, EXAMPLE / "rules.json", invalid_out)
        invalid_cleaned = {r["sample_id"]: r for r in rows(invalid_out / "cleaned.csv")}
        assert invalid_cleaned["bad-range"]["temp_range__status"] == "invalid_or_unresolved"
        assert invalid_cleaned["bad-pm"]["temp_error__status"] == "invalid_or_unresolved"
        report["tests"].append({"name": "interval_pm_validation", "pass": True})

        mini_case = tmp / "mini-case.json"
        write_json(mini_case, {"case_id": "synthetic-integer", "output_contract": {"status": {}, "cleaned_table": {}, "quality": {}}})
        mini_table = tmp / "mini.csv"
        mini_table.write_text("id,count,unit\na,1.5,count\nb,2,count\n", encoding="utf-8")
        mini_rules = tmp / "mini-rules.json"
        write_json(mini_rules, {"columns": {"id": {"kind": "text"}, "count": {"kind": "decimal", "data_type": "integer", "unit_column": "unit", "target_unit": "count", "conversions": {"count": {"scale": "1", "offset": "0"}}}}, "dedupe": {"key": ["id"]}})
        mini_out = tmp / "mini-out"
        run_clean(mini_case, mini_table, mini_rules, tmp / "miniwork", mini_out)
        mini = {r["id"]: r for r in rows(mini_out / "cleaned.csv")}
        assert mini["a"]["count__status"] == "invalid_or_unresolved" and mini["b"]["count__value"] == "2"
        report["tests"].append({"name": "integer_type_consistency", "pass": True})

        # 5b. Header-only input is a failed run, not a successful empty result.
        empty_table = tmp / "empty.csv"
        empty_table.write_text("id,count,unit\n", encoding="utf-8")
        empty_out = tmp / "empty-out"
        run_clean(mini_case, empty_table, mini_rules, tmp / "emptywork", empty_out, expected=2)
        assert json.loads((empty_out / "result.json").read_text())["status"] == "failed"
        assert not (empty_out / "cleaned.csv").exists()
        report["tests"].append({"name": "header_only_empty_table_failure", "pass": True})

        # 6. Reordering must not change scientific rows or representative payload.
        original = rows(EXAMPLE / "table_utf8.csv")
        shuffled = tmp / "shuffled.csv"
        with shuffled.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(original[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(reversed(original))
        shuffled_out = tmp / "shuffled-out"
        run_clean(case, shuffled, EXAMPLE / "rules.json", tmp / "shuffledwork", shuffled_out)
        run_verify(case, shuffled, EXAMPLE / "rules.json", shuffled_out)
        def scientific(output):
            return sorted([json.dumps({k: v for k, v in r.items() if not k.startswith("__")}, sort_keys=True, ensure_ascii=False) for r in rows(output / "cleaned.csv")])
        assert scientific(out) == scientific(shuffled_out)
        assert len(rows(shuffled_out / "duplicate_archive.csv")) == 1
        report["tests"].append({"name": "row_reorder_scientific_invariance", "pass": True})

        # 7. Symbolic <LOD and numeric <limit LOD semantics.
        lod_table = tmp / "lod.csv"
        lod_base = rows(EXAMPLE / "table_utf8.csv")
        shutil.copyfile(EXAMPLE / "table_utf8.csv", lod_table)
        with lod_table.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(lod_base[0]), lineterminator="\n")
            symbolic = dict(lod_base[0], sample_id="lod-sym", value="<LOD", unit="mg/L")
            numeric = dict(lod_base[0], sample_id="lod-num", value="<2500", unit="ug/L")
            writer.writerow(symbolic)
            writer.writerow(numeric)
        lod_out = tmp / "lod-out"
        run_clean(case, lod_table, EXAMPLE / "rules.json", tmp / "lodwork", lod_out)
        lod_verdict = run_verify(case, lod_table, EXAMPLE / "rules.json", lod_out)
        lod_cleaned = {r["sample_id"]: r for r in rows(lod_out / "cleaned.csv")}
        assert lod_verdict["all_pass"]
        assert lod_cleaned["lod-sym"]["value__status"] == "below_lod" and lod_cleaned["lod-sym"]["value__value"] == ""
        assert lod_cleaned["lod-sym"]["value__lod_limit"] == "LOD"
        assert lod_cleaned["lod-num"]["value__lod_limit"] == "2.500" and lod_cleaned["lod-num"]["value__value"] == ""
        lod_quality = json.loads((lod_out / "quality.json").read_text())
        assert lod_quality["fields"]["value"]["lod_numeric_limit_cells"] == 2 and lod_quality["fields"]["value"]["lod_symbolic_limit_cells"] == 2
        report["tests"].append({"name": "symbolic_and_numeric_lod", "pass": True})

        # 8. Interval endpoints are affine; declared differences are scale-only.
        range_case = tmp / "range-case.json"
        write_json(range_case, {"case_id": "synthetic-range", "output_contract": {"status": {}, "cleaned_table": {}, "quality": {}}})
        range_table = tmp / "range.csv"
        range_table.write_text("id,range_c,span_c,unit\nr1,20..30,5..10,degC\n", encoding="utf-8")
        range_rules = tmp / "range-rules.json"
        write_json(range_rules, {"columns": {
            "id": {"kind": "text"},
            "range_c": {"kind": "decimal", "unit_column": "unit", "target_unit": "K", "quantity_kind": "interval", "conversions": {"degC": {"scale": "1", "offset": "273.15"}}},
            "span_c": {"kind": "decimal", "unit_column": "unit", "target_unit": "K", "quantity_kind": "difference", "conversions": {"degC": {"scale": "1", "offset": "273.15"}}}
        }, "dedupe": {"key": ["id"]}})
        range_out = tmp / "range-out"
        run_clean(range_case, range_table, range_rules, tmp / "rangework", range_out)
        run_verify(range_case, range_table, range_rules, range_out)
        range_row = rows(range_out / "cleaned.csv")[0]
        assert range_row["range_c__interval_low"] == "293.15" and range_row["range_c__interval_high"] == "303.15"
        assert range_row["span_c__interval_low"] == "5" and range_row["span_c__interval_high"] == "10"
        report["tests"].append({"name": "interval_affine_and_difference_scale", "pass": True})

        # 9. Tolerance-free normalized equivalence with a text unit column.
        unit_case = tmp / "unit-case.json"
        write_json(unit_case, {"case_id": "synthetic-unit-compare", "output_contract": {"status": {}, "cleaned_table": {}, "quality": {}}})
        unit_table = tmp / "unit-table.csv"
        unit_table.write_text("id,val,unit\nA,1000,ug/L\nA,1,mg/L\nB,2,mg/L\nB,3,mg/L\nC,1.0,mg/L\nC,1,mg/L\n", encoding="utf-8")
        unit_rules = tmp / "unit-rules.json"
        write_json(unit_rules, {"columns": {
            "id": {"kind": "text"},
            "unit": {"kind": "text", "normalize": ["strip", "nfkc"]},
            "val": {"kind": "decimal", "unit_column": "unit", "target_unit": "mg/L", "conversions": {"mg/L": {"scale": "1"}, "ug/L": {"scale": "0.001"}}}
        }, "dedupe": {"key": ["id"], "compare": ["id", "val", "unit"], "compare_normalized": True}})
        unit_out = tmp / "unit-out"
        run_clean(unit_case, unit_table, unit_rules, tmp / "unitwork", unit_out)
        unit_verdict = run_verify(unit_case, unit_table, unit_rules, unit_out)
        assert unit_verdict["all_pass"]
        unit_cleaned = rows(unit_out / "cleaned.csv")
        assert len(unit_cleaned) == 4 and len(rows(unit_out / "duplicate_archive.csv")) == 2
        assert sorted(r["id"] for r in unit_cleaned) == ["A", "B", "B", "C"]
        unit_quality = json.loads((unit_out / "quality.json").read_text())
        assert unit_quality["normalized_duplicate_groups"] == 2 and unit_quality["conflict_groups"] == 1
        report["tests"].append({"name": "normalized_equivalence_with_text_unit_column", "pass": True})

        # 10. A typo'd rule key fails before cleaning and clears stale artifacts.
        typo_rules = json.loads(json.dumps(rules))
        typo_rules["columns"]["value"]["missing_token"] = typo_rules["columns"]["value"].pop("missing_tokens")
        typo_path = tmp / "typo-rules.json"
        write_json(typo_path, typo_rules)
        typo_out = tmp / "typo-out"
        shutil.copytree(out, typo_out)
        run_clean(case, table, typo_path, tmp / "typowork", typo_out, expected=2)
        typo_result = json.loads((typo_out / "result.json").read_text())
        assert typo_result["status"] == "failed" and typo_result["stage"] == "validate_rules"
        assert not (typo_out / "cleaned.csv").exists() and not (typo_out / "quality.json").exists()
        report["tests"].append({"name": "unknown_rule_key_rejected_and_stale_cleared", "pass": True})

        # 11. Malformed rules JSON also clears prior successful artifacts.
        malformed_path = tmp / "malformed-rules.json"
        malformed_path.write_text("{not-json", encoding="utf-8")
        malformed_out = tmp / "malformed-out"
        shutil.copytree(out, malformed_out)
        run_clean(case, table, malformed_path, tmp / "malformedwork", malformed_out, expected=2)
        malformed_result = json.loads((malformed_out / "result.json").read_text())
        assert malformed_result["status"] == "failed" and malformed_result["stage"] == "read_case_rules"
        assert not (malformed_out / "cleaned.csv").exists()
        report["tests"].append({"name": "malformed_rules_failure_clears_stale_outputs", "pass": True})

        # 12. A declared unit_column that is absent must fail, never assume target unit.
        missing_unit_table = tmp / "missing-unit-column.csv"
        missing_unit_table.write_text("id,val\na,0\n", encoding="utf-8")
        missing_unit_rules = tmp / "missing-unit-rules.json"
        write_json(missing_unit_rules, {"columns": {"id": {"kind": "text"}, "val": {"kind": "decimal", "unit_column": "unit", "target_unit": "mg/L", "conversions": {"mg/L": {"scale": "1"}}}}, "dedupe": {"key": ["id"]}})
        missing_unit_out = tmp / "missing-unit-out"
        run_clean(range_case, missing_unit_table, missing_unit_rules, tmp / "missingunitwork", missing_unit_out, expected=2)
        missing_unit_result = json.loads((missing_unit_out / "result.json").read_text())
        assert missing_unit_result["status"] == "failed" and "unit_column" in " ".join(missing_unit_result.get("errors", []))
        report["tests"].append({"name": "absent_unit_column_structural_failure", "pass": True})

        # 13. Blank records are counted and source_row keeps the original CSV record ordinal.
        ordinal_table = tmp / "ordinal.csv"
        ordinal_table.write_text("id,count,unit\na,1,count\n\nb,2,count\n\n", encoding="utf-8")
        ordinal_rules = tmp / "ordinal-rules.json"
        write_json(ordinal_rules, {"columns": {"id": {"kind": "text"}, "count": {"kind": "decimal", "unit_column": "unit", "target_unit": "count", "conversions": {"count": {"scale": "1"}}}}, "dedupe": {"key": ["id"]}})
        ordinal_out = tmp / "ordinal-out"
        run_clean(mini_case, ordinal_table, ordinal_rules, tmp / "ordinalwork", ordinal_out)
        ordinal_verdict = run_verify(mini_case, ordinal_table, ordinal_rules, ordinal_out)
        ordinal_rows = rows(ordinal_out / "cleaned.csv")
        ordinal_quality = json.loads((ordinal_out / "quality.json").read_text())
        assert ordinal_verdict["all_pass"]
        assert {r["__source_row"] for r in ordinal_rows} == {"2", "4"}
        assert ordinal_quality["blank_records_skipped"] == 2
        report["tests"].append({"name": "blank_records_counted_and_ordinal_stable", "pass": True})

        # 14. Read-only input reconnaissance and work-only rules preflight.
        scan_input = tmp / "scan-input"
        scan_input.mkdir()
        shutil.copyfile(EXAMPLE / "case.json", scan_input / "case.json")
        shutil.copyfile(EXAMPLE / "table_utf8.csv", scan_input / "table.csv")
        scan_work = tmp / "scan-work"
        scan_proc = subprocess.run([sys.executable, str(INSPECT), "--input", str(scan_input), "--work", str(scan_work)], text=True, capture_output=True)
        assert scan_proc.returncode == 0, scan_proc.stderr
        scan = json.loads((scan_work / "input_scan.json").read_text(encoding="utf-8"))
        assert scan["tables"][0]["header"][0] == "sample_id" and scan["tables"][0]["data_rows"] == 12
        assert scan["tables"][0]["sha256"] == hashlib.sha256((scan_input / "table.csv").read_bytes()).hexdigest()
        pre_work = tmp / "pre-work"
        pre_proc = subprocess.run([sys.executable, str(CHECK_RULES), "--case", str(EXAMPLE / "case.json"), "--table", str(EXAMPLE / "table_utf8.csv"), "--rules", str(EXAMPLE / "rules.json"), "--work", str(pre_work)], text=True, capture_output=True)
        assert pre_proc.returncode == 0, pre_proc.stderr
        pre = json.loads((pre_work / "rules_check.json").read_text(encoding="utf-8"))
        assert pre["preview_status"] == "partial" and pre["predicted_review_count"] == 1
        assert pre["coverage"]["fields"]["value"]["unmapped_or_missing_units"] == []
        assert pre["coverage"]["unconfigured_columns"] == ["unit", "temp_unit", "group"]
        assert (pre_work / "preflight" / "cleaned.csv").is_file()
        report["tests"].append({"name": "input_inspection_and_rules_preflight", "pass": True})

        # 15. Explicit GB18030 decoding is recorded and round-trips non-English headers.
        gb_case = tmp / "gb-case.json"
        write_json(gb_case, {"case_id": "synthetic-gb18030", "output_contract": {"status": {}, "cleaned_table": {}}})
        gb_table = tmp / "gb-table.csv"
        gb_table.write_bytes("编号,数值,单位\n甲,1.5,毫克/升\n乙,2,毫克/升\n".encode("gb18030"))
        gb_rules = tmp / "gb-rules.json"
        write_json(gb_rules, {"encoding": "gb18030", "columns": {
            "编号": {"kind": "text"},
            "数值": {"kind": "decimal", "unit_column": "单位", "unit": "毫克/升", "target_unit": "毫克/升", "conversions": {"毫克/升": {"scale": "1"}}}
        }, "dedupe": {"key": ["编号"]}})
        gb_out = tmp / "gb-out"
        run_clean(gb_case, gb_table, gb_rules, tmp / "gbwork", gb_out)
        gb_verdict = run_verify(gb_case, gb_table, gb_rules, gb_out)
        gb_quality = json.loads((gb_out / "quality.json").read_text(encoding="utf-8"))
        gb_manifest = json.loads((gb_out / "run_manifest.json").read_text(encoding="utf-8"))
        assert gb_verdict["all_pass"] and gb_manifest["decode"]["selected"] == "gb18030"
        assert gb_quality["input_rows"] == 2 and gb_quality["fields"]["数值"]["observed_cells"] == 2
        report["tests"].append({"name": "explicit_gb18030_decode_recorded", "pass": True})

        # 16. Omitting a dedupe key must mean "not checked", never one artificial conflict group.
        nokey_table = tmp / "nokey.csv"
        nokey_table.write_text("id,val,unit\na,1,mg/L\nb,2,mg/L\nc,3,mg/L\n", encoding="utf-8")
        nokey_rules = tmp / "nokey-rules.json"
        write_json(nokey_rules, {"columns": {"id": {"kind": "text"}, "val": {"kind": "decimal", "unit_column": "unit", "target_unit": "mg/L", "conversions": {"mg/L": {"scale": "1"}}}}})
        nokey_out = tmp / "nokey-out"
        run_clean(mini_case, nokey_table, nokey_rules, tmp / "nokeywork", nokey_out)
        nokey_verdict = run_verify(mini_case, nokey_table, nokey_rules, nokey_out)
        nokey_cleaned = rows(nokey_out / "cleaned.csv")
        nokey_quality = json.loads((nokey_out / "quality.json").read_text(encoding="utf-8"))
        assert nokey_verdict["all_pass"] and len(nokey_cleaned) == 3
        assert all(r["__duplicate_status"] == "not_checked" for r in nokey_cleaned)
        assert nokey_quality["conflict_groups"] == 0 and nokey_quality["quarantine_rows_subset"] == 0
        assert json.loads((nokey_out / "dedupe_report.json").read_text(encoding="utf-8")) == []
        report["tests"].append({"name": "no_dedupe_key_means_not_checked", "pass": True})

    report["all_pass"] = all(x["pass"] for x in report["tests"])
    destination = ROOT / "examples" / "synthetic" / "expected" / "regression_summary.json"
    write_json(destination, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
