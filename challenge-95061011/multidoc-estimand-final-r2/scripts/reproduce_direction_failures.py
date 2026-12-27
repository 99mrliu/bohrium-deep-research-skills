#!/usr/bin/env python3
"""Reproduce baseline overclaims before the conservative-direction correction."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-p", "test_direction_conservatism.py", "-v"],
        cwd=root, check=False,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
