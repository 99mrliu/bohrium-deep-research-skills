#!/usr/bin/env python3
"""Compare all text artifacts from two complete R2 regression runs byte for byte."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    records = []
    errors = []
    first_root = args.first / "outputs"
    second_root = args.second / "outputs"
    first_files = sorted(path for path in first_root.rglob("*") if path.is_file())
    second_files = sorted(path.relative_to(second_root) for path in second_root.rglob("*") if path.is_file())
    first_relative = sorted(path.relative_to(first_root) for path in first_files)
    if first_relative != second_files:
        errors.append("output file sets differ")
    for path in first_files:
        relative = path.relative_to(first_root)
        other = second_root / relative
        if not other.is_file():
            continue
        same = path.read_bytes() == other.read_bytes()
        records.append({"path": str(relative), "byte_identical": same,
                        "first_sha256": digest(path), "second_sha256": digest(other)})
        if not same:
            errors.append(f"mismatch: {relative}")
    report = {"status": "passed" if not errors else "failed", "compared_files": len(records),
              "byte_identical": sum(item["byte_identical"] for item in records), "errors": errors, "records": records}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "records"}, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
