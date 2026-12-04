#!/usr/bin/env python3
"""Finalize result.json from a runtime case's dynamic output_contract.

Every discovered contract field is emitted. Missing required values and missing
artifacts yield status=partial and normally a nonzero exit; --allow-missing makes
that honest partial result usable by a best-effort runtime without hiding errors.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


class ContractError(Exception):
    pass


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def descriptor(name: str, raw: Any = None, required: bool = True) -> tuple[str, dict[str, Any]]:
    if isinstance(raw, str):
        # A list such as [{"figures": "array"}] is accepted too.
        raw = {"type": raw}
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ContractError(f"contract field {name!r} must be a string or object")
    value = dict(raw)
    value.setdefault("type", "any")
    value.setdefault("required", required)
    return name, value


def extract_fields(contract: Any) -> dict[str, dict[str, Any]]:
    """Accept JSON-Schema-like dicts, field maps/lists, and required/optional lists."""
    fields: dict[str, dict[str, Any]] = {}
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                name, desc = descriptor(item)
            elif isinstance(item, dict) and ("name" in item or "key" in item or "id" in item):
                raw = dict(item)
                name = raw.pop("name", None)
                if name is None:
                    name = raw.pop("key", None)
                if name is None:
                    name = raw.pop("id", None)
                if not isinstance(name, str) or not name:
                    raise ContractError("contract field name/key/id must be a nonempty string")
                name, desc = descriptor(name, raw)
            elif isinstance(item, dict) and len(item) == 1:
                name, raw = next(iter(item.items()))
                name, desc = descriptor(name, raw)
            else:
                raise ContractError("list output_contract entries need a name/key/id")
            fields[name] = desc
        return fields
    if not isinstance(contract, dict):
        raise ContractError("output_contract must be a dict or list")
    if "fields" in contract:
        return extract_fields(contract["fields"])
    if "properties" in contract:
        required = set(contract.get("required", []))
        for name, raw in contract["properties"].items():
            key, desc = descriptor(name, raw, name in required)
            fields[key] = desc
        return fields
    if "required" in contract and isinstance(contract["required"], list) and (
        not contract["required"] or all(isinstance(v, str) for v in contract["required"])
    ):
        for name in contract["required"]:
            fields[name] = descriptor(name)[1]
        for name in contract.get("optional", []):
            fields[name] = descriptor(name, required=False)[1]
        return fields
    reserved = {"$schema", "description", "title", "type", "additionalProperties"}
    for name, raw in contract.items():
        if name in reserved:
            continue
        key, desc = descriptor(name, raw)
        fields[key] = desc
    return fields


def type_matches(value: Any, expected: str) -> bool:
    expected = {"list": "array", "dict": "object", "str": "string", "bool": "boolean"}.get(expected, expected)
    checks = {
        "any": lambda v: True,
        "array": lambda v: isinstance(v, list),
        "object": lambda v: isinstance(v, dict),
        "string": lambda v: isinstance(v, str),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "null": lambda v: v is None,
    }
    if expected not in checks:
        raise ContractError(f"unsupported output_contract type {expected!r}")
    return checks[expected](value)


def artifact_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        result = []
        for item in value:
            result.extend(artifact_values(item))
        return result
    if isinstance(value, dict):
        result = []
        for item in value.values():
            result.extend(artifact_values(item))
        return result
    return []


def validate_artifacts(name: str, value: Any, output_root: Path) -> list[str]:
    errors = []
    for raw in artifact_values(value):
        candidate = Path(raw)
        resolved = (output_root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
        try:
            resolved.relative_to(output_root)
        except ValueError:
            errors.append(f"{name}: artifact escapes output directory: {raw}")
            continue
        if not resolved.is_file():
            errors.append(f"{name}: declared artifact is not a file: {raw}")
        elif resolved.stat().st_size == 0:
            errors.append(f"{name}: declared artifact is empty: {raw}")
    return errors


def finalize(case: dict[str, Any], values: dict[str, Any], output_root: Path) -> dict[str, Any]:
    if not isinstance(case, dict):
        raise ContractError("case input must be a JSON object")
    if "case_id" not in case:
        raise ContractError("case input has no case_id")
    if "output_contract" not in case:
        raise ContractError("case input has no output_contract")
    fields = extract_fields(case["output_contract"])
    if not fields:
        raise ContractError("output_contract contains no discoverable fields")
    result: dict[str, Any] = {"case_id": case["case_id"]}
    errors, warnings = [], []
    for name, desc in fields.items():
        if name not in values:
            result[name] = None
            message = f"missing dynamic output_contract field: {name}"
            if desc.get("required", True):
                errors.append(message)
            else:
                warnings.append(message)
            continue
        value = values[name]
        result[name] = value
        expected = str(desc.get("type", "any"))
        if not type_matches(value, expected):
            errors.append(f"{name}: expected {expected}, got {type(value).__name__}")
            continue
        required = desc.get("required", True)
        if required and value in (None, "") and not desc.get("allow_empty", False):
            errors.append(f"{name}: required value is empty")
        if required and isinstance(value, (list, dict)) and not value and not desc.get("allow_empty", False):
            errors.append(f"{name}: required collection is empty")
        if desc.get("artifacts") or desc.get("format") in {"path", "filepath", "file"}:
            errors.extend(validate_artifacts(name, value, output_root))
    result["status"] = "partial" if errors else "complete"
    result["errors"] = errors
    result["warnings"] = warnings
    return result


def parse_value(raw: str) -> tuple[str, Any]:
    if "=" not in raw:
        raise ContractError("--value must be NAME=JSON (a plain string is accepted)")
    name, encoded = raw.split("=", 1)
    if not name:
        raise ContractError("--value has an empty field name")
    try:
        return name, json.loads(encoded)
    except json.JSONDecodeError:
        return name, encoded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="runtime case.json")
    parser.add_argument("--values", help="JSON object keyed by dynamic contract field")
    parser.add_argument("--value", action="append", default=[], help="override/add NAME=JSON; repeatable")
    parser.add_argument("--output", required=True, help="usually /app/output/result.json")
    parser.add_argument("--output-root", help="artifact sandbox; defaults to --output parent")
    parser.add_argument("--allow-missing", action="store_true", help="return zero after writing an honest partial result")
    args = parser.parse_args(argv)
    output = Path(args.output).resolve()
    output_root = Path(args.output_root).resolve() if args.output_root else output.parent
    try:
        case = load_json(Path(args.case).resolve())
        values = load_json(Path(args.values).resolve()) if args.values else {}
        if not isinstance(values, dict):
            raise ContractError("--values must contain a JSON object")
        for raw in args.value:
            name, value = parse_value(raw)
            values[name] = value
        result = finalize(case, values, output_root)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "output": str(output),
                          "fields": len(result) - 4, "errors": result["errors"]}, ensure_ascii=False))
        if result["status"] != "complete" and not args.allow_missing:
            return 2
        return 0
    except (ContractError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
