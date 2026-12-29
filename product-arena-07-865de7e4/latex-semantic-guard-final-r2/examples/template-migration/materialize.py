#!/usr/bin/env python3
"""Materialize runnable .cls/.bib files from text-only bundled fixtures."""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True,
                        help="New directory for runnable original/ and revised/ projects")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    work = args.work.resolve()
    if work.exists():
        raise SystemExit(f"Refusing to overwrite existing work directory: {work}")
    work.mkdir(parents=True)
    for name in ("original", "revised"):
        target = work / name
        shutil.copytree(root / "input" / name, target)
        for source in sorted(target.rglob("*.cls.txt")) + sorted(target.rglob("*.bib.txt")):
            materialized = source.with_suffix("")
            shutil.copyfile(source, materialized)
            source.unlink()
    print(work / "original")
    print(work / "revised")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
