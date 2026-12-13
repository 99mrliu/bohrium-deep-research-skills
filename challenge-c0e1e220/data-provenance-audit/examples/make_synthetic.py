#!/usr/bin/env python3
"""Generate clearly labelled synthetic CSV/SQLite inputs; standard library only."""

import argparse
import csv
import json
import sqlite3
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, help="Temporary example root")
    args = parser.parse_args()
    root = Path(args.output_dir).resolve()
    input_dir = root / "input"
    input_dir.mkdir(parents=True, exist_ok=True)

    header = ["id", "group", "value", "height"]
    rows = [
        ["1", "A", "10.0", "100"],
        ["2", "A", "11.0", "102"],
        ["3", "B", "", "99"],
        ["4", "B", "13.5", "105"],
        ["4", "B", "13.5", "105"],  # exact duplicate, retained by default
        ["5", "B", "100.0", "160"],  # IQR outlier, flagged but never deleted
    ]
    csv_path = input_dir / "measurements.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)

    database_path = input_dir / "measurements.sqlite"
    connection = sqlite3.connect(str(database_path))
    try:
        connection.execute('CREATE TABLE measurements (id TEXT, "group" TEXT, value TEXT, height TEXT)')
        connection.executemany(
            'INSERT INTO measurements (id, "group", value, height) VALUES (?, ?, ?, ?)',
            [[row[0], row[1], row[2] or None, row[3]] for row in rows],
        )
        connection.commit()
    finally:
        connection.close()

    case = {
        "case_id": "synthetic-provenance-001",
        "synthetic": True,
        "label": "合成示例；非真实数据，非官方答案",
        "sources": [
            {"path": "measurements.csv", "dataset": "measurements"},
            {"path": "measurements.sqlite", "dataset": "measurements", "tables": ["measurements"]},
        ],
        "constraints": {"remove_exact_duplicates": False},
        "units": {"value": "mm"},
        "output_contract": {
            "required_fields": [
                "cleaning", "descriptive", "hypothesis_test", "effect_size",
                "confidence_interval", "interpretation", "limitations", "sources",
                "uncertainty", "exceptions",
            ]
        },
    }
    (input_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (input_dir / "task.md").write_text(
        "# 合成数据上游审计\n\n"
        "这是合成示例。审计 CSV 与 SQLite 的来源哈希、模式、缺失、精确重复、异常值和清洗变化，"
        "核对二者是否表示同一批记录。不要执行或选择统计检验，不要使用任何预制答案。\n",
        encoding="utf-8",
    )
    print("Synthetic inputs written to %s" % input_dir)


if __name__ == "__main__":
    main()
