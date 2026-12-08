#!/usr/bin/env python3
"""Create and finalize result.json without dropping dynamic output_contract fields."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc


def fields(case: dict[str, Any]) -> list[tuple[str, Any]]:
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append((item, {}))
            elif isinstance(item, dict) and (item.get("name") or item.get("key") or item.get("field")):
                result.append((str(item.get("name") or item.get("key") or item.get("field")), item))
        return result
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"].items())
    if isinstance(contract.get("fields"), dict):
        return list(contract["fields"].items())
    if isinstance(contract.get("fields"), list):
        return fields({"output_contract": contract["fields"]})
    return [(key, value) for key, value in contract.items() if key != "$schema"]


def blank(spec: Any) -> Any:
    kind = spec.get("type") if isinstance(spec, dict) else None
    if isinstance(spec, dict) and "default" in spec:
        return spec["default"]
    return {"array": [], "object": {}, "string": "", "boolean": False}.get(kind)


def save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def file_records(root: Path) -> list[dict[str, Any]]:
    records = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "result.json":
            records.append({"path": str(path.relative_to(root)), "bytes": path.stat().st_size,
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--values", type=Path, help="actual output_contract values as a JSON object")
    parser.add_argument("--verification", type=Path, action="append", default=[],
                        help="verification report; repeat for style and PNG export gates")
    parser.add_argument("--status", choices=("partial", "complete", "failed"), default="partial")
    parser.add_argument("--note", action="append", default=[])
    args = parser.parse_args()
    case = load(args.case)
    if not isinstance(case, dict) or not case.get("case_id"):
        raise ValueError("case must contain case_id")
    path = args.output_dir / "result.json"
    result = load(path) if path.exists() else {}
    result["case_id"] = case["case_id"]
    for name, spec in fields(case):
        result.setdefault(name, blank(spec))
    if args.values:
        values = load(args.values)
        if not isinstance(values, dict):
            raise ValueError("--values must be a JSON object")
        result.update(values)
        result["case_id"] = case["case_id"]
    verification_status = None
    if args.verification:
        reports = [load(path) for path in args.verification]
        verification_status = "pass" if all(report.get("status") == "pass" for report in reports) else "fail"
    missing = [name for name, _ in fields(case) if name not in result]
    empty = [name for name, _ in fields(case) if result.get(name) in (None, "", [], {})]
    blockers = []
    if missing:
        blockers.append(f"missing output_contract fields: {missing}")
    if args.status == "complete" and empty:
        blockers.append(f"empty output_contract fields: {empty}")
    if args.status == "complete" and verification_status != "pass":
        blockers.append("complete requires --verification with status=pass")
    status = "partial" if blockers and args.status == "complete" else args.status
    result["status"] = status
    result["notes"] = args.note
    result["limitations"] = blockers
    result["artifacts"] = file_records(args.output_dir)
    save(path, result)
    print(json.dumps({"status": status, "contract_fields": [name for name, _ in fields(case)],
                      "empty_fields": empty, "artifacts": len(result["artifacts"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
