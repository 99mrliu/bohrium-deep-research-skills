#!/usr/bin/env python3
"""Write result.json from the raw case contract and real Agent-supplied field values."""
from __future__ import annotations

import argparse
from pathlib import Path

from digitize import default_result, dump_json, load_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--fields", type=Path)
    parser.add_argument("--status", choices=("complete", "partial", "failed"), default="complete")
    parser.add_argument("--limitation")
    args = parser.parse_args()
    case = load_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be an object")
    supplied = load_json(args.fields) if args.fields else None
    if supplied is not None and not isinstance(supplied, dict):
        raise ValueError("--fields must contain a JSON object")
    result = default_result(case, args.status, supplied=supplied, error=args.limitation)
    dump_json(args.output_dir / "result.json", result)
    return 0 if result.get("status") == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
