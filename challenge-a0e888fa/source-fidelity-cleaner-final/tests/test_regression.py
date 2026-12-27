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
        assert len(cleaned) == 10 and len(rows(out / "duplicate_archive.csv")) == 1
        assert len({r["__source_row"] for r in cleaned}) == 10 and all(r["__source_row"] for r in cleaned)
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
        near1 = dict(base, sample_id="010", analyte="  X ", value="1000.05", unit="ug/L")
        near2 = dict(base, sample_id="010", analyte="x", value="1", unit="mg/L")
        conflict = dict(base, sample_id="011", value="2", unit="mg/L")
        conflict2 = dict(base, sample_id="011", value="3", unit="mg/L")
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
        assert len([r for r in near_cleaned if r["sample_id"].strip() == "010"]) == 1
        assert len([r for r in near_cleaned if r["sample_id"].strip() == "011"]) == 2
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

    report["all_pass"] = all(x["pass"] for x in report["tests"])
    destination = ROOT / "examples" / "synthetic" / "expected" / "regression_summary.json"
    write_json(destination, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
