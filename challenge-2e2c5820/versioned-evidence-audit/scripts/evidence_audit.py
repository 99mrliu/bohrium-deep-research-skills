#!/usr/bin/env python3
"""Deterministic, citation-checked, versioned feasibility audit (stdlib only)."""

from __future__ import annotations

import argparse
import copy
import datetime as _datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any
from urllib.parse import unquote


STATUSES = {
    "satisfied",
    "violated",
    "missing",
    "conflicting",
    "unknown",
    "not_applicable",
}
GOOD_STATUSES = {"satisfied", "not_applicable"}
HARD_BAD_STATUSES = {"violated", "conflicting"}
RESERVED_RESULT_FIELDS = {
    "case_id",
    "status",
    "sources",
    "uncertainty",
    "change_record",
}
SCRIPT_VERSION = "1.0"
MISSING = object()


class AuditError(Exception):
    """An input, evidence, or contract validation error."""


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat()


def load_json(path: Path, label: str) -> Any:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise AuditError(f"Cannot read {label} {path}: {exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AuditError(f"{label} is not UTF-8: {path}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise AuditError(
            f"Invalid JSON in {label} {path} at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
        ) as handle:
            tmp_name = handle.name
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if tmp_name and os.path.exists(tmp_name):
            os.unlink(tmp_name)


def write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def require_nonempty_string(value: Any, label: str, errors: list[str]) -> str:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{label} must be a non-empty string")
        return ""
    return value.strip()


def inside_file(root: Path, raw_path: Any, label: str, errors: list[str]) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path.strip():
        errors.append(f"{label} must be a non-empty path string")
        return None
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        errors.append(f"{label} does not resolve to an existing file: {raw_path}: {exc}")
        return None
    try:
        resolved.relative_to(root)
    except ValueError:
        errors.append(f"{label} escapes input-root: {raw_path}")
        return None
    if not resolved.is_file():
        errors.append(f"{label} is not a regular file: {raw_path}")
        return None
    return resolved


def relative_display(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


# ---------- output_contract normalization ----------


def spec_from_value(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return copy.deepcopy(value)
    if isinstance(value, str):
        return {"type": value}
    if value is None:
        return {}
    # Unknown shorthand remains unconstrained rather than inventing a type.
    return {}


def field_name(item: dict[str, Any]) -> str | None:
    for key in ("name", "field", "key", "id"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def parse_field_collection(collection: Any, label: str = "output_contract") -> list[dict[str, Any]]:
    """Normalize list[str], list[field dict], properties, fields and outputs forms."""
    if isinstance(collection, list):
        nodes: list[dict[str, Any]] = []
        for index, item in enumerate(collection):
            if isinstance(item, str) and item.strip():
                nodes.append({"name": item.strip(), "spec": {}, "required": True})
                continue
            if not isinstance(item, dict):
                raise AuditError(f"{label}[{index}] must be a field name or field object")
            name = field_name(item)
            if not name:
                raise AuditError(f"{label}[{index}] lacks a non-empty name/field/key/id")
            spec = copy.deepcopy(item)
            for key in ("name", "field", "key", "id"):
                spec.pop(key, None)
            required = bool(spec.pop("required", True))
            if isinstance(spec.get("schema"), dict):
                schema = copy.deepcopy(spec.pop("schema"))
                schema.update(spec)
                spec = schema
            nodes.append({"name": name, "spec": spec, "required": required})
        ensure_unique_field_names(nodes, label)
        return nodes

    if not isinstance(collection, dict):
        raise AuditError(f"{label} must be a list or object")

    if isinstance(collection.get("properties"), dict):
        required_names = collection.get("required", [])
        if not isinstance(required_names, list):
            raise AuditError(f"{label}.required must be an array")
        nodes = mapping_nodes(collection["properties"], required_names, f"{label}.properties")
        return nodes

    containers = [key for key in ("fields", "outputs") if key in collection]
    if containers:
        nodes = []
        for key in containers:
            nodes.extend(parse_field_collection(collection[key], f"{label}.{key}"))
        ensure_unique_field_names(nodes, label)
        return nodes

    if field_name(collection):
        return parse_field_collection([collection], label)

    # Also accept the common direct mapping {"field": {"type": ...}} form.
    metadata = {"type", "required", "description", "title", "$schema", "additionalProperties"}
    mapping = {key: value for key, value in collection.items() if key not in metadata}
    if not mapping and collection:
        raise AuditError(f"{label} has no properties, fields, outputs, or field definitions")
    return mapping_nodes(mapping, collection.get("required", []), label)


def mapping_nodes(mapping: Any, required_names: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(mapping, dict):
        raise AuditError(f"{label} must be an object")
    if not isinstance(required_names, list):
        raise AuditError(f"{label}.required must be an array")
    required_set = {name for name in required_names if isinstance(name, str)}
    nodes = []
    for name, raw_spec in mapping.items():
        if not isinstance(name, str) or not name.strip():
            raise AuditError(f"{label} contains an invalid field name")
        spec = spec_from_value(raw_spec)
        required = bool(spec.pop("required", name in required_set or not required_set))
        nodes.append({"name": name.strip(), "spec": spec, "required": required})
    ensure_unique_field_names(nodes, label)
    return nodes


def ensure_unique_field_names(nodes: list[dict[str, Any]], label: str) -> None:
    seen = set()
    for node in nodes:
        name = node["name"]
        if name in seen:
            raise AuditError(f"{label} contains duplicate field {name!r}")
        seen.add(name)


def child_nodes(spec: dict[str, Any], label: str) -> list[dict[str, Any]]:
    if isinstance(spec.get("properties"), dict):
        required = spec.get("required", [])
        return mapping_nodes(spec["properties"], required, f"{label}.properties")
    containers = [key for key in ("fields", "outputs") if key in spec]
    if containers:
        nodes = []
        for key in containers:
            nodes.extend(parse_field_collection(spec[key], f"{label}.{key}"))
        ensure_unique_field_names(nodes, label)
        return nodes
    return []


def normalized_type(spec: dict[str, Any]) -> Any:
    value = spec.get("type")
    aliases = {
        "str": "string",
        "text": "string",
        "int": "integer",
        "float": "number",
        "bool": "boolean",
        "list": "array",
        "dict": "object",
    }
    if isinstance(value, str):
        return aliases.get(value.lower(), value.lower())
    if isinstance(value, list):
        return [aliases.get(item.lower(), item.lower()) for item in value if isinstance(item, str)]
    return value


def type_matches(value: Any, expected: str) -> bool:
    if expected in ("any", "*", ""):
        return True
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    return True  # Unknown extension types cannot be validated safely.


def placeholder_for(spec: dict[str, Any], label: str) -> Any:
    children = child_nodes(spec, label)
    expected = normalized_type(spec)
    if children or expected == "object":
        return {node["name"]: placeholder_for(node["spec"], f"{label}.{node['name']}") for node in children}
    if expected == "array":
        return []
    return None


def validate_value(value: Any, spec: dict[str, Any], path: str, errors: list[str]) -> None:
    if value is None:
        return
    expected = normalized_type(spec)
    expected_types = expected if isinstance(expected, list) else ([expected] if expected else [])
    if expected_types and not any(type_matches(value, item) for item in expected_types):
        errors.append(f"contract field {path} has type {type(value).__name__}; expected {expected_types}")
        return
    if "enum" in spec and isinstance(spec["enum"], list) and value not in spec["enum"]:
        errors.append(f"contract field {path} is not in its enum")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(spec.get("minimum"), (int, float)) and value < spec["minimum"]:
            errors.append(f"contract field {path} is below minimum {spec['minimum']}")
        if isinstance(spec.get("maximum"), (int, float)) and value > spec["maximum"]:
            errors.append(f"contract field {path} exceeds maximum {spec['maximum']}")
    if isinstance(value, str):
        if isinstance(spec.get("minLength"), int) and len(value) < spec["minLength"]:
            errors.append(f"contract field {path} violates minLength")
        if isinstance(spec.get("maxLength"), int) and len(value) > spec["maxLength"]:
            errors.append(f"contract field {path} violates maxLength")
        if isinstance(spec.get("pattern"), str):
            try:
                if re.search(spec["pattern"], value) is None:
                    errors.append(f"contract field {path} does not match pattern")
            except re.error as exc:
                errors.append(f"contract field {path} has invalid pattern: {exc}")
    if isinstance(value, list):
        if isinstance(spec.get("minItems"), int) and len(value) < spec["minItems"]:
            errors.append(f"contract field {path} violates minItems")
        if isinstance(spec.get("maxItems"), int) and len(value) > spec["maxItems"]:
            errors.append(f"contract field {path} violates maxItems")
        if isinstance(spec.get("items"), dict):
            for index, item in enumerate(value):
                validate_value(item, spec["items"], f"{path}[{index}]", errors)
    if isinstance(value, dict):
        children = child_nodes(spec, path)
        known = {node["name"] for node in children}
        if spec.get("additionalProperties") is False:
            for key in value:
                if key not in known:
                    errors.append(f"contract field {path}.{key} is not allowed")
        for node in children:
            name = node["name"]
            if name in value and value[name] is not None:
                validate_value(value[name], node["spec"], f"{path}.{name}", errors)
            elif node.get("required") and name not in value:
                # Missing children are materialized as honest placeholders by build_contract.
                continue


def normalized_field_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def auto_contract_value(name: str, context: dict[str, Any]) -> Any:
    key = normalized_field_name(name)
    verdicts = {plan["plan_id"]: plan["verdict"] for plan in context["plans"]}
    recommendation = context.get("recommendation") or {}
    if key in {"plan_verdicts", "verdicts", "feasibility_by_version"}:
        return verdicts
    if key in {"feasibility", "verdict"}:
        if len(verdicts) == 1:
            return next(iter(verdicts.values()))
        return verdicts
    if key in {"selected_plan_id", "recommended_version"}:
        return recommendation.get("selected_plan_id", MISSING) or MISSING
    if key == "recommendation":
        return recommendation.get("rationale", MISSING) or MISSING
    if key in {"conditions", "start_conditions", "conditions_to_start"}:
        return [condition for plan in context["plans"] for condition in plan["start_conditions"]]
    if key == "evidence_matrix":
        return "evidence_matrix.md"
    if key == "version_comparison":
        return "version_comparison.md"
    return MISSING


def build_contract(
    nodes: list[dict[str, Any]],
    supplied: dict[str, Any],
    context: dict[str, Any] | None,
    prefix: str = "",
) -> tuple[dict[str, Any], list[str], dict[str, str], list[str]]:
    values: dict[str, Any] = {}
    missing: list[str] = []
    origins: dict[str, str] = {}
    errors: list[str] = []
    for node in nodes:
        name = node["name"]
        spec = node["spec"]
        path = f"{prefix}.{name}" if prefix else name
        if name in RESERVED_RESULT_FIELDS and not prefix:
            values[name] = placeholder_for(spec, path)
            origins[path] = "runtime"
            continue

        origin = "explicit"
        if name in supplied and supplied[name] is not None:
            value = copy.deepcopy(supplied[name])
        else:
            value = MISSING
            if context is not None:
                candidate = auto_contract_value(name, context)
                if candidate is not MISSING:
                    trial_errors: list[str] = []
                    validate_value(candidate, spec, path, trial_errors)
                    if not trial_errors:
                        value = copy.deepcopy(candidate)
                        origin = "mapped"
            if value is MISSING:
                value = placeholder_for(spec, path)
                origin = "placeholder"
                missing.append(path)

        children = child_nodes(spec, path)
        if children and isinstance(value, dict):
            child_supplied = value if origin == "explicit" else {}
            child_values, child_missing, child_origins, child_errors = build_contract(
                children, child_supplied, context, path
            )
            # Explicit extra properties are retained unless prohibited by validation.
            merged = copy.deepcopy(value)
            merged.update(child_values)
            value = merged
            missing.extend(child_missing)
            origins.update(child_origins)
            errors.extend(child_errors)
        elif children and value is None:
            child_values, child_missing, child_origins, child_errors = build_contract(
                children, {}, context, path
            )
            value = child_values
            missing.extend(child_missing)
            origins.update(child_origins)
            errors.extend(child_errors)

        origins[path] = origin
        values[name] = value
        validate_value(value, spec, path, errors)
    return values, missing, origins, errors


# ---------- evidence and audit validation ----------


def json_pointer(tokens: str) -> list[str]:
    if tokens == "":
        return []
    if not tokens.startswith("/"):
        raise ValueError("JSON Pointer must be empty or start with '/'")
    result = []
    for token in tokens[1:].split("/"):
        # Detect invalid escapes rather than silently leaving them literal.
        index = 0
        decoded = ""
        while index < len(token):
            if token[index] == "~":
                if index + 1 >= len(token) or token[index + 1] not in "01":
                    raise ValueError(f"invalid JSON Pointer escape in {token!r}")
                decoded += "~" if token[index + 1] == "0" else "/"
                index += 2
            else:
                decoded += token[index]
                index += 1
        result.append(decoded)
    return result


def resolve_json_pointer(document: Any, pointer: str) -> Any:
    current = document
    for token in json_pointer(pointer):
        if isinstance(current, dict):
            if token not in current:
                raise ValueError(f"member {token!r} does not exist")
            current = current[token]
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", token):
                raise ValueError(f"invalid array index {token!r}")
            index = int(token)
            if index >= len(current):
                raise ValueError(f"array index {index} is out of range")
            current = current[index]
        else:
            raise ValueError(f"cannot descend through scalar at token {token!r}")
    return current


def pointer_from_locator(locator: str) -> str | None:
    if locator.startswith("/"):
        return locator
    if locator == "#" or locator.startswith("#/"):
        return unquote(locator[1:])
    return None


def page_number(locator: str) -> int | None:
    match = re.search(r"(?:\bpage\s*=?\s*|\bp\.\s*)(\d+)\b", locator, re.IGNORECASE)
    return int(match.group(1)) if match else None


PAGE_MARKER = re.compile(r"(?im)^\s*===\s*Page\s+(\d+)\s*===\s*$")


def quote_in_text(quote: str, text: str) -> bool:
    return normalize_ws(quote) in normalize_ws(text)


def verify_quote(source: dict[str, Any], locator: str, quote: str, label: str, errors: list[str]) -> None:
    pointer = pointer_from_locator(locator)
    if pointer is not None:
        try:
            document = json.loads(source["text"])
        except json.JSONDecodeError as exc:
            errors.append(f"{label}: JSON Pointer used but source is not valid JSON: {exc}")
            return
        try:
            target = resolve_json_pointer(document, pointer)
        except ValueError as exc:
            errors.append(f"{label}: invalid JSON Pointer {locator!r}: {exc}")
            return
        if isinstance(target, str):
            target_text = target
        elif isinstance(target, (dict, list)):
            target_text = json.dumps(target, ensure_ascii=False, separators=(",", ":"))
        elif target is None:
            target_text = "null"
        elif isinstance(target, bool):
            target_text = "true" if target else "false"
        else:
            target_text = str(target)
        if not quote_in_text(quote, target_text):
            errors.append(f"{label}: quote is not inside JSON Pointer value {locator!r}")
        return

    if not quote_in_text(quote, source["text"]):
        errors.append(f"{label}: quote does not occur in {source['path']} (only continuous whitespace is normalized)")
        return

    if source.get("extracted_from"):
        number = page_number(locator)
        if number is None:
            errors.append(f"{label}: extracted PDF text requires a page N locator")
            return
        markers = list(PAGE_MARKER.finditer(source["text"]))
        if markers:
            matching = [marker for marker in markers if int(marker.group(1)) == number]
            if not matching:
                errors.append(f"{label}: page {number} has no === Page N === marker")
                return
            marker = matching[0]
            marker_index = markers.index(marker)
            end = markers[marker_index + 1].start() if marker_index + 1 < len(markers) else len(source["text"])
            page_text = source["text"][marker.end():end]
            if not quote_in_text(quote, page_text):
                errors.append(f"{label}: quote exists in the file but not on declared page {number}")


def discover_case_plan_ids(case: dict[str, Any]) -> list[str] | None:
    for key in ("plans", "versions", "candidates", "candidate_plans", "experiment_plans"):
        value = case.get(key)
        if not isinstance(value, list) or not value:
            continue
        ids = []
        for index, item in enumerate(value):
            if isinstance(item, str) and item.strip():
                ids.append(item.strip())
            elif isinstance(item, dict):
                plan_id = next(
                    (item.get(field) for field in ("plan_id", "version_id", "id") if isinstance(item.get(field), str)),
                    None,
                )
                if not plan_id:
                    return None
                ids.append(plan_id.strip())
            else:
                return None
        if len(ids) != len(set(ids)):
            raise AuditError(f"case.{key} contains duplicate plan identifiers")
        return ids
    return None


def effective_gates(case: dict[str, Any], checks: list[dict[str, Any]]) -> tuple[dict[str, bool], dict[str, Any]]:
    gates = {check["check_id"]: bool(check["gate"]) for check in checks}
    thresholds: dict[str, Any] = {}

    def ensure_check(check_id: Any, label: str) -> str:
        if not isinstance(check_id, str) or check_id not in gates:
            raise AuditError(f"{label} references unknown check_id {check_id!r}")
        return check_id

    hard_gates = case.get("hard_gates", [])
    if isinstance(hard_gates, list):
        for index, check_id in enumerate(hard_gates):
            gates[ensure_check(check_id, f"hard_gates[{index}]")] = True
    elif isinstance(hard_gates, dict):
        for check_id, enabled in hard_gates.items():
            ensure_check(check_id, "hard_gates")
            if not isinstance(enabled, bool):
                raise AuditError(f"hard_gates.{check_id} must be boolean")
            gates[check_id] = enabled
    else:
        raise AuditError("case.hard_gates must be an array or object")

    overrides = case.get("gate_overrides", {})
    if not isinstance(overrides, dict):
        raise AuditError("case.gate_overrides must be an object")
    for check_id, enabled in overrides.items():
        ensure_check(check_id, "gate_overrides")
        if not isinstance(enabled, bool):
            raise AuditError(f"gate_overrides.{check_id} must be boolean")
        gates[check_id] = enabled

    raw_thresholds = case.get("hard_thresholds", {})
    if isinstance(raw_thresholds, dict):
        for check_id, threshold in raw_thresholds.items():
            ensure_check(check_id, "hard_thresholds")
            thresholds[check_id] = threshold
    elif isinstance(raw_thresholds, list):
        for index, item in enumerate(raw_thresholds):
            if not isinstance(item, dict):
                raise AuditError(f"hard_thresholds[{index}] must be an object")
            check_id = ensure_check(item.get("check_id"), f"hard_thresholds[{index}]")
            thresholds[check_id] = item
    else:
        raise AuditError("case.hard_thresholds must be an object or array")
    for check_id in thresholds:
        gates[check_id] = True
    return gates, thresholds


def generic_condition_text(text: str) -> bool:
    normalized = re.sub(r"[\s，。；;,.!！?？、_\-]+", "", text).lower()
    generic = {
        "进一步确认",
        "待确认",
        "确认",
        "进一步核实",
        "待补充",
        "补充材料",
        "tbd",
        "followup",
        "furtherconfirmation",
        "verify",
    }
    return normalized in generic or len(normalized) < 4


def validate_condition(judgment: dict[str, Any], label: str, errors: list[str]) -> None:
    if judgment.get("status") in GOOD_STATUSES:
        return
    condition = judgment.get("condition")
    if not isinstance(condition, dict):
        errors.append(f"{label}.condition is required for non-satisfied/NA status")
        return
    for key in ("action", "owner", "acceptance_criterion"):
        value = condition.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{label}.condition.{key} must be non-empty")
    action = condition.get("action")
    acceptance = condition.get("acceptance_criterion")
    if judgment.get("status") in {"missing", "unknown"}:
        if isinstance(action, str) and generic_condition_text(action):
            errors.append(f"{label}: missing/unknown action cannot be only a generic confirmation request")
        if isinstance(acceptance, str) and generic_condition_text(acceptance):
            errors.append(f"{label}: missing/unknown acceptance_criterion is not testable")


def validate_audit(
    case: dict[str, Any], audit: Any, input_root: Path, check_library: dict[str, Any]
) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(audit, dict):
        raise AuditError("audit.json must be an object")
    if audit.get("schema_version") != "1.0":
        errors.append("audit.schema_version must be '1.0'")
    if audit.get("case_id") != case["case_id"]:
        errors.append("audit.case_id must exactly match case.case_id")
    if not isinstance(audit.get("contract_results"), dict):
        errors.append("audit.contract_results must be an object")
    if not isinstance(audit.get("uncertainty", []), list) or any(
        not isinstance(item, str) or not item.strip() for item in audit.get("uncertainty", [])
    ):
        errors.append("audit.uncertainty must be an array of non-empty strings")
    raw_change_record = audit.get("change_record", [])
    if not isinstance(raw_change_record, list):
        errors.append("audit.change_record must be an array")
    else:
        for index, item in enumerate(raw_change_record):
            if not isinstance(item, dict):
                errors.append(f"audit.change_record[{index}] must be an object")
                continue
            require_nonempty_string(item.get("event"), f"audit.change_record[{index}].event", errors)
            if "details" not in item or item["details"] in (None, "", [], {}):
                errors.append(f"audit.change_record[{index}].details must be non-empty")

    checks = check_library["checks"]
    check_ids = [check["check_id"] for check in checks]
    check_set = set(check_ids)
    gates, thresholds = effective_gates(case, checks)

    try:
        root = input_root.resolve(strict=True)
    except OSError as exc:
        raise AuditError(f"input-root does not exist: {input_root}: {exc}") from exc
    if not root.is_dir():
        raise AuditError(f"input-root is not a directory: {input_root}")

    raw_sources = audit.get("sources")
    if not isinstance(raw_sources, list):
        errors.append("audit.sources must be an array")
        raw_sources = []
    sources: dict[str, dict[str, Any]] = {}
    source_order: list[str] = []
    for index, item in enumerate(raw_sources):
        label = f"sources[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{label} must be an object")
            continue
        source_id = require_nonempty_string(item.get("source_id"), f"{label}.source_id", errors)
        if source_id in sources:
            errors.append(f"duplicate source_id {source_id!r}")
            continue
        path = inside_file(root, item.get("path"), f"{label}.path", errors)
        if not source_id or path is None:
            continue
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{label}: source must be readable UTF-8 text: {exc}")
            continue
        record = copy.deepcopy(item)
        record["path"] = relative_display(root, path)
        record["sha256"] = sha256_bytes(raw)
        record["bytes"] = len(raw)
        record["text"] = text
        record["_resolved"] = path
        if "extracted_from" in item:
            original = inside_file(root, item.get("extracted_from"), f"{label}.extracted_from", errors)
            if original is not None:
                if original.suffix.lower() != ".pdf":
                    errors.append(f"{label}.extracted_from must identify the original .pdf file")
                record["extracted_from"] = relative_display(root, original)
                record["extracted_from_sha256"] = sha256_bytes(original.read_bytes())
            record["page_verification"] = (
                "page-marker-and-global" if PAGE_MARKER.search(text) else "global-quote; declared-page-only"
            )
        sources[source_id] = record
        source_order.append(source_id)

    raw_plans = audit.get("plans")
    if not isinstance(raw_plans, list) or not raw_plans:
        errors.append("audit.plans must be a non-empty array")
        raw_plans = []
    plans: list[dict[str, Any]] = []
    plan_ids: set[str] = set()
    judge_ids: set[str] = set()
    for plan_index, raw_plan in enumerate(raw_plans):
        plabel = f"plans[{plan_index}]"
        if not isinstance(raw_plan, dict):
            errors.append(f"{plabel} must be an object")
            continue
        plan_id = require_nonempty_string(raw_plan.get("plan_id"), f"{plabel}.plan_id", errors)
        if plan_id in plan_ids:
            errors.append(f"duplicate plan_id {plan_id!r}")
            continue
        if plan_id:
            plan_ids.add(plan_id)
        for key in ("readable", "coverage_complete"):
            if not isinstance(raw_plan.get(key), bool):
                errors.append(f"{plabel}.{key} must be boolean")
        judgments = raw_plan.get("judgments")
        if not isinstance(judgments, list):
            errors.append(f"{plabel}.judgments must be an array")
            judgments = []
        seen_checks: set[str] = set()
        for judge_index, judgment in enumerate(judgments):
            jlabel = f"{plabel}.judgments[{judge_index}]"
            if not isinstance(judgment, dict):
                errors.append(f"{jlabel} must be an object")
                continue
            judge = require_nonempty_string(judgment.get("judge"), f"{jlabel}.judge", errors)
            if judge in judge_ids:
                errors.append(f"duplicate judge {judge!r}")
            if judge:
                judge_ids.add(judge)
            if judgment.get("plan_id") != plan_id:
                errors.append(f"{jlabel}.plan_id must equal enclosing plan_id {plan_id!r}")
            check_id = judgment.get("check_id")
            if check_id not in check_set:
                errors.append(f"{jlabel}.check_id is unknown: {check_id!r}")
            elif check_id in seen_checks:
                errors.append(f"{plabel} repeats check_id {check_id}")
            else:
                seen_checks.add(check_id)
            status = judgment.get("status")
            if status not in STATUSES:
                errors.append(f"{jlabel}.status is invalid: {status!r}")
            require_nonempty_string(judgment.get("finding"), f"{jlabel}.finding", errors)
            evidence = judgment.get("evidence")
            if not isinstance(evidence, list):
                errors.append(f"{jlabel}.evidence must be an array")
                evidence = []
            required_evidence = 2 if status == "conflicting" else (1 if status in {"satisfied", "violated", "not_applicable"} else 0)
            if len(evidence) < required_evidence:
                errors.append(f"{jlabel}: status {status} requires at least {required_evidence} evidence item(s)")
            if status == "conflicting" and len(evidence) >= 2:
                fingerprints = {
                    json.dumps(ev, ensure_ascii=False, sort_keys=True) for ev in evidence if isinstance(ev, dict)
                }
                if len(fingerprints) < 2:
                    errors.append(f"{jlabel}: conflicting evidence items must be distinct")
            if status == "missing":
                require_nonempty_string(judgment.get("search_scope"), f"{jlabel}.search_scope", errors)
                require_nonempty_string(judgment.get("absence_note"), f"{jlabel}.absence_note", errors)
            if status == "unknown":
                require_nonempty_string(judgment.get("explanation"), f"{jlabel}.explanation", errors)
            validate_condition(judgment, jlabel, errors)

            for evidence_index, ev in enumerate(evidence):
                elabel = f"{jlabel}.evidence[{evidence_index}]"
                if not isinstance(ev, dict):
                    errors.append(f"{elabel} must be an object")
                    continue
                source_id = require_nonempty_string(ev.get("source_id"), f"{elabel}.source_id", errors)
                locator = require_nonempty_string(ev.get("locator"), f"{elabel}.locator", errors)
                quote = ev.get("quote")
                if not isinstance(quote, str) or not quote.strip():
                    errors.append(f"{elabel}.quote must be a non-empty exact source fragment")
                    continue
                if source_id not in sources:
                    errors.append(f"{elabel} references unregistered source_id {source_id!r}")
                    continue
                source = sources[source_id]
                ev_path = inside_file(root, ev.get("path"), f"{elabel}.path", errors)
                if ev_path is not None and ev_path != source["_resolved"]:
                    errors.append(f"{elabel}.path does not match registered source {source_id}")
                if locator and quote:
                    verify_quote(source, locator, quote, elabel, errors)
        missing_checks = [check_id for check_id in check_ids if check_id not in seen_checks]
        if missing_checks:
            errors.append(f"{plabel} lacks complete 16-check coverage: {', '.join(missing_checks)}")
        plans.append(copy.deepcopy(raw_plan))

    expected_plan_ids = discover_case_plan_ids(case)
    if expected_plan_ids is not None and set(expected_plan_ids) != plan_ids:
        errors.append(
            f"audit plan roster differs from case: expected {expected_plan_ids}, got {sorted(plan_ids)}"
        )

    if errors:
        preview = "\n - ".join(errors[:80])
        if len(errors) > 80:
            preview += f"\n - ... {len(errors) - 80} more errors"
        raise AuditError(f"Audit validation failed with {len(errors)} error(s):\n - {preview}")

    clean_sources = []
    for source_id in source_order:
        source = {key: value for key, value in sources[source_id].items() if key not in {"text", "_resolved", "bytes"}}
        source["bytes"] = sources[source_id]["bytes"]
        clean_sources.append(source)
    return {
        "plans": plans,
        "sources": clean_sources,
        "gates": gates,
        "hard_thresholds": thresholds,
    }


# ---------- verdicts, comparisons, and rendering ----------


def verdict_for_plan(plan: dict[str, Any], gates: dict[str, bool]) -> dict[str, Any]:
    judgments = plan["judgments"]
    start_conditions = []
    blockers = []
    for judgment in judgments:
        check_id = judgment["check_id"]
        status = judgment["status"]
        is_gate = gates[check_id]
        if status not in GOOD_STATUSES:
            condition = copy.deepcopy(judgment["condition"])
            condition.update(
                {
                    "plan_id": plan["plan_id"],
                    "check_id": check_id,
                    "judge": judgment["judge"],
                    "status": status,
                    "blocker": bool(is_gate and status in HARD_BAD_STATUSES),
                }
            )
            start_conditions.append(condition)
        if is_gate and status in HARD_BAD_STATUSES:
            blockers.append({"check_id": check_id, "judge": judgment["judge"], "status": status})

    if not plan["readable"] or not plan["coverage_complete"]:
        verdict = "undetermined"
    elif blockers:
        verdict = "infeasible"
    elif any(item["status"] in {"missing", "unknown"} for item in judgments):
        verdict = "conditionally_feasible"
    elif any(item["status"] in HARD_BAD_STATUSES for item in judgments):
        verdict = "conditionally_feasible"
    else:
        verdict = "feasible"
    return {
        "plan_id": plan["plan_id"],
        "label": plan.get("label", plan["plan_id"]),
        "readable": plan["readable"],
        "coverage_complete": plan["coverage_complete"],
        "verdict": verdict,
        "blockers": blockers,
        "start_conditions": start_conditions,
        "judgments": judgments,
        "version_notes": plan.get("version_notes", ""),
    }


def evidence_fingerprint(judgment: dict[str, Any]) -> str:
    evidence = [
        {
            "source_id": item.get("source_id"),
            "path": item.get("path"),
            "locator": item.get("locator"),
            "quote": normalize_ws(item.get("quote", "")),
        }
        for item in judgment["evidence"]
    ]
    return json.dumps(evidence, ensure_ascii=False, sort_keys=True)


def compare_versions(plans: list[dict[str, Any]], gates: dict[str, bool]) -> list[dict[str, Any]]:
    comparisons = []
    for before, after in zip(plans, plans[1:]):
        before_map = {item["check_id"]: item for item in before["judgments"]}
        after_map = {item["check_id"]: item for item in after["judgments"]}
        changes = []
        added_blockers = []
        resolved_blockers = []
        for check_id in [item["check_id"] for item in before["judgments"]]:
            old = before_map[check_id]
            new = after_map[check_id]
            old_blocker = gates[check_id] and old["status"] in HARD_BAD_STATUSES
            new_blocker = gates[check_id] and new["status"] in HARD_BAD_STATUSES
            if new_blocker and not old_blocker:
                added_blockers.append(check_id)
            if old_blocker and not new_blocker:
                resolved_blockers.append(check_id)
            status_changed = old["status"] != new["status"]
            evidence_changed = evidence_fingerprint(old) != evidence_fingerprint(new)
            if not status_changed and not evidence_changed:
                continue
            changes.append(
                {
                    "check_id": check_id,
                    "change_type": (
                        "status_and_evidence_changed"
                        if status_changed and evidence_changed
                        else ("status_changed" if status_changed else "evidence_changed")
                    ),
                    "before_status": old["status"],
                    "after_status": new["status"],
                    "before_judge": old["judge"],
                    "after_judge": new["judge"],
                    "before_evidence": old["evidence"],
                    "after_evidence": new["evidence"],
                    "blocker_transition": (
                        "added" if new_blocker and not old_blocker else ("resolved" if old_blocker and not new_blocker else "none")
                    ),
                }
            )
        old_open = {item["check_id"] for item in before["judgments"] if item["status"] not in GOOD_STATUSES}
        new_open = {item["check_id"] for item in after["judgments"] if item["status"] not in GOOD_STATUSES}
        persistent = [item for item in after["start_conditions"] if item["check_id"] in old_open & new_open]
        comparisons.append(
            {
                "from_plan_id": before["plan_id"],
                "to_plan_id": after["plan_id"],
                "from_verdict": before["verdict"],
                "to_verdict": after["verdict"],
                "changes": changes,
                "added_blockers": added_blockers,
                "resolved_blockers": resolved_blockers,
                "persistent_conditions": persistent,
                "outstanding_conditions": after["start_conditions"],
                "to_version_notes": after.get("version_notes", ""),
            }
        )
    return comparisons


def determine_recommendation(
    audit: dict[str, Any], plans: list[dict[str, Any]]
) -> dict[str, Any]:
    by_id = {plan["plan_id"]: plan for plan in plans}
    judge_map = {
        judgment["judge"]: (plan["plan_id"], judgment)
        for plan in plans
        for judgment in plan["judgments"]
    }
    raw = audit.get("recommendation")
    if raw is not None:
        if not isinstance(raw, dict):
            raise AuditError("audit.recommendation must be null or an object")
        selected = raw.get("selected_plan_id")
        rationale = raw.get("rationale")
        judges = raw.get("evidence_judges")
        if selected not in by_id:
            raise AuditError("recommendation.selected_plan_id must reference an audited plan")
        if by_id[selected]["verdict"] in {"infeasible", "undetermined"}:
            raise AuditError("an infeasible or undetermined version cannot be recommended")
        if not isinstance(rationale, str) or not rationale.strip():
            raise AuditError("recommendation.rationale must be non-empty")
        if not isinstance(judges, list) or not judges or any(not isinstance(item, str) for item in judges):
            raise AuditError("recommendation.evidence_judges must be a non-empty string array")
        if len(judges) != len(set(judges)):
            raise AuditError("recommendation.evidence_judges contains duplicates")
        unknown = [item for item in judges if item not in judge_map]
        if unknown:
            raise AuditError(f"recommendation references unknown judges: {unknown}")
        if not any(judge_map[item][0] == selected for item in judges):
            raise AuditError("recommendation needs at least one evidence judge from the selected plan")
        return {
            "selected_plan_id": selected,
            "rationale": rationale.strip(),
            "evidence_judges": judges,
            "origin": "agent_evidence_backed",
        }
    feasible = [plan for plan in plans if plan["verdict"] == "feasible"]
    if len(feasible) == 1:
        selected = feasible[0]
        return {
            "selected_plan_id": selected["plan_id"],
            "rationale": "该版是唯一 16 项均为 satisfied/not_applicable 的版本；这是门槛资格建议，不是数量评分。",
            "evidence_judges": [item["judge"] for item in selected["judgments"]],
            "origin": "unique_feasible_rule",
        }
    return {
        "selected_plan_id": None,
        "rationale": "没有足够证据作唯一版本选择；不按问题数量或总分排名。",
        "evidence_judges": [],
        "origin": "none",
    }


def md(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def evidence_md(evidence: list[dict[str, Any]]) -> str:
    if not evidence:
        return "—"
    return "<br>".join(
        f"{md(item.get('source_id'))}; {md(item.get('path'))}; {md(item.get('locator'))}; “{md(item.get('quote'))}”"
        for item in evidence
    )


def condition_md(condition: Any) -> str:
    if not condition:
        return "—"
    return (
        f"action: {md(condition.get('action'))}; owner: {md(condition.get('owner'))}; "
        f"acceptance: {md(condition.get('acceptance_criterion'))}"
    )


def render_matrix(
    case_id: str,
    plans: list[dict[str, Any]],
    check_library: dict[str, Any],
    gates: dict[str, bool],
) -> str:
    check_map = {item["check_id"]: item for item in check_library["checks"]}
    category_map = {item["category_id"]: item["name"] for item in check_library["categories"]}
    lines = [
        "# 七类证据矩阵",
        "",
        f"case_id: `{case_id}`",
        "",
        "状态逐版独立判定；未报告不等于满足。引文 SHA256 见 audit_result.json 的 sources。",
        "",
        "## 版本结论",
        "",
        "| plan_id | verdict | 可读 | 覆盖完整 | 硬 blocker |",
        "|---|---|---|---|---|",
    ]
    for plan in plans:
        blockers = ", ".join(item["check_id"] for item in plan["blockers"]) or "—"
        lines.append(
            f"| {md(plan['plan_id'])} | {plan['verdict']} | {str(plan['readable']).lower()} | "
            f"{str(plan['coverage_complete']).lower()} | {md(blockers)} |"
        )
    for plan in plans:
        lines.extend(
            [
                "",
                f"## {plan['plan_id']}：16 项完整矩阵",
                "",
                "| 类别 | 检查 | gate | 状态 | finding | evidence（source/path/locator/quote） | condition |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        judgment_map = {item["check_id"]: item for item in plan["judgments"]}
        for check in check_library["checks"]:
            item = judgment_map[check["check_id"]]
            lines.append(
                f"| {md(category_map[check['category_id']])} | {check['check_id']} {md(check['title'])} | "
                f"{str(gates[check['check_id']]).lower()} | {item['status']} | {md(item['finding'])} | "
                f"{evidence_md(item['evidence'])} | {condition_md(item.get('condition'))} |"
            )
        lines.extend(["", f"### {plan['plan_id']} 显式开工条件", ""])
        if not plan["start_conditions"]:
            lines.append("无非 satisfied/NA 条件；仍须遵守来源材料中的全部常规操作约束。")
        else:
            lines.extend(
                [
                    "| check_id | judge | 状态 | blocker | action | owner | acceptance_criterion |",
                    "|---|---|---|---|---|---|---|",
                ]
            )
            for condition in plan["start_conditions"]:
                lines.append(
                    f"| {condition['check_id']} | {md(condition['judge'])} | {condition['status']} | "
                    f"{str(condition['blocker']).lower()} | {md(condition['action'])} | {md(condition['owner'])} | "
                    f"{md(condition['acceptance_criterion'])} |"
                )
        if plan.get("version_notes"):
            lines.extend(["", f"version_notes（不驱动判定）: {plan['version_notes']}"])
    lines.extend(["", "## 检查证据类型", ""])
    for check in check_library["checks"]:
        lines.append(f"- **{check['check_id']} {check['title']}**：{'、'.join(check['evidence_types'])}")
    return "\n".join(lines) + "\n"


def render_comparisons(comparisons: list[dict[str, Any]], recommendation: dict[str, Any]) -> str:
    lines = [
        "# 逐版本证据差异",
        "",
        "差异行只由同一 check_id 的状态或 evidence 变化产生；不使用总分或问题数量选版。",
        "",
    ]
    if not comparisons:
        lines.append("只有一个版本，没有相邻版本比较。")
    for comparison in comparisons:
        lines.extend(
            [
                f"## {comparison['from_plan_id']} → {comparison['to_plan_id']}",
                "",
                f"verdict: `{comparison['from_verdict']}` → `{comparison['to_verdict']}`",
                "",
                f"- 新增 blocker: {', '.join(comparison['added_blockers']) or '无'}",
                f"- 解除 blocker: {', '.join(comparison['resolved_blockers']) or '无'}",
                f"- 仍存条件: {', '.join(item['check_id'] + '/' + item['judge'] for item in comparison['persistent_conditions']) or '无'}",
                "",
                "| check_id | 变化 | 前状态 | 后状态 | 前证据 | 后证据 | blocker |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        if not comparison["changes"]:
            lines.append("| — | 无状态或证据变化 | — | — | — | — | — |")
        for change in comparison["changes"]:
            lines.append(
                f"| {change['check_id']} | {change['change_type']} | {change['before_status']} | {change['after_status']} | "
                f"{evidence_md(change['before_evidence'])} | {evidence_md(change['after_evidence'])} | {change['blocker_transition']} |"
            )
        lines.extend(["", "### 新版尚未关闭的全部开工条件", ""])
        if not comparison["outstanding_conditions"]:
            lines.append("无。")
        else:
            for condition in comparison["outstanding_conditions"]:
                lines.append(
                    f"- **{condition['check_id']} / {condition['judge']}**：{condition['action']}；"
                    f"责任方：{condition['owner']}；验收：{condition['acceptance_criterion']}。"
                )
        if comparison.get("to_version_notes"):
            lines.extend(["", f"Agent version_notes（不驱动上述差异）: {comparison['to_version_notes']}"])
        lines.append("")
    lines.extend(["## 版本选择建议", ""])
    if recommendation["selected_plan_id"]:
        lines.append(f"建议版本：`{recommendation['selected_plan_id']}`。")
    else:
        lines.append("不作唯一版本选择。")
    lines.append(recommendation["rationale"])
    lines.append(f"证据 judge：{', '.join(recommendation['evidence_judges']) or '无'}")
    return "\n".join(lines) + "\n"


# ---------- commands ----------


def case_and_contract(case_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    case = load_json(case_path, "case.json")
    if not isinstance(case, dict):
        raise AuditError("case.json must be an object")
    if not isinstance(case.get("case_id"), str) or not case["case_id"].strip():
        raise AuditError("case.json requires a non-empty case_id")
    case["case_id"] = case["case_id"].strip()
    if "output_contract" not in case:
        raise AuditError("case.json lacks output_contract")
    nodes = parse_field_collection(case["output_contract"])
    return case, nodes


def command_init(args: argparse.Namespace) -> int:
    case, nodes = case_and_contract(Path(args.case))
    values, missing, _, errors = build_contract(nodes, {}, None)
    if errors:
        raise AuditError("Contract placeholder construction failed:\n - " + "\n - ".join(errors))
    output = Path(args.output)
    uncertainty = ["init 仅创建诚实占位；尚未执行来源、16 项逐版审查或 finalize。"]
    uncertainty.extend(f"契约字段尚待填写：{path}" for path in missing)
    result = dict(values)
    result.update(
        {
            "case_id": case["case_id"],
            "status": "partial",
            "sources": [],
            "uncertainty": uncertainty,
            "change_record": [
                {
                    "event": "init",
                    "timestamp": utc_now(),
                    "details": "创建 output_contract 全字段占位；未声称审查完成。",
                }
            ],
        }
    )
    write_json(output / "result.json", result)
    print(json.dumps({"status": "partial", "result": str(output / "result.json"), "contract_fields_pending": missing}, ensure_ascii=False))
    return 0


def command_finalize(args: argparse.Namespace) -> int:
    case, nodes = case_and_contract(Path(args.case))
    audit_path = Path(args.audit)
    audit = load_json(audit_path, "audit.json")
    check_library = load_json(Path(args.checks), "checks.json")
    if not isinstance(check_library, dict) or not isinstance(check_library.get("checks"), list):
        raise AuditError("checks.json lacks a checks array")
    checks = check_library["checks"]
    required_check_ids = {
        "H1", "H2", "C1", "C2", "E1", "E2", "T1", "T2", "T3",
        "P1", "P2", "R1", "R2", "S1", "S2", "S3",
    }
    actual_check_ids = {item.get("check_id") for item in checks if isinstance(item, dict)}
    if len(checks) != 16 or actual_check_ids != required_check_ids:
        raise AuditError("checks.json must contain exactly the fixed 16 unique checks H1–S3")
    categories = check_library.get("categories")
    if not isinstance(categories, list) or {item.get("category_id") for item in categories if isinstance(item, dict)} != set("HCETPRS"):
        raise AuditError("checks.json must define all seven categories H/C/E/T/P/R/S")
    for check in checks:
        if not isinstance(check.get("check_id"), str) or not isinstance(check.get("gate"), bool):
            raise AuditError("each check requires check_id and boolean gate")

    validated = validate_audit(case, audit, Path(args.input_root), check_library)
    plans = [verdict_for_plan(plan, validated["gates"]) for plan in validated["plans"]]
    comparisons = compare_versions(plans, validated["gates"])
    recommendation = determine_recommendation(audit, plans)
    context = {"plans": plans, "recommendation": recommendation}

    supplied = audit["contract_results"]
    known_fields = {node["name"] for node in nodes}
    extras = sorted(set(supplied) - known_fields - RESERVED_RESULT_FIELDS)
    if extras:
        raise AuditError(f"audit.contract_results contains fields absent from output_contract: {extras}")
    contract_values, contract_missing, contract_origins, contract_errors = build_contract(
        nodes, supplied, context
    )
    if contract_errors:
        raise AuditError("Contract validation failed:\n - " + "\n - ".join(contract_errors))

    uncertainty = list(audit.get("uncertainty", []))
    for plan in plans:
        if not plan["readable"]:
            uncertainty.append(f"{plan['plan_id']}: 方案不可读，verdict=undetermined。")
        if not plan["coverage_complete"]:
            uncertainty.append(f"{plan['plan_id']}: 审查覆盖不全，verdict=undetermined。")
        for judgment in plan["judgments"]:
            if judgment["status"] in {"missing", "unknown"}:
                uncertainty.append(
                    f"{judgment['judge']} ({judgment['check_id']}): {judgment['status']} — {judgment['finding']}"
                )
    uncertainty.extend(f"output_contract 字段未由 Agent 填写且无法安全映射，保留占位：{path}" for path in contract_missing)
    # Stable de-duplication without losing detail.
    uncertainty = list(dict.fromkeys(uncertainty))
    partial = bool(contract_missing) or any(plan["verdict"] == "undetermined" for plan in plans)
    run_status = "partial" if partial else "success"

    matrix = render_matrix(case["case_id"], plans, check_library, validated["gates"])
    comparison_md = render_comparisons(comparisons, recommendation)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    atomic_write_text(output / "evidence_matrix.md", matrix)
    atomic_write_text(output / "version_comparison.md", comparison_md)

    case_bytes = Path(args.case).read_bytes()
    audit_bytes = audit_path.read_bytes()
    checks_bytes = Path(args.checks).read_bytes()
    audit_result = {
        "schema_version": "1.0",
        "script_version": SCRIPT_VERSION,
        "case_id": case["case_id"],
        "status": run_status,
        "inputs": {
            "case_sha256": sha256_bytes(case_bytes),
            "audit_sha256": sha256_bytes(audit_bytes),
            "checks_sha256": sha256_bytes(checks_bytes),
            "input_root": str(Path(args.input_root).resolve()),
        },
        "sources": validated["sources"],
        "effective_gates": validated["gates"],
        "case_hard_thresholds": validated["hard_thresholds"],
        "plans": plans,
        "version_comparisons": comparisons,
        "recommendation": recommendation,
        "contract_field_origins": contract_origins,
        "uncertainty": uncertainty,
    }
    write_json(output / "audit_result.json", audit_result)

    changes = copy.deepcopy(audit.get("change_record", []))
    changes.append(
        {
            "event": "finalize",
            "timestamp": utc_now(),
            "details": f"引文与 16 项逐版覆盖校验通过；运行状态 {run_status}。",
        }
    )
    for comparison in comparisons:
        changes.append(
            {
                "event": "version_comparison",
                "from_plan_id": comparison["from_plan_id"],
                "to_plan_id": comparison["to_plan_id"],
                "details": {
                    "changed_check_ids": [item["check_id"] for item in comparison["changes"]],
                    "added_blockers": comparison["added_blockers"],
                    "resolved_blockers": comparison["resolved_blockers"],
                },
            }
        )
    result = dict(contract_values)
    result.update(
        {
            "case_id": case["case_id"],
            "status": run_status,
            "sources": validated["sources"],
            "uncertainty": uncertainty,
            "change_record": changes,
        }
    )
    write_json(output / "result.json", result)
    print(
        json.dumps(
            {
                "status": run_status,
                "verdicts": {plan["plan_id"]: plan["verdict"] for plan in plans},
                "selected_plan_id": recommendation["selected_plan_id"],
                "output": str(output),
                "contract_placeholders": contract_missing,
            },
            ensure_ascii=False,
        )
    )
    return 0


def write_failure_result(output: Path, case_path: Path | None, error: Exception) -> None:
    """Best-effort honest partial result; never convert a failure into success."""
    try:
        output.mkdir(parents=True, exist_ok=True)
        result_path = output / "result.json"
        existing = None
        if result_path.exists():
            try:
                candidate = load_json(result_path, "existing result.json")
                if isinstance(candidate, dict):
                    existing = candidate
            except AuditError:
                existing = None
        if existing is not None:
            result = existing
            result["status"] = "partial"
            result.setdefault("uncertainty", []).append(f"finalize 校验失败：{error}")
            result.setdefault("change_record", []).append(
                {"event": "validation_failure", "timestamp": utc_now(), "details": str(error)}
            )
            write_json(result_path, result)
            return
        case_id = "unknown"
        values: dict[str, Any] = {}
        missing = []
        if case_path is not None:
            try:
                case, nodes = case_and_contract(case_path)
                case_id = case["case_id"]
                values, missing, _, _ = build_contract(nodes, {}, None)
            except AuditError:
                pass
        result = dict(values)
        result.update(
            {
                "case_id": case_id,
                "status": "partial",
                "sources": [],
                "uncertainty": [f"finalize 校验失败：{error}"]
                + [f"契约字段占位：{path}" for path in missing],
                "change_record": [
                    {"event": "validation_failure", "timestamp": utc_now(), "details": str(error)}
                ],
            }
        )
        write_json(result_path, result)
    except Exception as write_error:  # The original failure remains fatal and visible.
        print(f"ERROR: additionally could not write partial result.json: {write_error}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Versioned evidence audit with exact quote and output_contract validation."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="Write an early honest partial result.json")
    init.add_argument("--case", required=True, help="Path to case.json")
    init.add_argument("--output", required=True, help="Caller-selected output directory")
    init.set_defaults(handler=command_init)

    finalize = subparsers.add_parser("finalize", help="Validate audit and generate all deliverables")
    finalize.add_argument("--case", required=True, help="Path to case.json")
    finalize.add_argument("--audit", required=True, help="Path to Agent-completed audit.json")
    finalize.add_argument("--input-root", required=True, help="Root containing all cited source files")
    finalize.add_argument("--output", required=True, help="Caller-selected output directory")
    finalize.add_argument(
        "--checks",
        default=str(Path(__file__).resolve().parent.parent / "references" / "checks.json"),
        help="Path to checks.json (defaults to this bundle's library)",
    )
    finalize.set_defaults(handler=command_finalize)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except AuditError as exc:
        if args.command == "finalize":
            write_failure_result(Path(args.output), Path(args.case), exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        if args.command == "finalize":
            write_failure_result(Path(args.output), Path(args.case), exc)
        print(f"ERROR: file operation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
