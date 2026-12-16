#!/usr/bin/env python3
"""Run the complete SYNTHETIC example entirely under a caller-specified output."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

BUNDLE = Path(__file__).resolve().parents[1]


def run(command: list[str]) -> None:
    print("+", " ".join(command), flush=True)
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Caller-owned final artifact directory")
    parser.add_argument("--dpi", type=int, default=120)
    args = parser.parse_args()
    output = args.output.resolve()
    if output == BUNDLE or BUNDLE in output.parents:
        raise SystemExit("Refusing to write into the reusable Skill bundle; choose an external output directory")
    runtime = output / "synthetic-runtime"
    work = output / "work"
    output.mkdir(parents=True, exist_ok=True)
    run([sys.executable, str(Path(__file__).with_name("generate_synthetic.py")), "--root", str(runtime)])
    run([sys.executable, str(BUNDLE / "scripts" / "prepare.py"), "--input", str(runtime / "input"), "--work", str(work), "--output", str(output)])
    # This copy represents the Agent's required content/layout authoring after prepare.
    shutil.copyfile(runtime / "synthetic_deck_spec.json", work / "deck_spec.json")
    run([sys.executable, str(BUNDLE / "scripts" / "finish.py"), "--input", str(runtime / "input"), "--work", str(work), "--output", str(output), "--dpi", str(args.dpi)])
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    if result.get("status") != "success":
        raise SystemExit("SYNTHETIC example did not reach success; inspect result.json and audits")
    print(f"SYNTHETIC example success: {output / 'result.json'}")


if __name__ == "__main__":
    main()
