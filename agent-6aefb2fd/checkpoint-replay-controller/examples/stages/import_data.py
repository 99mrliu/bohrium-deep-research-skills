#!/usr/bin/env python3
"""Synthetic import stage: validate a small CSV and preserve its provenance."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(path.parent), prefix=".import-", text=True)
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    case_path = Path(args.case)
    source_path = Path(args.source)
    with case_path.open("r", encoding="utf-8") as handle:
        case = json.load(handle)
    if case.get("synthetic") is not True:
        raise ValueError("此示例导入阶段只接受 synthetic=true 的案例")
    with source_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = ["sample_id", "group", "value"]
        if reader.fieldnames != required:
            raise ValueError("CSV 列必须依次为 sample_id,group,value")
        rows = list(reader)
    if not rows:
        raise ValueError("CSV 没有数据行")
    for line_number, row in enumerate(rows, start=2):
        if not row["sample_id"].strip() or not row["group"].strip():
            raise ValueError("第 %d 行 sample_id/group 为空" % line_number)
        if row["value"].strip():
            float(row["value"])
    imported_rows = [dict(row, synthetic="true") for row in rows]
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(output_path.parent), prefix=".csv-", text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=required + ["synthetic"], lineterminator="\n")
            writer.writeheader()
            writer.writerows(imported_rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, output_path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    manifest = {
        "synthetic": True,
        "case_id": case["case_id"],
        "source": str(source_path),
        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "row_count": len(rows),
        "source_columns": required,
        "output_columns": required + ["synthetic"],
        "validation": "required columns present; identifiers nonempty; nonmissing values numeric",
    }
    atomic_json(Path(args.manifest), manifest)
    print(json.dumps({"synthetic": True, "stage": "import", "rows": len(rows)}, sort_keys=True))


if __name__ == "__main__":
    main()
