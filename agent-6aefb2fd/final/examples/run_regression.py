#!/usr/bin/env python3
"""End-to-end synthetic regression for the final multistep analysis Skill.

Every fixture is SYNTHETIC. The driver executes real subprocesses, verifies
artifacts, tests tamper rejection and deterministic reruns, and checks honest
partial results for representative failures. It does not contain formal-case
answers or benchmark scores.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hashes(root: Path) -> dict[str, str]:
    return {path.relative_to(root).as_posix(): sha(path) for path in sorted(root.rglob("*")) if path.is_file()}


def run(command: list[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update({"MPLBACKEND": "Agg", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"})
    completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
    if completed.returncode != expected:
        raise AssertionError(f"Expected exit {expected}, got {completed.returncode}: {' '.join(command)}\nSTDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}")
    return completed


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def contract() -> dict:
    names = [
        ("cleaned_data", "清洗后的分析表"), ("cleaning_log", "清洗台账"), ("outlier_flags", "IQR 标记"),
        ("statistics", "结构化统计"), ("figures", "图形目录"), ("figures_manifest", "图形清单"),
        ("report", "自动报告"), ("quality_evidence", "复核证据"), ("code", "实际代码"), ("exceptions", "异常记录"),
        ("cleaning", "清洗摘要"), ("descriptive", "描述统计"), ("hypothesis_test", "假设检验"),
        ("effect_size", "效应量"), ("confidence_interval", "置信区间"), ("interpretation", "解释"),
        ("limitations", "限制"), ("sources", "来源"), ("uncertainty", "不确定性"), ("change_records", "变更记录"),
    ]
    return {"fields": [{"name": name, "description": description} for name, description in names]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sandbox", type=Path, required=True)
    args = parser.parse_args()
    root = args.sandbox.resolve()
    root.mkdir(parents=True, exist_ok=False)
    skill = Path(__file__).resolve().parents[1]
    grouped = skill / "scripts" / "artifact_consistency.py"
    continuous = skill / "scripts" / "continuous_workflow.py"
    multivariate = skill / "scripts" / "multivariate_workflow.py"
    task = root / "task.md"
    task.write_text("# SYNTHETIC regression task\n\nAll data are toy fixtures, not formal cases or answers.\n", encoding="utf-8")
    checks: list[dict] = []

    # Grouped CSV with an exact duplicate and an IQR outlier.
    rows = ["id,group,value,note"]
    for group, base in (("a", 10), ("b", 20), ("c", 30)):
        for index in range(8):
            rows.append(f"{group}{index},{group},{base + index},ok")
    rows.extend(["a0,a,10,ok", "extreme,a,1000,review"])
    grouped_csv = root / "grouped.csv"
    grouped_csv.write_text("\n".join(rows) + "\n", encoding="utf-8")
    grouped_case = {
        "case_id": "SYNTHETIC-GROUPED-REGRESSION", "synthetic": True,
        "analysis": {"data": "grouped.csv", "group_column": "group", "value_column": "value", "design": {"structure": "between_subjects", "independence": "unverified"}, "duplicate_policy": "drop", "outliers": "flag"},
        "output_contract": contract(),
    }
    grouped_case_path = root / "grouped_case.json"
    write_json(grouped_case_path, grouped_case)
    grouped_out = root / "grouped-output"
    run([sys.executable, str(grouped), "analyze", "--case", str(grouped_case_path), "--task", str(task), "--work", str(root / "grouped-work"), "--output", str(grouped_out)])
    run([sys.executable, str(grouped), "seal", "--case", str(grouped_case_path), "--output", str(grouped_out)])
    verified = run([sys.executable, str(grouped), "verify", "--case", str(grouped_case_path), "--task", str(task), "--output", str(grouped_out)])
    grouped_result = json.loads((grouped_out / "result.json").read_text(encoding="utf-8"))
    grouped_stats = json.loads((grouped_out / "statistics.json").read_text(encoding="utf-8"))
    assert grouped_result["status"] == "success" and grouped_result["unpopulated_contract_fields"] == []
    assert grouped_stats["analysis"]["n_total"] == 26 and grouped_stats["analysis"]["n_used"] == 25
    assert grouped_stats["analysis"]["n_duplicate_rows_dropped"] == 1 and grouped_stats["analysis"]["n_outlier_cells_flagged"] == 1
    assert grouped_result["code"] == "scripts/artifact_consistency.py"
    assert isinstance(grouped_result["exceptions"], list) and isinstance(grouped_result["figures"], list)
    checks.append({"name": "grouped_cleaning_contract_verify", "status": "pass", "n_used": 25, "duplicates_dropped": 1, "outliers_flagged": 1})

    # Headerless CSV: first record must remain data.
    headerless = root / "headerless.csv"
    headerless.write_text("10,1,setosa\n11,1,setosa\n12,2,versicolor\n13,2,versicolor\n14,3,virginica\n15,3,virginica\n", encoding="utf-8")
    headerless_case = {"case_id": "SYNTHETIC-HEADERLESS", "synthetic": True, "analysis": {"data": "headerless.csv", "header": False, "column_names": ["length", "width", "species"], "group_column": "species", "value_column": "length", "design": "between_subjects"}, "output_contract": {"statistics": "statistics.json", "report": "report.md"}}
    headerless_case_path = root / "headerless_case.json"
    write_json(headerless_case_path, headerless_case)
    headerless_out = root / "headerless-output"
    run([sys.executable, str(grouped), "analyze", "--case", str(headerless_case_path), "--task", str(task), "--work", str(root / "headerless-work"), "--output", str(headerless_out)])
    run([sys.executable, str(grouped), "seal", "--case", str(headerless_case_path), "--output", str(headerless_out)])
    run([sys.executable, str(grouped), "verify", "--case", str(headerless_case_path), "--task", str(task), "--output", str(headerless_out)])
    assert json.loads((headerless_out / "statistics.json").read_text())["analysis"]["n_total"] == 6
    checks.append({"name": "headerless_first_record_preserved", "status": "pass", "n_total": 6})

    # Read-only SQLite grouped input.
    db = root / "grouped.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE measurements (species TEXT, length REAL)")
        connection.executemany("INSERT INTO measurements VALUES (?, ?)", [("a", 1.0), ("a", 2.0), ("a", 3.0), ("b", 4.0), ("b", 5.0), ("b", 6.0)])
    sqlite_case = {"case_id": "SYNTHETIC-SQLITE", "synthetic": True, "analysis": {"data": "grouped.sqlite", "table": "measurements", "group_column": "species", "value_column": "length", "design": "between_subjects"}, "output_contract": {"statistics": "statistics.json", "report": "report.md"}}
    sqlite_case_path = root / "sqlite_case.json"
    write_json(sqlite_case_path, sqlite_case)
    sqlite_out = root / "sqlite-output"
    run([sys.executable, str(grouped), "analyze", "--case", str(sqlite_case_path), "--task", str(task), "--work", str(root / "sqlite-work"), "--output", str(sqlite_out)])
    run([sys.executable, str(grouped), "seal", "--case", str(sqlite_case_path), "--output", str(sqlite_out)])
    run([sys.executable, str(grouped), "verify", "--case", str(sqlite_case_path), "--task", str(task), "--output", str(sqlite_out)])
    checks.append({"name": "sqlite_read_only_grouped", "status": "pass"})

    # CSV-versus-SQLite logical reconciliation, including mismatch detection.
    audit_db = root / "audit.sqlite"
    audit_rows = list(csv.DictReader(grouped_csv.open(encoding="utf-8")))
    with sqlite3.connect(audit_db) as connection:
        connection.execute('CREATE TABLE measurements (id TEXT, "group" TEXT, value REAL, note TEXT)')
        connection.executemany("INSERT INTO measurements VALUES (?, ?, ?, ?)", [(row["id"], row["group"], float(row["value"]), row["note"]) for row in audit_rows])
    audit_script = skill / "scripts" / "source_audit.py"
    audit_output = root / "source_audit.json"
    run([sys.executable, str(audit_script), "--left", str(grouped_csv), "--right", str(audit_db), "--table", "measurements", "--output", str(audit_output)])
    assert json.loads(audit_output.read_text())["status"] == "identical"
    with sqlite3.connect(audit_db) as connection:
        connection.execute("UPDATE measurements SET value = value + 1 WHERE rowid = 1")
    run([sys.executable, str(audit_script), "--left", str(grouped_csv), "--right", str(audit_db), "--table", "measurements", "--output", str(audit_output)], expected=2)
    assert json.loads(audit_output.read_text())["status"] == "mismatch"
    checks.append({"name": "csv_sqlite_reconciliation_and_mismatch", "status": "pass"})

    # Continuous CSV with duplicate, missing, nonnumeric, and outlier rows.
    continuous_rows = ["cement,slag,strength"]
    for index in range(36):
        cement, slag = 100 + index * 3, (index % 7) * 5
        strength = 0.7 * cement + 1.2 * slag + (index % 5)
        continuous_rows.append(f"{cement},{slag},{strength}")
    continuous_rows.extend(["280,30,", "bad,30,232", "100000,30,232", continuous_rows[1]])
    continuous_csv = root / "continuous.csv"
    continuous_csv.write_text("\n".join(continuous_rows) + "\n", encoding="utf-8")
    continuous_case = {"case_id": "SYNTHETIC-CONTINUOUS-REGRESSION", "synthetic": True, "analysis": {"mode": "continuous", "data": "continuous.csv", "target_column": "strength", "feature_columns": ["cement", "slag"], "duplicate_policy": "drop", "outliers": "flag"}, "output_contract": contract()}
    continuous_case_path = root / "continuous_case.json"
    write_json(continuous_case_path, continuous_case)
    continuous_out = root / "continuous-output"
    continuous_command = [sys.executable, str(continuous), "analyze", "--case", str(continuous_case_path), "--task", str(task), "--work", str(root / "continuous-work"), "--output", str(continuous_out)]
    run(continuous_command)
    run([sys.executable, str(continuous), "seal", "--case", str(continuous_case_path), "--output", str(continuous_out)])
    run([sys.executable, str(continuous), "verify", "--case", str(continuous_case_path), "--task", str(task), "--output", str(continuous_out)])
    continuous_result = json.loads((continuous_out / "result.json").read_text(encoding="utf-8"))
    continuous_stats = json.loads((continuous_out / "statistics.json").read_text(encoding="utf-8"))
    assert continuous_result["status"] == "success" and continuous_result["unpopulated_contract_fields"] == []
    assert continuous_stats["analysis"]["n_total"] == 40 and continuous_stats["analysis"]["n_used"] == 37
    assert continuous_stats["analysis"]["n_duplicate_rows_dropped"] == 1 and continuous_stats["analysis"]["n_outlier_cells_flagged"] >= 1
    assert continuous_result["code"] == "scripts/continuous_workflow.py"
    assert continuous_stats["model"]["n"] == 37 and continuous_stats["model"]["rank"] == 3
    assert all(row["vif"] >= 1.0 - 1e-12 for row in continuous_stats["model"]["vif"])
    checks.append({"name": "continuous_cleaning_model_contract_verify", "status": "pass", "n_used": 37, "r_squared": continuous_stats["model"]["r_squared"], "vif": [row["vif"] for row in continuous_stats["model"]["vif"]]})

    # Optional independent numerical cross-check against statsmodels when present.
    try:
        import numpy as np
        import pandas as pd
        import statsmodels.api as sm
        frame = pd.read_csv(continuous_out / "analysis_data.csv")
        raw_x = frame[["cement", "slag"]].to_numpy(dtype=float)
        raw_y = frame["strength"].to_numpy(dtype=float)
        z = (raw_x - raw_x.mean(axis=0)) / raw_x.std(axis=0, ddof=0)
        zy = (raw_y - raw_y.mean()) / raw_y.std(ddof=0)
        independent = sm.OLS(zy, sm.add_constant(z)).fit()
        assert math.isclose(independent.rsquared, continuous_stats["model"]["r_squared"], rel_tol=1e-12, abs_tol=1e-12)
        for index, row in enumerate(continuous_stats["model"]["coefficients"], 1):
            assert math.isclose(independent.params[index], row["beta_standardized"], rel_tol=1e-12, abs_tol=1e-12)
            assert math.isclose(independent.pvalues[index], row["p_value"], rel_tol=1e-12, abs_tol=1e-12)
        checks.append({"name": "continuous_statsmodels_independent_crosscheck", "status": "pass", "r_squared": independent.rsquared})
    except ImportError:
        checks.append({"name": "continuous_statsmodels_independent_crosscheck", "status": "skipped_optional_dependency"})

    # Determinism: same input, same output path, repeated analyze/seal.
    before = tree_hashes(continuous_out)
    run(continuous_command)
    run([sys.executable, str(continuous), "seal", "--case", str(continuous_case_path), "--output", str(continuous_out)])
    after = tree_hashes(continuous_out)
    assert before == after, "Deterministic rerun changed output bytes"
    checks.append({"name": "continuous_deterministic_rerun", "status": "pass", "files_compared": len(before)})

    # Tamper rejection and restoration.
    report = continuous_out / "report.md"
    original = report.read_bytes()
    report.write_bytes(original + b"\nTAMPERED\n")
    run([sys.executable, str(continuous), "verify", "--case", str(continuous_case_path), "--task", str(task), "--output", str(continuous_out)], expected=1)
    report.write_bytes(original)
    run([sys.executable, str(continuous), "seal", "--case", str(continuous_case_path), "--output", str(continuous_out)])
    run([sys.executable, str(continuous), "verify", "--case", str(continuous_case_path), "--task", str(task), "--output", str(continuous_out)])
    checks.append({"name": "continuous_tamper_reject_restore", "status": "pass"})

    # Original multivariate workflow still runs and verifies.
    multi_out = root / "multi-output"
    run([sys.executable, str(multivariate), "run", "--case", str(skill / "examples" / "synthetic_multivariate_case.json"), "--task", str(skill / "examples" / "task.md"), "--work", str(root / "multi-work"), "--output", str(multi_out), "--script", str(grouped)])
    run([sys.executable, str(multivariate), "verify", "--case", str(skill / "examples" / "synthetic_multivariate_case.json"), "--task", str(skill / "examples" / "task.md"), "--work", str(root / "multi-verify-work"), "--output", str(multi_out), "--script", str(grouped)])
    checks.append({"name": "original_multivariate_regression", "status": "pass"})

    # Representative failures must preserve honest partial and contract fields.
    failure_cases = []
    missing = dict(continuous_case)
    missing["case_id"] = "SYNTHETIC-FAIL-MISSING"
    missing["analysis"] = dict(continuous_case["analysis"], feature_columns=["not_a_column"])
    failure_cases.append(("missing_column", missing, continuous))
    rank_deficient = dict(continuous_case)
    rank_deficient["case_id"] = "SYNTHETIC-FAIL-RANK"
    rank_deficient["analysis"] = dict(continuous_case["analysis"], feature_columns=["cement", "cement_copy"])
    rank_csv = root / "rank.csv"
    source_lines = continuous_csv.read_text().splitlines()
    rank_lines = [source_lines[0] + ",cement_copy"] + [line + "," + line.split(",")[0] for line in source_lines[1:]]
    rank_csv.write_text("\n".join(rank_lines) + "\n", encoding="utf-8")
    rank_deficient["analysis"]["data"] = "rank.csv"
    failure_cases.append(("rank_deficient", rank_deficient, continuous))
    bad_sqlite = dict(sqlite_case)
    bad_sqlite["case_id"] = "SYNTHETIC-FAIL-SQLITE"
    bad_sqlite["analysis"] = dict(sqlite_case["analysis"], table="missing_table")
    failure_cases.append(("sqlite_missing_table", bad_sqlite, grouped))
    for name, case_value, script in failure_cases:
        case_path = root / f"{name}_case.json"
        write_json(case_path, case_value)
        output = root / f"{name}-output"
        completed = run([sys.executable, str(script), "analyze", "--case", str(case_path), "--task", str(task), "--work", str(root / f"{name}-work"), "--output", str(output)], expected=1)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "partial" and result["case_id"] == case_value["case_id"]
        assert result["output_contract"] == case_value["output_contract"] and result["errors"]
        for spec in case_value["output_contract"].get("fields", []):
            assert spec["name"] in result
        checks.append({"name": f"honest_partial_{name}", "status": "pass", "error": result["errors"][0]})

    summary = {"status": "PASS", "synthetic": True, "checks": checks, "check_count": len(checks)}
    write_json(root / "regression_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
