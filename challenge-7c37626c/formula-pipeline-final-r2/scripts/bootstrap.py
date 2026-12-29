#!/usr/bin/env python3
"""Create honest early output before inspecting potentially malformed materials."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict

from forensics_common import (
    choose_status,
    declared_artifacts,
    read_json,
    required_fields,
    placeholder_for,
    sha256_file,
    source_records,
    status_enum,
    write_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()
    input_dir = args.input_dir.resolve()
    work_dir = args.work_dir.resolve()
    output_dir = args.output_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "result.json"
    manifest_path = work_dir / "bootstrap_manifest.json"

    try:
        case = read_json(input_dir / "case.json")
        if not isinstance(case, dict):
            raise ValueError("case.json must contain a JSON object")
    except Exception as exc:
        emergency = {
            "case_id": "unavailable",
            "status": "failed",
            "answer": "case.json could not be read; no scientific claims were made.",
            "sources": [],
            "uncertainties": [str(exc)],
            "change_records": [{"stage": "bootstrap", "change": "failed_to_read_case"}],
        }
        write_json(result_path, emergency)
        print(str(exc), file=sys.stderr)
        return 2

    case_id = str(case.get("case_id", case.get("id", "unavailable")))
    required, properties = required_fields(case)
    allowed = status_enum(case, properties)
    early_status = choose_status("partial", allowed)
    result: Dict[str, Any] = {}
    for field in required:
        result[field] = placeholder_for(field, properties.get(field, {}))
    result["case_id"] = case_id
    result["status"] = early_status
    if "run_status" in result:
        result["run_status"] = early_status
    result["sources"] = []
    result["uncertainties"] = ["Bootstrap has not yet inspected or interpreted the declared artifacts."]
    result["change_records"] = [{
        "stage": "bootstrap",
        "change": "created_early_partial_result",
        "detail": "All contract-required fields were initialized before artifact parsing.",
    }]
    # This write deliberately precedes XML inspection, so later failures retain a valid partial result.
    write_json(result_path, result)

    task_path = input_dir / "task.md"
    task = {
        "actual_path": str(task_path.resolve()) if task_path.is_file() else None,
        "sha256": sha256_file(task_path) if task_path.is_file() else None,
    }
    artifacts = declared_artifacts(case, input_dir)
    formula_files = [x for x in artifacts if x.get("xml", {}).get("math_count", 0) > 0]
    parse_errors = [x for x in artifacts if x.get("xml", {}).get("parse_error")]
    if not formula_files and not parse_errors:
        requested = "insufficient_evidence"
        uncertainty = "No MathML formula representation exists in the resolvable declared artifacts. No formula, numeric value, derivation, or zero-fill was invented."
    elif not formula_files and parse_errors:
        requested = "partial"
        uncertainty = "Declared XML could not be parsed; formula availability remains unresolved."
    else:
        requested = "partial"
        uncertainty = "Artifact inspection is complete; extraction and evidence-grounded interpretation remain pending."
    selected = choose_status(requested, allowed)
    result["status"] = selected
    if "run_status" in result:
        result["run_status"] = selected
    result["uncertainties"] = [uncertainty]
    result["change_records"].append({
        "stage": "bootstrap",
        "change": "resolved_declared_artifacts",
        "artifact_count": len(artifacts),
        "formula_file_count": len(formula_files),
        "parse_error_count": len(parse_errors),
        "status": selected,
    })
    result["sources"] = source_records({"artifacts": artifacts, "task": task})
    write_json(result_path, result)

    manifest = {
        "case_id": case_id,
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "result_path": str(result_path),
        "task": task,
        "artifacts": artifacts,
        "required_fields": required,
        "contract_properties": properties,
        "status_enum": allowed,
        "early_status": selected,
        "synthetic": bool(case.get("synthetic", False)),
    }
    write_json(manifest_path, manifest)
    print("bootstrap_manifest=" + str(manifest_path))
    print("early_result=" + str(result_path))
    print("status=" + selected)
    print("declared_artifacts=" + str(len(artifacts)))
    print("formula_files=" + str(len(formula_files)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
