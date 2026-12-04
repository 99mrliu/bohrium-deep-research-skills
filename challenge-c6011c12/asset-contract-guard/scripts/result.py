#!/usr/bin/env python3
"""Create and update result.json without dropping dynamic output_contract fields."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

from skill_lib import ContractError, extract_output_contract, load_json, require_case_id, write_json


def template(case: dict) -> dict:
    result = {"case_id": copy.deepcopy(require_case_id(case))}
    for descriptor in extract_output_contract(case):
        if descriptor["name"] != "case_id":
            result[descriptor["name"]] = None
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("template")
    make.add_argument("--case", type=Path, required=True)
    make.add_argument("--output", type=Path, required=True)
    update = sub.add_parser("set")
    update.add_argument("--case", type=Path, required=True)
    update.add_argument("--result", type=Path, required=True)
    update.add_argument("--field", required=True)
    values = update.add_mutually_exclusive_group(required=True)
    values.add_argument("--value-json", help="JSON-encoded value, including quoted strings")
    values.add_argument("--value", help="Literal string value")
    args = parser.parse_args()
    try:
        case = load_json(args.case)
        if args.command == "template":
            value = template(case)
            write_json(args.output, value)
        else:
            result = load_json(args.result)
            if not isinstance(result, dict):
                raise ContractError("result.json must be an object")
            allowed = {"case_id"} | {item["name"] for item in extract_output_contract(case)}
            if args.field not in allowed:
                raise ContractError(f"Field {args.field!r} is not case_id or declared output_contract field")
            if args.field == "case_id":
                raise ContractError("case_id is copied verbatim by template and cannot be edited")
            value = json.loads(args.value_json) if args.value_json is not None else args.value
            result[args.field] = value
            result["case_id"] = copy.deepcopy(require_case_id(case))
            write_json(args.result, result)
    except (ContractError, OSError, json.JSONDecodeError) as exc:
        print(f"RESULT UPDATE FAILED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
