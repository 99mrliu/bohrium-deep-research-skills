#!/usr/bin/env python3
"""Map real XRD repair artifacts to a case's dynamic output_contract.

The figure repair entrypoint remains a three-file command. This separate delivery
step writes result.json, copies only existing artifacts, and returns partial when
any required mapping or artifact is unavailable.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

ARTIFACTS = {"svg": "figure.svg", "png": "figure.png", "issues": "issues.json"}
FILE_EXTENSIONS = {".svg", ".png", ".json"}


class ContractError(ValueError):
    pass


def load_json(path: Path) -> Any:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ContractError("case JSON must contain an object")
    return value


def looks_file(value: Any) -> bool:
    return isinstance(value, str) and Path(value.strip()).suffix.lower() in FILE_EXTENSIONS


def infer_role(name: str, declared: str = "") -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    extension = Path(declared).suffix.lower()
    if key == "case_id" or "case_identifier" in key:
        return "case_id"
    if key in ("complete", "success") or key.endswith("_complete"):
        return "complete"
    if key in ("status", "state", "run_status") or key.endswith("_status"):
        return "status"
    if any(word in key for word in ("error", "warning", "limitation", "message", "reason")):
        return "errors"
    if extension == ".svg" or "svg" in key or "vector" in key:
        return "svg"
    if extension == ".png" or "png" in key or "raster" in key or "bitmap" in key:
        return "png"
    if extension == ".json" and "result" not in key:
        return "issues"
    if "issue" in key or "repair_report" in key or "fix_report" in key:
        return "issues"
    return "unknown"


def make_field(name: str, schema: Any = None, declared: Any = None,
               required: bool = True) -> dict[str, Any]:
    schema_dict = schema if isinstance(schema, dict) else {}
    filename = declared.strip() if looks_file(declared) else ""
    if not filename:
        for key in ("path", "filename", "file", "output", "const", "default"):
            if looks_file(schema_dict.get(key)):
                filename = schema_dict[key].strip()
                break
    role = infer_role(name, filename)
    if role in ARTIFACTS and not filename:
        filename = ARTIFACTS[role]
    return {"name": name, "role": role, "schema": schema_dict,
            "filename": filename, "required": bool(required)}


def contract_fields(contract: Any) -> list[dict[str, Any]]:
    fields: dict[str, dict[str, Any]] = {}

    def add(field: dict[str, Any]) -> None:
        previous = fields.get(field["name"])
        if previous is None or field["required"]:
            fields[field["name"]] = field

    def walk_list(items: list[Any], parent_required: bool = True) -> None:
        for index, entry in enumerate(items):
            if isinstance(entry, str):
                declared = entry if looks_file(entry) else ""
                name = Path(declared).stem if declared else entry
                add(make_field(name, declared=declared, required=parent_required))
            elif isinstance(entry, dict):
                declared = next((entry[key] for key in ("path", "filename", "file", "output")
                                 if looks_file(entry.get(key))), "")
                name = str(entry.get("name", entry.get("id", entry.get("key",
                           Path(declared).stem if declared else f"output_{index}"))))
                add(make_field(name, entry, declared, entry.get("required", parent_required)))

    if isinstance(contract, list):
        walk_list(contract)
    elif isinstance(contract, dict):
        required_names = set(contract.get("required", [])) if isinstance(contract.get("required"), list) else set()
        properties = contract.get("properties")
        if isinstance(properties, dict):
            for name, schema in properties.items():
                required = name in required_names if required_names else True
                add(make_field(name, schema, required=required))
        for special in ("required_outputs", "outputs", "files", "artifacts"):
            value = contract.get(special)
            if isinstance(value, list):
                walk_list(value)
            elif isinstance(value, dict):
                for name, entry in value.items():
                    if isinstance(entry, dict):
                        declared = next((entry[key] for key in ("path", "filename", "file", "output")
                                         if looks_file(entry.get(key))), "")
                        add(make_field(name, entry, declared, entry.get("required", True)))
                    elif isinstance(entry, str):
                        add(make_field(name, declared=entry, required=name in required_names if required_names else True))
        if not fields:
            for name, entry in contract.items():
                if name in ("required", "additionalProperties", "$schema", "title", "description", "type"):
                    continue
                required = name in required_names if required_names else True
                if looks_file(entry) or isinstance(entry, dict) or name in required_names or infer_role(name) != "unknown":
                    add(make_field(name, entry if isinstance(entry, dict) else None,
                                   entry if isinstance(entry, str) else None, required))
    return list(fields.values())


def safe_destination(output_dir: Path, declared: str) -> tuple[Path, str]:
    path = Path(declared)
    if path.is_absolute():
        path = Path(path.name)
    if not path.name or ".." in path.parts:
        raise ContractError(f"unsafe output path in output_contract: {declared!r}")
    root = output_dir.resolve()
    destination = (root / path).resolve()
    if destination != root and root not in destination.parents:
        raise ContractError(f"output escapes result directory: {declared!r}")
    return destination, path.as_posix()


def empty_value(schema: dict[str, Any]) -> Any:
    if "const" in schema:
        return schema["const"]
    if "default" in schema:
        return schema["default"]
    return {"string": "", "array": [], "object": {}, "boolean": False}.get(schema.get("type"))


def status_value(field: dict[str, Any] | None, complete: bool) -> str:
    desired = "complete" if complete else "partial"
    enum = field.get("schema", {}).get("enum", []) if field else []
    if isinstance(enum, list) and enum:
        if desired in enum:
            return desired
        alternatives = ("success", "completed", "ok") if complete else ("failed", "incomplete", "error")
        return next((value for value in alternatives if value in enum), "")
    return desired


def copy_artifact(source: Path, destination: Path) -> None:
    if source.resolve() == destination.resolve():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def write_result(case: dict[str, Any], artifacts_dir: Path, output_dir: Path,
                 forced_partial: bool = False, initial_errors: list[str] | None = None
                 ) -> tuple[dict[str, Any], bool]:
    messages = list(initial_errors or [])
    output_dir.mkdir(parents=True, exist_ok=True)
    contract = case.get("output_contract")
    fields = contract_fields(contract)
    if not fields:
        messages.append("missing or unsupported output_contract; no fields were guessed")
    case_id = str(case.get("case_id", "unknown"))
    if "case_id" not in case:
        messages.append("case_id is missing")
    result: dict[str, Any] = {}
    for field in fields:
        name, role = field["name"], field["role"]
        if role == "case_id":
            result[name] = case_id
        elif role in ("status", "complete", "errors"):
            continue
        elif role in ARTIFACTS:
            declared = field["filename"] or ARTIFACTS[role]
            result[name] = declared
            source = artifacts_dir / ARTIFACTS[role]
            try:
                destination, normalized = safe_destination(output_dir, declared)
                result[name] = normalized
            except ContractError as error:
                result[name] = ""
                messages.append(str(error))
                continue
            if source.is_file():
                try:
                    copy_artifact(source, destination)
                except OSError as error:
                    messages.append(f"required artifact {name!r} could not be copied: {error}")
            else:
                if destination != source and destination.is_file():
                    destination.unlink()
                if field["required"]:
                    messages.append(f"required artifact {name!r} was not generated: {source.name}")
        else:
            result[name] = empty_value(field["schema"])
            if field["required"]:
                messages.append(f"required output_contract field {name!r} has no honest automatic mapping")
    complete = not forced_partial and not messages
    for field in fields:
        name, role = field["name"], field["role"]
        if role == "status":
            result[name] = status_value(field, complete)
        elif role == "complete":
            result[name] = complete
        elif role == "errors":
            result[name] = "; ".join(messages) if field["schema"].get("type") == "string" else messages
    result.setdefault("case_id", case_id)
    if not any(field["role"] == "status" for field in fields):
        result["status"] = "complete" if complete else "partial"
    if not any(field["role"] == "errors" for field in fields):
        result["errors"] = messages
    if isinstance(contract, dict) and contract.get("additionalProperties") is False:
        allowed = set(contract.get("properties", {})) | {"case_id"}
        result = {key: value for key, value in result.items() if key in allowed}
        result["case_id"] = case_id
    (output_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result, complete


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_json", type=Path)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--error", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        case = load_json(args.case_json)
        result, complete = write_result(case, args.artifacts_dir, args.output_dir,
                                        args.partial, args.error)
    except Exception as error:
        print(f"result_contract: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"result": str(args.output_dir / "result.json"),
                      "status": result.get("status", "unknown"),
                      "errors": len(result.get("errors", []))}, ensure_ascii=False))
    return 0 if complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
