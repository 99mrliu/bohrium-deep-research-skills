#!/usr/bin/env python3
"""Failure reproduction for gaps in the 72-point grouped-only baseline.

All fixtures are SYNTHETIC. This script is intentionally expected to fail before
the final workflow implements continuous regression, explicit headerless input,
and read-only SQLite input.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys


def run(case: Path, task: Path, output: Path, script: Path) -> dict:
    completed = subprocess.run(
        [sys.executable, str(script), "analyze", "--case", str(case), "--task", str(task),
         "--work", str(output.parent / (output.name + "-work")), "--output", str(output)],
        text=True, capture_output=True,
    )
    return {"returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", type=Path, default=Path(__file__).resolve().parents[1] / "scripts" / "artifact_consistency.py")
    parser.add_argument("--sandbox", type=Path, required=True)
    parser.add_argument("--final", action="store_true", help="Use the new continuous workflow and require all three former gaps to pass")
    args = parser.parse_args()
    root = args.sandbox.resolve()
    root.mkdir(parents=True, exist_ok=False)
    task = root / "task.md"
    task.write_text("# SYNTHETIC regression task\n\nToy data only; not a formal case or answer.\n", encoding="utf-8")

    rows = ["cement,slag,strength"]
    for i in range(30):
        cement = 100 + i * 3
        slag = (i % 7) * 5
        strength = 0.7 * cement + 1.2 * slag + (i % 5)
        rows.append(f"{cement},{slag},{strength}")
    rows.extend(["280,30,", "280,30,232", "100000,30,232"])
    (root / "continuous.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    continuous_case = {
        "case_id": "SYNTHETIC-CONTINUOUS-GAP", "synthetic": True,
        "analysis": {"mode": "continuous", "data": "continuous.csv", "target_column": "strength",
                     "feature_columns": ["cement", "slag"], "duplicate_policy": "drop", "outliers": "flag"},
        "output_contract": {"cleaned_data": "analysis_data.csv", "statistics": "statistics.json", "report": "report.md"},
    }
    (root / "continuous_case.json").write_text(json.dumps(continuous_case), encoding="utf-8")

    headerless = ["10,1,setosa", "11,1,setosa", "12,2,versicolor", "13,2,versicolor", "14,3,virginica", "15,3,virginica"]
    (root / "headerless.csv").write_text("\n".join(headerless) + "\n", encoding="utf-8")
    headerless_case = {
        "case_id": "SYNTHETIC-HEADERLESS-GAP", "synthetic": True,
        "analysis": {"data": "headerless.csv", "header": False,
                     "column_names": ["length", "width", "species"],
                     "group_column": "species", "value_column": "length",
                     "design": {"structure": "between_subjects", "independence": "unverified"}},
        "output_contract": {"statistics": "statistics.json", "report": "report.md"},
    }
    (root / "headerless_case.json").write_text(json.dumps(headerless_case), encoding="utf-8")

    db = root / "grouped.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE measurements (species TEXT, length REAL)")
        connection.executemany("INSERT INTO measurements VALUES (?, ?)", [("a", 1.0), ("a", 2.0), ("a", 3.0), ("b", 4.0), ("b", 5.0), ("b", 6.0)])
    sqlite_case = {
        "case_id": "SYNTHETIC-SQLITE-GAP", "synthetic": True,
        "analysis": {"data": "grouped.sqlite", "table": "measurements", "group_column": "species", "value_column": "length",
                     "design": {"structure": "between_subjects", "independence": "unverified"}},
        "output_contract": {"statistics": "statistics.json", "report": "report.md"},
    }
    (root / "sqlite_case.json").write_text(json.dumps(sqlite_case), encoding="utf-8")

    continuous_script = Path(__file__).resolve().parents[1] / "scripts" / "continuous_workflow.py" if args.final else args.script
    outcomes = {
        "continuous": run(root / "continuous_case.json", task, root / "continuous-output", continuous_script),
        "headerless": run(root / "headerless_case.json", task, root / "headerless-output", args.script),
        "sqlite": run(root / "sqlite_case.json", task, root / "sqlite-output", args.script),
    }
    print(json.dumps(outcomes, ensure_ascii=False, indent=2))
    passed = all(item["returncode"] == 0 for item in outcomes.values())
    expected_result = passed if args.final else all(item["returncode"] != 0 for item in outcomes.values())
    (root / "gap_summary.json").write_text(json.dumps({"final_mode": args.final, "expected_result": expected_result, "outcomes": outcomes}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if expected_result else 1


if __name__ == "__main__":
    raise SystemExit(main())
