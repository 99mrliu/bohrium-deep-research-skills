#!/usr/bin/env python3
"""Build an honest result.json from a case-specific output contract.

Stdlib only. The script writes a partial result even when required values are
missing; a nonzero exit status then tells the agent to resolve them. It supports
JSON-Schema-style ``properties``/``required`` and simple ``fields`` contracts.
It deliberately does not invent values for unknown required fields.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def nested_value(data: dict[str, Any], key: str) -> Any:
    if key in data:
        return data[key]
    for parent in ("case", "input", "task", "metadata"):
        child = data.get(parent)
        if isinstance(child, dict) and key in child:
            return child[key]
    return None


def normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def coerce_contract(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    for key in ("json_schema", "schema"):
        if isinstance(raw.get(key), dict):
            return raw[key]
    if isinstance(raw.get("properties"), dict):
        return raw
    fields = raw.get("fields", raw.get("required_fields"))
    properties: dict[str, Any] = {}
    required: list[str] = []
    if isinstance(fields, list):
        for field in fields:
            if isinstance(field, str):
                properties[field] = {"type": "string"}
                required.append(field)
            elif isinstance(field, dict) and isinstance(field.get("name"), str):
                name = field["name"]
                properties[name] = {k: v for k, v in field.items() if k not in {"name", "required"}}
                if field.get("required", True):
                    required.append(name)
    elif isinstance(fields, dict):
        for name, definition in fields.items():
            if isinstance(definition, str):
                definition = {"type": definition}
            if not isinstance(definition, dict):
                definition = {}
            properties[name] = {k: v for k, v in definition.items() if k != "required"}
            if definition.get("required", True):
                required.append(name)
    if properties:
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": raw.get("additionalProperties", True),
        }
    return None


def artifact_name(path: Path | None, output_dir: Path) -> str | None:
    if path is None or not path.is_file():
        return None
    resolved = path.resolve()
    try:
        return resolved.relative_to(output_dir.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def status_value(schema: dict[str, Any], success: bool) -> str:
    choices = schema.get("enum")
    if isinstance(choices, list) and choices:
        preferences = (
            ("success", "completed", "complete", "ok", "passed")
            if success
            else ("partial", "failed", "error", "incomplete")
        )
        for wanted in preferences:
            for choice in choices:
                if isinstance(choice, str) and choice.lower() == wanted:
                    return choice
        return choices[0]
    return "success" if success else "partial"


def build(args: argparse.Namespace) -> tuple[dict[str, Any], list[str], list[str]]:
    case = load_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("Case root must be a JSON object")
    case_id = nested_value(case, "case_id") or nested_value(case, "id")
    if not isinstance(case_id, str) or not case_id:
        raise ValueError("Case has no non-empty case_id (or id)")
    language = nested_value(case, "output_language") or nested_value(case, "language")
    raw_contract = nested_value(case, "output_contract")
    schema = coerce_contract(raw_contract)
    fallback = schema is None
    if fallback:
        schema = {
            "type": "object",
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string"},
                "corrected_image": {"type": "string"},
                "label_audit": {"type": "string"},
                "limitations": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["case_id", "status", "corrected_image", "label_audit", "limitations"],
            "additionalProperties": True,
        }

    candidate: dict[str, Any] = {}
    if args.candidate:
        loaded = load_json(args.candidate)
        if not isinstance(loaded, dict):
            raise ValueError("Candidate result must be a JSON object")
        candidate = loaded

    image = artifact_name(args.image, args.output_dir)
    svg = artifact_name(args.svg, args.output_dir)
    audit = artifact_name(args.audit, args.output_dir)
    unresolved: list[str] = []
    errors: list[str] = []
    limitations: list[str] = []
    if fallback:
        limitations.append("No supported output_contract schema was found; used the documented generic fallback.")
    if args.image is not None and image is None:
        errors.append(f"Corrected image is not an existing file: {args.image}")
    if args.svg is not None and svg is None:
        errors.append(f"Corrected SVG is not an existing file: {args.svg}")
    if args.audit is not None and audit is None:
        errors.append(f"Label audit is not an existing file: {args.audit}")
    if args.audit is not None and audit is not None:
        audit_data = load_json(args.audit)
        if not isinstance(audit_data, dict) or audit_data.get("passed") is not True:
            errors.append("Label audit does not contain passed: true")

    def auto_value(key: str, spec: dict[str, Any], path: str) -> Any:
        normalized = normalize_key(key)
        kind = spec.get("type")
        if isinstance(kind, list):
            kind = next((item for item in kind if item != "null"), "null")
        if "const" in spec:
            return copy.deepcopy(spec["const"])
        if normalized in {"caseid", "id"} and kind in {None, "string"}:
            return case_id
        if "status" in normalized and kind in {None, "string"}:
            return status_value(spec, args.status == "success")
        if "language" in normalized and isinstance(language, str) and kind in {None, "string"}:
            return language
        if kind == "object" or isinstance(spec.get("properties"), dict):
            value: dict[str, Any] = {}
            properties = spec.get("properties", {})
            required = spec.get("required", [])
            if isinstance(properties, dict) and isinstance(required, list):
                for child in required:
                    if isinstance(child, str) and child in properties:
                        value[child] = auto_value(child, properties[child], f"{path}.{child}")
            return value
        if kind == "array" or normalized in {"artifacts", "outputs", "files", "limitations", "warnings", "errors"}:
            if normalized in {"limitations", "warnings", "errors", "notes"}:
                return []
            if normalized in {"artifacts", "outputs", "files"}:
                values = [value for value in (image, svg, audit) if value is not None]
                return values
            return []
        if kind in {"number", "integer"}:
            unresolved.append(path)
            return None
        if kind == "boolean":
            # False is the conservative value for unverified completion flags.
            return False
        if "svg" in normalized and svg is not None:
            return svg
        if any(token in normalized for token in ("image", "figure", "png", "corrected", "edited")) and image is not None:
            return image
        if any(token in normalized for token in ("audit", "labelreport", "verification")) and audit is not None:
            return audit
        if normalized in {"limitations", "notes", "message"}:
            return ""
        unresolved.append(path)
        return None

    properties = schema.get("properties", {})
    required = schema.get("required", [])
    if not isinstance(properties, dict) or not isinstance(required, list):
        raise ValueError("Resolved output_contract needs object properties and required array")
    # The Harbor task requires case_id even when a case-local schema omits it.
    if "case_id" not in properties:
        schema = dict(schema)
        properties = dict(properties)
        properties["case_id"] = {"type": "string"}
        schema["properties"] = properties
        required = list(required) + ["case_id"]
        schema["required"] = required
    elif "case_id" not in required:
        required = list(required) + ["case_id"]
        schema = dict(schema)
        schema["required"] = required
    selected = [key for key in required if isinstance(key, str) and key in properties]
    for optional in ("case_id", "status", "limitations"):
        if optional in properties and optional not in selected:
            selected.append(optional)
    result = {key: auto_value(key, properties[key], key) for key in selected}

    def merge(base: dict[str, Any], supplied: dict[str, Any], spec: dict[str, Any], path: str = "") -> dict[str, Any]:
        merged = copy.deepcopy(base)
        props = spec.get("properties", {}) if isinstance(spec, dict) else {}
        closed = isinstance(spec, dict) and spec.get("additionalProperties") is False
        for key, value in supplied.items():
            if closed and key not in props:
                errors.append(f"Candidate key is forbidden by additionalProperties=false: {path}{key}")
                continue
            child_path = f"{path}{key}"
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                child_spec = props.get(key, {}) if isinstance(props, dict) else {}
                merged[key] = merge(merged[key], value, child_spec, child_path + ".")
            else:
                merged[key] = copy.deepcopy(value)
        return merged

    result = merge(result, candidate, schema)
    if schema.get("additionalProperties") is not False:
        if "case_id" not in result:
            result["case_id"] = case_id
        if "status" not in result:
            result["status"] = "success" if args.status == "success" else "partial"
        if "limitations" not in result:
            result["limitations"] = []

    if result.get("case_id") != case_id:
        errors.append("result.case_id does not match the case")
        result["case_id"] = case_id

    def check_types(value: Any, spec: dict[str, Any], path: str, is_required: bool = True) -> None:
        if value is None:
            if is_required:
                unresolved.append(path)
            return
        kind = spec.get("type")
        if isinstance(kind, list):
            if value is None and "null" in kind:
                return
            kind = next((item for item in kind if item != "null"), None)
        matches = True
        if kind == "string":
            matches = isinstance(value, str)
        elif kind == "boolean":
            matches = isinstance(value, bool)
        elif kind == "integer":
            matches = isinstance(value, int) and not isinstance(value, bool)
        elif kind == "number":
            matches = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        elif kind == "array":
            matches = isinstance(value, list)
        elif kind == "object":
            matches = isinstance(value, dict)
        if not matches:
            errors.append(f"Wrong JSON type at {path}: expected {kind}")
            return
        enum = spec.get("enum")
        if isinstance(enum, list) and value not in enum:
            errors.append(f"Value at {path} is not in the contract enum")
        if isinstance(value, dict):
            props = spec.get("properties", {})
            required_keys = spec.get("required", [])
            if isinstance(required_keys, list):
                for child in required_keys:
                    if child not in value:
                        errors.append(f"Missing required key: {path}.{child}")
                    elif isinstance(props, dict) and isinstance(props.get(child), dict):
                        check_types(value[child], props[child], f"{path}.{child}")
            if spec.get("additionalProperties") is False and isinstance(props, dict):
                for child in value:
                    if child not in props:
                        errors.append(f"Forbidden key: {path}.{child}")
        if isinstance(value, list) and isinstance(spec.get("items"), dict):
            for index, item in enumerate(value):
                check_types(item, spec["items"], f"{path}[{index}]")

    check_types(result, schema, "result")
    unresolved = list(dict.fromkeys(unresolved))
    for path in unresolved:
        errors.append(f"Required value is unresolved: {path}")

    # Check likely artifact fields without treating arbitrary URLs or notes as files.
    for key, value in result.items():
        normalized = normalize_key(key)
        if isinstance(value, str) and any(token in normalized for token in ("image", "figure", "svg", "audit", "filepath")):
            if value and not urlparse(value).scheme:
                candidate_path = args.output_dir / value
                if not candidate_path.is_file():
                    errors.append(f"Declared artifact does not exist in output directory: {key}={value}")

    if errors and args.status == "success":
        requested_status = "success"
        actual_status = "partial"
    else:
        requested_status = args.status
        actual_status = args.status
    if actual_status != requested_status or (errors and result.get("status") == "success"):
        if isinstance(properties.get("status"), dict):
            result["status"] = status_value(properties["status"], False)
        elif "status" in result:
            result["status"] = "partial"

    all_limitations = limitations + errors
    if all_limitations:
        if isinstance(result.get("limitations"), list):
            result["limitations"] = list(dict.fromkeys(result["limitations"] + all_limitations))
        elif isinstance(result.get("limitations"), str):
            result["limitations"] = "; ".join(all_limitations)
        elif schema.get("additionalProperties") is not False:
            result["limitations"] = all_limitations
    return result, errors, limitations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--svg", type=Path)
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--candidate", type=Path, help="Case-specific values to merge into the generated skeleton")
    parser.add_argument("--status", choices=("success", "partial"), default="partial")
    parser.add_argument("--result", type=Path, help="Defaults to OUTPUT_DIR/result.json")
    args = parser.parse_args(argv)
    result_path = args.result or args.output_dir / "result.json"
    try:
        result, errors, _ = build(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        # If intake itself is unreadable, do not invent a case_id or claim success.
        result = {"case_id": None, "status": "partial", "limitations": [f"Result generation failed: {exc}"]}
        errors = [str(exc)]
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for message in errors:
        print(f"ERROR: {message}", file=sys.stderr)
    if errors:
        print(f"Wrote honest partial result to {result_path}", file=sys.stderr)
        return 1
    if args.status != "success":
        print(f"Wrote partial result to {result_path}; pass --status success only after verification", file=sys.stderr)
        return 1
    print(f"Wrote verified contract-shaped result to {result_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
