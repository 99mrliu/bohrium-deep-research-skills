#!/usr/bin/env python3
"""Create work/output directories and an honest early result.json.

Input: a formal case.json and task.md.  Output: WORK/bootstrap.json and
OUTPUT/result.json.  No derivation or scientific answer is invented here.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

MATHML_RE = re.compile(r"<(?:[A-Za-z_][\w.-]*:)?math(?:\s|>|/)", re.IGNORECASE)
PATH_KEYS = ("path", "file", "file_path", "uri")


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(str(temporary), str(path))


def recursive_key(value: Any, key: str) -> Optional[Any]:
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for child in value.values():
            found = recursive_key(child, key)
            if found is not None:
                return found
    return None


def required_field_specs(contract: Any) -> List[Tuple[str, Dict[str, Any]]]:
    raw = recursive_key(contract, "required_fields")
    fields: List[Tuple[str, Dict[str, Any]]] = []
    if isinstance(raw, dict):
        for name, spec in raw.items():
            fields.append((str(name), dict(spec) if isinstance(spec, dict) else {}))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                fields.append((item, {}))
            elif isinstance(item, dict):
                name = item.get("name", item.get("field"))
                if isinstance(name, str):
                    fields.append((name, dict(item)))
    if "case_id" not in {name for name, _ in fields}:
        fields.insert(0, ("case_id", {"type": "string"}))
    return fields


def status_enum(contract: Any) -> List[str]:
    raw = recursive_key(contract, "status_enum")
    if isinstance(raw, list):
        return [str(item) for item in raw]
    # Also accept a JSON-schema-style status enum.
    fields = dict(required_field_specs(contract))
    spec = fields.get("status", {})
    raw = spec.get("enum")
    return [str(item) for item in raw] if isinstance(raw, list) else []


def choose_status(contract: Any, preferred: Sequence[str]) -> str:
    allowed = status_enum(contract)
    if not allowed:
        return preferred[0]
    lowered = {item.lower(): item for item in allowed}
    for candidate in preferred:
        if candidate.lower() in lowered:
            return lowered[candidate.lower()]
    return allowed[0]


def default_for_spec(name: str, spec: Mapping[str, Any], case_id: str) -> Any:
    if name == "case_id":
        return case_id
    if "default" in spec:
        return copy.deepcopy(spec["default"])
    declared = spec.get("type")
    if isinstance(declared, list):
        if "null" in declared:
            return None
        declared = declared[0] if declared else None
    if declared == "array":
        return []
    if declared == "object":
        return {}
    if declared == "string":
        return ""
    if declared == "boolean":
        return False
    if declared in ("number", "integer"):
        # Unknown numeric science is null, never a fabricated zero.
        return None
    if declared == "null":
        return None
    plural_or_record = (
        "sources",
        "uncertainties",
        "uncertainty",
        "change_records",
        "changes",
        "warnings",
        "errors",
        "artifacts",
        "steps",
    )
    if name in plural_or_record or name.endswith("_records"):
        return []
    if name in {"outputs", "output_files"}:
        return {}
    if name in {"summary", "message", "status", "result"}:
        return ""
    return None


def artifact_paths(artifacts: Any) -> Iterable[str]:
    if isinstance(artifacts, str):
        yield artifacts
    elif isinstance(artifacts, list):
        for item in artifacts:
            yield from artifact_paths(item)
    elif isinstance(artifacts, dict):
        for key in PATH_KEYS:
            value = artifacts.get(key)
            if isinstance(value, str):
                yield value
        # Some manifests group artifact descriptors under named keys.
        for key, value in artifacts.items():
            if key not in PATH_KEYS and isinstance(value, (dict, list)):
                yield from artifact_paths(value)


def inventory_sources(case_path: Path, case: Mapping[str, Any]) -> List[Dict[str, Any]]:
    inventory: List[Dict[str, Any]] = []
    seen = set()
    for raw_path in artifact_paths(case.get("artifacts", [])):
        if raw_path in seen:
            continue
        seen.add(raw_path)
        record: Dict[str, Any] = {
            "path": raw_path,
            "exists": None,
            "mathml_detected": False,
        }
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", raw_path):
            record["note"] = "remote URI not fetched by bootstrap"
            inventory.append(record)
            continue
        resolved = Path(raw_path)
        if not resolved.is_absolute():
            resolved = case_path.parent / resolved
        resolved = resolved.resolve()
        record["resolved_path"] = str(resolved)
        record["exists"] = resolved.is_file()
        if resolved.is_file():
            try:
                text = resolved.read_text(encoding="utf-8", errors="replace")
                record["mathml_detected"] = bool(MATHML_RE.search(text))
                if not record["mathml_detected"]:
                    record["note"] = "file exists but no MathML math element was detected"
            except OSError as exc:
                record["note"] = "read failed: %s" % exc
        else:
            record["note"] = "artifact is missing"
        inventory.append(record)
    return inventory


def base_result(case_path: Path, case: Mapping[str, Any]) -> Dict[str, Any]:
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        raise ValueError("case.json requires a non-empty string case_id")
    contract = case.get("output_contract", {})
    result: Dict[str, Any] = {"case_id": case_id, "output_contract": copy.deepcopy(contract)}
    for name, spec in required_field_specs(contract):
        if name not in result:
            result[name] = default_for_spec(name, spec, case_id)
    result["case_id"] = case_id
    result["status"] = choose_status(contract, ("partial", "incomplete", "failed"))
    result["sources"] = []
    result["uncertainty"] = [
        "Bootstrap has not checked any derivation; scientific fields remain unknown."
    ]
    result["change_records"] = [
        {"sequence": 0, "stage": "bootstrap_started", "change": "created early result.json"}
    ]
    if isinstance(result.get("uncertainties"), list):
        result["uncertainties"] = list(result["uncertainty"])
    if isinstance(result.get("changes"), list):
        result["changes"] = list(result["change_records"])
    return result


def bootstrap(case_path: Path, task_path: Path, work: Path, output: Path) -> Dict[str, Any]:
    if not case_path.is_file():
        raise ValueError("case file does not exist: %s" % case_path)
    if not task_path.is_file():
        raise ValueError("task file does not exist: %s" % task_path)
    case = load_json(case_path)
    if not isinstance(case, dict):
        raise ValueError("case.json top level must be an object")
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    # Write before artifact inspection so failures still leave a contract-shaped
    # early record with the case id and every required field.
    result = base_result(case_path, case)
    result_path = output / "result.json"
    write_json(result_path, result)

    inventory = inventory_sources(case_path, case)
    result["sources"] = inventory
    formula_found = any(item.get("mathml_detected") for item in inventory)
    if not formula_found:
        result["status"] = choose_status(
            case.get("output_contract", {}),
            ("insufficient_evidence", "partial", "incomplete", "failed"),
        )
        result["uncertainty"] = [
            "No readable MathML formula artifact was detected; no formula or numeric result can be supplied.",
            "Missing formulas and missing numeric data are never zero and are not reconstructed from a target answer.",
        ]
    result["change_records"].append(
        {
            "sequence": 1,
            "stage": "source_inventory",
            "change": "recorded artifact existence and MathML detection only",
            "formula_artifact_count": sum(
                bool(item.get("mathml_detected")) for item in inventory
            ),
        }
    )
    if isinstance(result.get("uncertainties"), list):
        result["uncertainties"] = list(result["uncertainty"])
    if isinstance(result.get("changes"), list):
        result["changes"] = list(result["change_records"])
    write_json(result_path, result)
    write_json(
        work / "bootstrap.json",
        {
            "case_id": case["case_id"],
            "case_path": str(case_path.resolve()),
            "task_path": str(task_path.resolve()),
            "result_path": str(result_path.resolve()),
            "formula_material_detected": formula_found,
            "sources": inventory,
        },
    )
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path, help="input case.json")
    parser.add_argument("--task", required=True, type=Path, help="input task.md")
    parser.add_argument("--work", type=Path, default=Path("/app/work"), help="work directory")
    parser.add_argument("--output", type=Path, default=Path("/app/output"), help="final output directory")
    args = parser.parse_args(argv)
    try:
        result = bootstrap(args.case, args.task, args.work, args.output)
    except Exception as exc:
        print("BOOTSTRAP_FAILED: %s" % exc, file=sys.stderr)
        return 2
    print(
        "bootstrap: case_id=%s status=%s result=%s"
        % (result["case_id"], result["status"], args.output / "result.json")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
