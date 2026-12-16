#!/usr/bin/env python3
"""Meaningful SYNTHETIC failure test: deliberate text overflow must return nonzero."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

BUNDLE = Path(__file__).resolve().parents[1]


def call(command: list[str]) -> int:
    print("+", " ".join(command), flush=True)
    return subprocess.run(command, check=False).returncode


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Caller-owned failure-test artifact directory")
    args = parser.parse_args()
    output = args.output.resolve()
    if output == BUNDLE or BUNDLE in output.parents:
        raise SystemExit("Refusing to write into the reusable Skill bundle")
    runtime, work = output / "synthetic-runtime", output / "work"
    output.mkdir(parents=True, exist_ok=True)
    if call([sys.executable, str(Path(__file__).with_name("generate_synthetic.py")), "--root", str(runtime)]) != 0:
        raise SystemExit(1)
    if call([sys.executable, str(BUNDLE / "scripts" / "prepare.py"), "--input", str(runtime / "input"), "--work", str(work), "--output", str(output)]) != 0:
        raise SystemExit(1)
    spec = json.loads((runtime / "synthetic_deck_spec.json").read_text(encoding="utf-8"))
    # Deliberately impossible in the inherited content placeholder, even at 12 pt.
    spec["slides"][0]["body"] = "\n".join(["DELIBERATE SYNTHETIC OVERFLOW — this sentence must not be hidden by shrinking."] * 48)
    spec["slides"][0]["bullets"] = None
    spec["slides"][0]["body_style"] = {"font_size_pt": 18, "font_floor_pt": 12, "autofit": True}
    (work / "deck_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    returncode = call([sys.executable, str(BUNDLE / "scripts" / "finish.py"), "--input", str(runtime / "input"), "--work", str(work), "--output", str(output), "--dpi", "96"])
    report = json.loads((output / "layout_report.json").read_text(encoding="utf-8"))
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    detected = any(element.get("measurement", {}).get("overflow") for slide in report.get("slides", []) for element in slide.get("elements", []))
    passed = returncode != 0 and detected and result.get("status") in {"partial", "failed"}
    print(json.dumps({"failure_test_passed": passed, "finish_returncode": returncode, "overflow_detected": detected, "result_status": result.get("status"), "synthetic": True}, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
