#!/usr/bin/env python3
"""Initialize an evidence-calibrated discussion run using only the standard library."""

import argparse
import hashlib
import json
import sys
from pathlib import Path


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_case(input_dir):
    preferred = [input_dir / "input.json", input_dir / "case.json"]
    candidates = preferred + sorted(input_dir.rglob("*.json"))
    seen = set()
    for candidate in candidates:
        if candidate in seen or not candidate.is_file() or candidate.is_symlink():
            continue
        seen.add(candidate)
        try:
            value = json.loads(candidate.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict) and ("case_id" in value or "output_contract" in value):
            return candidate, value
    raise ValueError("No readable JSON case containing case_id or output_contract was found")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Discover a case and write an early partial result")
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    input_dir = Path(args.input).resolve()
    work_dir = Path(args.work).resolve()
    output_dir = Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        case_path, case = load_case(input_dir)
    except ValueError as error:
        atomic_json(output_dir / "result.json", {
            "case_id": None,
            "status": "failed",
            "uncertainty": [str(error)],
        })
        print(str(error), file=sys.stderr)
        return 2

    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        contract = {}
    result = {field: None for field in contract}
    result["case_id"] = case.get("case_id")
    result["status"] = "partial"
    case_reference = str(case_path.relative_to(input_dir))
    result["sources"] = [case_reference]
    result["uncertainty"] = ["Drafting and evidence-gate checks have not yet completed."]
    result["change_log"] = ["case_intake: discovered the actual case and preserved every contract field"]

    materials = []
    for path in sorted(input_dir.rglob("*")):
        if path.is_file() and not path.is_symlink():
            materials.append({
                "path": str(path.relative_to(input_dir)),
                "bytes": path.stat().st_size,
                "sha256": digest(path),
            })
    atomic_json(work_dir / "intake.json", {
        "case_path": case_reference,
        "case_id": case.get("case_id"),
        "output_contract_fields": list(contract),
        "requirements": case.get("requirements") or case.get("style_and_scope") or case.get("delivery_requirements") or {},
        "instruction_files": [item["path"] for item in materials if Path(item["path"]).suffix in {".md", ".txt"}],
        "materials": materials,
        "note": case.get("note", ""),
    })
    atomic_json(output_dir / "result.json", result)
    print(json.dumps({"status": "partial", "case_id": case.get("case_id"),
                      "contract_fields": list(contract), "materials": len(materials)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
