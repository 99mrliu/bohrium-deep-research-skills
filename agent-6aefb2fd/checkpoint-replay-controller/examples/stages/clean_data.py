#!/usr/bin/env python3
"""Synthetic clean stage: deduplicate IDs and group-median imputation."""

import argparse
import csv
import json
import math
import os
from pathlib import Path
import statistics
import tempfile


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(path.parent), prefix=".clean-", text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def atomic_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("只接受有限数值")
    return format(result, ".15g")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--rules", required=True)
    args = parser.parse_args()
    with Path(args.input).open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    unique = []
    duplicates = []
    seen = set()
    for row in rows:
        if row["sample_id"] in seen:
            duplicates.append(row["sample_id"])
            continue
        seen.add(row["sample_id"])
        unique.append(row)
    group_values = {}
    for row in unique:
        if row["value"].strip():
            value = float(row["value"])
            if not math.isfinite(value):
                raise ValueError("只接受有限数值")
            group_values.setdefault(row["group"], []).append(value)
    medians = {group: statistics.median(values) for group, values in group_values.items()}
    cleaned = []
    imputed = []
    for row in unique:
        was_imputed = not row["value"].strip()
        if was_imputed:
            if row["group"] not in medians:
                raise ValueError("组 %s 无可用中位数" % row["group"])
            value = number(medians[row["group"]])
            imputed.append(row["sample_id"])
        else:
            value = number(row["value"])
        cleaned.append(
            {
                "sample_id": row["sample_id"],
                "group": row["group"],
                "value": value,
                "imputed": "true" if was_imputed else "false",
                "synthetic": "true",
            }
        )
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(output_path.parent), prefix=".csv-", text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=["sample_id", "group", "value", "imputed", "synthetic"],
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(cleaned)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, output_path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    rules = {
        "synthetic": True,
        "input_rows": len(rows),
        "output_rows": len(cleaned),
        "duplicates_removed": duplicates,
        "missing_imputed": imputed,
        "group_medians": {key: number(value) for key, value in sorted(medians.items())},
        "rules": [
            "按 sample_id 去重并保留首次出现记录",
            "缺失 value 用同组非缺失值的中位数填补",
            "不静默删除缺失记录；所有变更写入本规则文件",
        ],
    }
    atomic_json(Path(args.rules), rules)
    print(json.dumps({"synthetic": True, "stage": "clean", "rows": len(cleaned)}, sort_keys=True))


if __name__ == "__main__":
    main()
