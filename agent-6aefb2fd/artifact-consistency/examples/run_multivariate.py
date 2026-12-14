#!/usr/bin/env python3
"""Execute the SYNTHETIC multi-endpoint example and require tamper rejection."""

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


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    shutil.copyfile(bundle / "examples" / "synthetic_multivariate.csv", input_dir / "synthetic_multivariate.csv")

    case = {
        "case_id": "SYNTHETIC-MATERIALS-MULTI-001",
        "synthetic": True,
        "analysis": {
            "data": "synthetic_multivariate.csv",
            "group_column": "surface_treatment",
            "value_columns": ["hardness_hv", "surface_roughness_um"],
            "design": {"structure": "between_subjects", "independence": "unverified"},
            "multiplicity_family": "endpoint_specific",
            "test": "auto",
            "alpha": 0.05,
            "group_order": ["annealed", "as_cast", "quenched"],
        },
        "figure_by_endpoint": {
            "hardness_hv": {
                "title": "Toy material hardness by surface treatment (points, mean ±1 SD)",
                "x_label": "Surface treatment (SYNTHETIC)",
                "y_label": "Hardness (HV, SYNTHETIC)",
            },
            "surface_roughness_um": {
                "title": "Toy surface roughness by treatment (points, mean ±1 SD)",
                "x_label": "Surface treatment (SYNTHETIC)",
                "y_label": "Surface roughness (µm, SYNTHETIC)",
            },
        },
        "output_contract": {
            "fields": [
                {"name": "cleaned_data", "path": "analysis_data.csv", "type": "file"},
                {"name": "statistics", "path": "statistics.json", "type": "file"},
                {"name": "figures", "type": "array"},
                {"name": "figure_manifest", "path": "figure_manifest.json", "type": "file"},
                {"name": "report", "path": "report.md", "type": "file"},
                {"name": "quality_evidence", "type": "array"},
                {"name": "exceptions", "path": "excluded_rows.csv", "type": "file"},
                {"name": "run_log", "path": "run_log.json", "type": "file"},
                {"name": "result", "path": "result.json", "type": "file"},
                {"name": "seal", "path": "seal.json", "type": "file"},
            ]
        },
    }
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    write_json(case_path, case)
    task_path.write_text(
        "# SYNTHETIC multi-endpoint task\n\n"
        "This is a toy materials example, not a real experiment or formal benchmark answer. "
        "Use the explicitly declared surface_treatment group and the two numeric endpoints hardness_hv "
        "and surface_roughness_um. Preserve endpoint-specific Holm scope; do not claim cross-endpoint correction, "
        "independent sampling, causality, imputation, or source-truth adjudication.\n",
        encoding="utf-8",
    )

    env = os.environ.copy()
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1",
        "MPLBACKEND": "Agg",
        "MPLCONFIGDIR": str(work / "matplotlib"),
    })
    workflow = bundle / "scripts" / "multivariate_workflow.py"
    primary = bundle / "scripts" / "artifact_consistency.py"
    common = [
        "--case", str(case_path), "--task", str(task_path), "--work", str(work),
        "--output", str(output), "--script", str(primary),
    ]
    run([sys.executable, str(workflow), "run", *common], env, 0)
    verified = run([sys.executable, str(workflow), "verify", *common], env, 0)
    (work / "verify.initial.json").write_text(verified.stdout, encoding="utf-8")

    statistics = json.loads((output / "statistics.json").read_text(encoding="utf-8"))
    if statistics["aggregate"] != {
        "n_endpoints": 2,
        "n_total": 54,
        "n_used": 50,
        "n_excluded": 4,
        "accounting_scope": "Endpoint-row bookkeeping sums, not counts of unique specimens and not a pooled independent sample.",
    }:
        raise RuntimeError("Unexpected aggregate endpoint-row accounting")
    if statistics["multiplicity"]["global_adjusted_p_available"] is not False:
        raise RuntimeError("The aggregator must not claim global adjusted p-values")
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    expected_fields = {
        "cleaned_data", "statistics", "figures", "figure_manifest", "report",
        "quality_evidence", "exceptions", "run_log", "result", "seal",
    }
    if result["status"] != "success" or not expected_fields.issubset(result):
        raise RuntimeError("Nested output_contract.fields were not populated")
    if result["output_contract"] != case["output_contract"] or result["unpopulated_contract_fields"]:
        raise RuntimeError("Original nested output contract was not preserved and populated")

    # Independently invoke the primary verifier on each delivered endpoint directory.
    for entry in statistics["endpoints"]:
        endpoint_dir = output / entry["output_dir"]
        independent = run([
            sys.executable, str(primary), "verify",
            "--case", str(endpoint_dir / "case.json"), "--task", str(endpoint_dir / "task.md"),
            "--output", str(endpoint_dir),
        ], env, 0)
        (work / f"primary-verify.{entry['slug']}.json").write_text(independent.stdout, encoding="utf-8")

    report = output / "report.md"
    original_report = report.read_bytes()
    report.write_bytes(original_report + b"\nTampered aggregate report: 999999\n")
    rejected = run([sys.executable, str(workflow), "verify", *common], env, 1)
    rejected_text = rejected.stdout + rejected.stderr
    (work / "verify.tampered.json").write_text(rejected_text, encoding="utf-8")
    if "Hash or byte-size mismatch: report.md" not in rejected_text:
        raise RuntimeError("Tamper branch did not explicitly reject the aggregate report hash")
    report.write_bytes(original_report)
    restored = run([sys.executable, str(workflow), "verify", *common], env, 0)
    (work / "verify.restored.json").write_text(restored.stdout, encoding="utf-8")

    # A requested global family is unsupported and must remain an honest partial.
    global_case = dict(case)
    global_case["case_id"] = "SYNTHETIC-MATERIALS-GLOBAL-UNSUPPORTED-001"
    global_case["analysis"] = dict(case["analysis"])
    global_case["analysis"]["multiplicity_family"] = "global"
    global_case_path = input_dir / "global_case.json"
    write_json(global_case_path, global_case)
    global_output = sandbox / "global_output"
    global_common = [
        "--case", str(global_case_path), "--task", str(task_path), "--work", str(sandbox / "global_work"),
        "--output", str(global_output), "--script", str(primary),
    ]
    global_run = run([sys.executable, str(workflow), "run", *global_common], env, 1)
    (sandbox / "global_work").mkdir(parents=True, exist_ok=True)
    (sandbox / "global_work" / "run.partial.json").write_text(
        global_run.stdout + global_run.stderr, encoding="utf-8",
    )
    global_result = json.loads((global_output / "result.json").read_text(encoding="utf-8"))
    if global_result["status"] != "partial" or "only 'endpoint_specific' is implemented" not in " ".join(global_result["errors"]):
        raise RuntimeError("Global multiplicity request did not produce an explicit honest partial")
    if {source["role"] for source in global_result["sources"]} != {
        "case", "task", "input_data", "workflow_script", "primary_script"
    }:
        raise RuntimeError("Global partial did not retain complete available source provenance")
    global_verify = run([sys.executable, str(workflow), "verify", *global_common], env, 1)
    (sandbox / "global_work" / "verify.partial.json").write_text(
        global_verify.stdout + global_verify.stderr, encoding="utf-8",
    )

    print(json.dumps({
        "self_test": "PASS",
        "synthetic": True,
        "sandbox": str(sandbox),
        "endpoints": [
            {
                "endpoint": entry["endpoint"],
                "test": entry["statistics"]["omnibus"]["test"],
                "p_value": entry["statistics"]["omnibus"]["p_value"],
                "n_used": entry["statistics"]["analysis"]["n_used"],
            }
            for entry in statistics["endpoints"]
        ],
        "nested_contract_verified": True,
        "primary_endpoint_verifiers_passed": True,
        "tamper_rejected": True,
        "restored_verified": True,
        "global_family_honest_partial": True,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
