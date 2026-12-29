#!/usr/bin/env python3
"""Platform entrypoint: python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cellcount_core import run


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate technical repeats to independent samples and plot.")
    parser.add_argument("raw_csv", type=Path)
    parser.add_argument("design_json", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        analysis = run(args.raw_csv, args.design_json, args.output_dir)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    sizes = ", ".join(f"{group.name} n={group.n}" for group in analysis.groups)
    print(f"Wrote figure.svg, figure.png (600 dpi), caption.txt, result.json; {sizes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
