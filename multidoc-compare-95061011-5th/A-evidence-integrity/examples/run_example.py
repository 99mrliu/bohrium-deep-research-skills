#!/usr/bin/env python3
"""Run the SYNTHETIC example from source preparation through evidence audit."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True


def main() -> int:
    example_dir = Path(__file__).resolve().parent
    skill_dir = example_dir.parent
    input_dir = example_dir / "input"
    work_dir = example_dir / "generated" / "work"
    output_dir = example_dir / "generated" / "output"
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    prepare_command = [
        sys.executable,
        str(skill_dir / "scripts" / "prepare_sources.py"),
        "--input-dir",
        str(input_dir),
        "--work-dir",
        str(work_dir),
    ]
    print("SYNTHETIC / 合成示例；不是正式案例结果。")
    print("PREPARE:", " ".join(prepare_command))
    subprocess.run(prepare_command, check=True, env=environment)

    # This copy models the write boundary of the official DeepSeek Harness Agent.
    # prepare_sources.py never creates or edits this semantic file.
    semantic_path = work_dir / "agent-semantic-ledger.json"
    shutil.copyfile(example_dir / "agent-semantic-ledger.json", semantic_path)
    audit_command = [
        sys.executable,
        str(skill_dir / "scripts" / "audit_evidence.py"),
        "--case",
        str(input_dir / "case.json"),
        "--workorder",
        str(input_dir / "comparison-workorder.json"),
        "--corpus",
        str(work_dir / "prepared-sources.json"),
        "--ledger",
        str(semantic_path),
        "--output-dir",
        str(output_dir),
    ]
    print("AUDIT:", " ".join(audit_command))
    completed = subprocess.run(audit_command, check=False, env=environment)
    if completed.returncode != 0:
        return completed.returncode
    expected = {
        "comparison-matrix.md",
        "source-audit.md",
        "evidence-ledger.json",
        "result.json",
    }
    actual = {path.name for path in output_dir.iterdir() if path.is_file()}
    missing = expected - actual
    if missing:
        print(f"Missing outputs: {sorted(missing)}", file=sys.stderr)
        return 2
    print(f"SYNTHETIC example passed; outputs: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
