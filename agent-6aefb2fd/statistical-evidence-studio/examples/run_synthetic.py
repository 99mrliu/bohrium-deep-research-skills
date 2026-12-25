#!/usr/bin/env python3
"""Run the synthetic example end to end; never writes into the skill bundle."""

import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Empty or reusable external artifact directory")
    args = parser.parse_args()
    examples = Path(__file__).resolve().parent
    skill = examples.parent
    output = Path(args.output).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    pipeline = [
        sys.executable, str(skill / "scripts" / "evidence_pipeline.py"),
        "--case", str(examples / "case.json"),
        "--data", str(examples / "synthetic_groups.csv"),
        "--mode", "grouped", "--group", "group", "--features", "response",
        "--missing", "complete", "--output", str(output),
    ]
    verifier = [
        sys.executable, str(skill / "scripts" / "verify_evidence.py"),
        "--case", str(examples / "case.json"), "--output", str(output),
    ]
    print("Running:", " ".join(pipeline), flush=True)
    subprocess.run(pipeline, check=True)
    print("Running:", " ".join(verifier), flush=True)
    subprocess.run(verifier, check=True)
    summary = output / "verification_summary.json"
    if not summary.is_file():
        raise RuntimeError("verifier did not create verification_summary.json")
    print(f"Synthetic example verified: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
