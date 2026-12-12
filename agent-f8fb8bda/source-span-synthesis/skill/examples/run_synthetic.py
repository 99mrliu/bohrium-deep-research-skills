#!/usr/bin/env python3
"""Run the fully synthetic example through the real bootstrap and audit scripts."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(command, text=True, capture_output=True, env=environment, check=False)
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    return completed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path, help="最终合成示例输出目录")
    args = parser.parse_args()
    example_dir = Path(__file__).resolve().parent
    scripts_dir = example_dir.parent / "scripts"
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="source-span-synthetic-") as temporary:
        run_root = Path(temporary)
        input_dir = run_root / "input"
        work_dir = run_root / "work"
        shutil.copytree(example_dir / "input", input_dir)
        bootstrap = run([
            sys.executable, str(scripts_dir / "bootstrap.py"),
            "--input-dir", str(input_dir), "--case", str(input_dir / "case.json"),
            "--task", str(input_dir / "task.md"), "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ])
        if bootstrap.returncode != 0:
            return bootstrap.returncode
        for source in sorted((example_dir / "prefilled").glob("*.json")):
            shutil.copy2(source, work_dir / source.name)
        audit = run([
            sys.executable, str(scripts_dir / "audit.py"),
            "--case", str(input_dir / "case.json"), "--task", str(input_dir / "task.md"),
            "--work-dir", str(work_dir), "--output-dir", str(output_dir),
        ])
        if audit.returncode != 0:
            return audit.returncode

    result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    case = json.loads((example_dir / "input" / "case.json").read_text(encoding="utf-8"))
    expected_fields = set(case["output_contract"])
    checks = {
        "status_success": result.get("status") == "success",
        "case_id_preserved": result.get("case_id") == case["case_id"],
        "contract_complete": all(result.get(name) not in (None, "", [], {}) for name in expected_fields),
        "quotes_verified": result["audit"]["counts"]["quotes_failed"] == 0 and result["audit"]["counts"]["quotes_verified"] == 4,
        "conflict_audited": result["audit"]["counts"]["conflicts"] == 1,
        "gaps_audited": result["audit"]["counts"]["gaps"] == 2,
        "artifacts_present": all((output_dir / name).is_file() for name in ("synthesis.md", "evidence_matrix.csv", "audit.json")),
    }
    print(json.dumps({"synthetic_example": checks}, ensure_ascii=False, indent=2))
    return 0 if all(checks.values()) else 3


if __name__ == "__main__":
    sys.exit(main())
