#!/usr/bin/env python3
"""Synthetic descriptive statistics stage with an explicit fail-once hook."""

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(path.parent), prefix=".analyze-", text=True)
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


def rounded(value):
    return float(format(value, ".12g"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--fail-once", help="仅合成演示使用的一次性故障标记")
    args = parser.parse_args()
    if args.fail_once:
        marker = Path(args.fail_once)
        if marker.exists():
            consumed = marker.with_name(marker.name + ".consumed")
            if consumed.exists():
                raise RuntimeError("拒绝覆盖已保留的故障标记")
            atomic_json(
                marker.parent / "analyze_partial.json",
                {
                    "synthetic": True,
                    "status": "partial",
                    "reason": "intentional one-time analyze failure",
                },
            )
            marker.rename(consumed)
            print("synthetic intentional one-time analyze failure", file=sys.stderr)
            return 42
    input_path = Path(args.input)
    with input_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("清洗表为空")
    grouped = {}
    all_values = []
    for row in rows:
        value = float(row["value"])
        if not math.isfinite(value):
            raise ValueError("只接受有限数值")
        grouped.setdefault(row["group"], []).append(value)
        all_values.append(value)
    groups = {}
    for group in sorted(grouped):
        values = grouped[group]
        groups[group] = {
            "n": len(values),
            "mean": rounded(statistics.mean(values)),
            "median": rounded(statistics.median(values)),
            "min": rounded(min(values)),
            "max": rounded(max(values)),
        }
    result = {
        "synthetic": True,
        "method": "descriptive_only_no_hypothesis_test",
        "source_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "overall": {
            "n": len(all_values),
            "mean": rounded(statistics.mean(all_values)),
            "median": rounded(statistics.median(all_values)),
        },
        "groups": groups,
        "uncertainty": ["合成数据只用于控制器测试，不代表科研结论。"],
    }
    atomic_json(Path(args.output), result)
    print(json.dumps({"synthetic": True, "stage": "analyze", "n": len(rows)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
