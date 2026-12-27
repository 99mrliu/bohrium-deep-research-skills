#!/usr/bin/env python3
"""Run the synthetic example end to end and prove that tampering is rejected."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def run(command: list[str], env: dict[str, str], expected: int) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
    print("$ " + " ".join(command))
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != expected:
        raise RuntimeError(f"Expected exit {expected}, got {completed.returncode}: {' '.join(command)}")
    return completed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sandbox", required=True, help="New or empty directory outside the Skill bundle")
    args = parser.parse_args()
    bundle = Path(__file__).resolve().parents[1]
    sandbox = Path(args.sandbox).resolve()
    if sandbox == bundle or bundle in sandbox.parents:
        raise SystemExit("Refusing to write example runtime artifacts inside the bundle")
    if sandbox.exists() and any(sandbox.iterdir()):
        raise SystemExit("--sandbox must be new or empty; choose another test directory")
    input_dir = sandbox / "input"
    work = sandbox / "work"
    output = sandbox / "output"
    input_dir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    for name in ("case.json", "task.md", "synthetic_battery.csv"):
        shutil.copyfile(bundle / "examples" / name, input_dir / name)

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["MPLCONFIGDIR"] = str(work / "matplotlib")
    script = bundle / "scripts" / "artifact_consistency.py"
    common = ["--case", str(input_dir / "case.json"), "--task", str(input_dir / "task.md"), "--output", str(output)]
    run([sys.executable, str(script), "analyze", *common, "--work", str(work)], env, 0)
    run([sys.executable, str(script), "seal", "--case", str(input_dir / "case.json"), "--output", str(output)], env, 0)
    # Repeated sealing must remain valid: seal.json can never hash itself.
    run([sys.executable, str(script), "seal", "--case", str(input_dir / "case.json"), "--output", str(output)], env, 0)
    verified = run([sys.executable, str(script), "verify", *common], env, 0)
    (work / "verify.initial.json").write_text(verified.stdout, encoding="utf-8")

    report = output / "report.md"
    original = report.read_bytes()
    report.write_bytes(original + b"\nTampered after seal: 999999\n")
    rejected = run([sys.executable, str(script), "verify", *common], env, 1)
    combined = rejected.stdout + rejected.stderr
    (work / "verify.tampered.json").write_text(combined, encoding="utf-8")
    if "Hash or byte-size mismatch: report.md" not in combined:
        raise RuntimeError("Tamper branch did not explicitly reject the changed report hash")
    report.write_bytes(original)
    restored = run([sys.executable, str(script), "verify", *common], env, 0)
    (work / "verify.restored.json").write_text(restored.stdout, encoding="utf-8")

    nested_case = json.loads((input_dir / "case.json").read_text(encoding="utf-8"))
    nested_case["case_id"] = "SYNTHETIC-NESTED-CONTRACT-001"
    nested_case["output_contract"] = {"fields": [
        {"name": "cleaned_data", "type": "file"},
        {"name": "statistics", "type": "file"},
        {"name": "figures", "type": "array"},
        {"name": "report", "type": "file"},
        {"name": "quality_evidence", "type": "array"},
        {"name": "exceptions", "type": "file"},
    ]}
    nested_case_path = input_dir / "nested_case.json"
    nested_case_path.write_text(json.dumps(nested_case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    nested_output = sandbox / "nested_output"
    nested_common = ["--case", str(nested_case_path), "--task", str(input_dir / "task.md"), "--output", str(nested_output)]
    run([sys.executable, str(script), "analyze", *nested_common, "--work", str(sandbox / "nested_work")], env, 0)
    run([sys.executable, str(script), "seal", "--case", str(nested_case_path), "--output", str(nested_output)], env, 0)
    run([sys.executable, str(script), "verify", *nested_common], env, 0)
    nested_result = json.loads((nested_output / "result.json").read_text(encoding="utf-8"))
    expected_fields = {"cleaned_data", "statistics", "figures", "report", "quality_evidence", "exceptions"}
    if not expected_fields.issubset(nested_result) or nested_result["status"] != "success":
        raise RuntimeError("Nested output_contract.fields were not populated with actual artifacts")
    if nested_result["output_contract"] != nested_case["output_contract"]:
        raise RuntimeError("Nested output_contract was not preserved verbatim")

    statistics = json.loads((output / "statistics.json").read_text(encoding="utf-8"))
    print(json.dumps({
        "self_test": "PASS",
        "synthetic": True,
        "sandbox": str(sandbox),
        "omnibus_test": statistics["omnibus"]["test"],
        "p_value": statistics["omnibus"]["p_value"],
        "tamper_rejected": True,
        "restored_verified": True,
        "nested_contract_verified": True,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
