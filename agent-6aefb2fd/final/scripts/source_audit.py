#!/usr/bin/env python3
"""Read-only CSV/TSV/JSON-versus-SQLite reconciliation for analysis provenance."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

import artifact_consistency as ac


def parse_table(path: Path, pd: Any, analysis: dict[str, Any]) -> Any:
    return ac.read_table(path, pd, analysis)


def canonical(value: Any) -> Any:
    if value is None or str(value) in {"<NA>", "NaT"}:
        return None
    try:
        if bool(value != value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value.strip()
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    return value


def compare(left: Any, right: Any, pd: Any, np: Any, numeric_tolerance: float, max_differences: int) -> dict[str, Any]:
    result: dict[str, Any] = {
        "same_shape": bool(left.shape == right.shape),
        "left_shape": list(left.shape), "right_shape": list(right.shape),
        "same_columns": list(left.columns) == list(right.columns),
        "left_columns": list(left.columns), "right_columns": list(right.columns),
        "value_differences": [], "value_difference_count": 0, "truncated": False,
    }
    if left.shape != right.shape or list(left.columns) != list(right.columns):
        result["status"] = "mismatch"
        return result
    differences: list[dict[str, Any]] = []
    count = 0
    for column in left.columns:
        for index in range(len(left)):
            a, b = canonical(left.iloc[index][column]), canonical(right.iloc[index][column])
            equal = a == b
            if not equal and isinstance(a, (int, float)) and isinstance(b, (int, float)):
                equal = math.isclose(float(a), float(b), rel_tol=numeric_tolerance, abs_tol=numeric_tolerance)
            if not equal:
                count += 1
                if len(differences) < max_differences:
                    differences.append({"row": index + 1, "column": str(column), "left": a, "right": b})
    result["value_difference_count"] = count
    result["value_differences"] = differences
    result["truncated"] = count > len(differences)
    result["status"] = "identical" if count == 0 else "mismatch"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left", required=True, help="CSV/TSV/JSON source")
    parser.add_argument("--right", required=True, help="SQLite source")
    parser.add_argument("--table", required=True, help="SQLite table/view")
    parser.add_argument("--output", default="/app/output/source_audit.json")
    parser.add_argument("--left-analysis", help="Optional JSON file with header/column_names/delimiter/encoding for left source")
    parser.add_argument("--numeric-tolerance", type=float, default=1e-12)
    parser.add_argument("--max-differences", type=int, default=100)
    args = parser.parse_args()
    if not 0 <= args.numeric_tolerance < 1 or args.max_differences < 1:
        parser.error("numeric tolerance must be in [0,1); max differences must be positive")
    left_path, right_path, output = Path(args.left).resolve(), Path(args.right).resolve(), Path(args.output).resolve()
    try:
        modules = ac.import_scientific_stack()
        pd, np = modules["pandas"], modules["numpy"]
        left_analysis = ac.read_json(Path(args.left_analysis).resolve()) if args.left_analysis else {}
        right_analysis = {"table": args.table}
        left = parse_table(left_path, pd, left_analysis)
        right = parse_table(right_path, pd, right_analysis)
        comparison = compare(left, right, pd, np, args.numeric_tolerance, args.max_differences)
        audit = {
            "schema_version": "source-audit/1.0", "status": comparison["status"],
            "sources": [
                {"role": "left", "path": str(left_path), "sha256": ac.sha256_file(left_path), "shape": list(left.shape), "columns": list(left.columns)},
                {"role": "right", "path": str(right_path), "sha256": ac.sha256_file(right_path), "shape": list(right.shape), "columns": list(right.columns), "table": args.table},
            ],
            "comparison": comparison,
            "numeric_tolerance": args.numeric_tolerance,
            "interpretation": "Byte hashes identify files; identical logical values do not prove external authenticity. A mismatch requires an explicit primary-source decision before analysis.",
        }
        ac.write_json(output, audit)
        print(json.dumps({"status": comparison["status"], "output": str(output), "value_difference_count": comparison["value_difference_count"]}, ensure_ascii=False))
        return 0 if comparison["status"] == "identical" else 2
    except Exception as exc:
        audit = {"schema_version": "source-audit/1.0", "status": "error", "error": f"{type(exc).__name__}: {exc}", "sources": [{"role": "left", "path": str(left_path)}, {"role": "right", "path": str(right_path), "table": args.table}]}
        try:
            ac.write_json(output, audit)
        except Exception:
            pass
        print(json.dumps(audit, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
