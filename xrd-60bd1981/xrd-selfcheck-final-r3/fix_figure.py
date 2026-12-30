#!/usr/bin/env python3
"""Entrypoint required by xrd-60bd1981: python fix_figure.py CASE OUTPUT.

Deterministic, data-locked repair for the declared two-panel SVG template.
Only demonstrable defects are changed; ambiguous evidence is left untouched.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from xrd_core import repair_package, validate_result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    case, output = args.case.resolve(), args.output.resolve()
    if case == output:
        parser.error("output directory must differ from input directory")
    try:
        report = repair_package(case, output)
        validate_result(case, output, report)
    except Exception as exc:
        print(f"fix_figure: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "ok", "issues": len(report),
                      "outputs": ["figure.svg", "figure.png", "issues.json"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
