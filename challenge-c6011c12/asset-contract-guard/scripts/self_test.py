#!/usr/bin/env python3
"""Pure-stdlib regression checks for dynamic output-contract parsing and case identity."""
from __future__ import annotations

from skill_lib import parse_output_contract
from result import template


def names(fields):
    return [item["name"] for item in fields]


def main() -> int:
    assert names(parse_output_contract({"figures": {"type": "array"}, "status": "string"})) == ["figures", "status"]
    assert names(parse_output_contract(["figures", "previews"])) == ["figures", "previews"]
    descriptors = parse_output_contract([
        {"field": "figures", "type": "array"},
        {"name": "style", "type": "path"},
        {"key": "ledger", "required": False},
    ])
    assert names(descriptors) == ["figures", "style", "ledger"]
    assert descriptors[2]["required"] is False
    nested = {"output_contract": {"outputs": [{"field": "figures"}, {"key": "result_paths", "type": "object"}]}}
    assert names(parse_output_contract(nested)) == ["figures", "result_paths"]
    schema = {"properties": {"figures": {"type": "array"}, "note": {"type": "string"}}, "required": ["figures"]}
    parsed = parse_output_contract(schema)
    assert names(parsed) == ["figures", "note"]
    assert parsed[0]["required"] is True and parsed[1]["required"] is False
    case = {"case_id": "verbatim-01", "output_contract": {"fields": ["case_id", {"field": "figures"}]}}
    assert template(case) == {"case_id": "verbatim-01", "figures": None}
    print("Output-contract parser regression checks: PASS (6 forms; case_id remains verbatim)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
