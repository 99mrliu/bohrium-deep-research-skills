#!/usr/bin/env python3
"""Shared, dependency-free helpers for manuscript contract tools."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "manuscript-contract-plan/v1"
RESULT_KEY = "_delivery"


class ContractError(Exception):
    """A readable contract or filesystem error."""


def read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ContractError(f"cannot read {path}: {exc}") from exc


def read_utf8(path: Path) -> str:
    data = read_bytes(path)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractError(f"{path} is not valid UTF-8: {exc}") from exc
    if "\x00" in text:
        raise ContractError(f"{path} contains a NUL character")
    return text


def load_json(path: Path) -> Any:
    text = read_utf8(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ContractError(f"{path} is not valid JSON: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ContractError(f"cannot write {path}: {exc}") from exc


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def safe_output_path(output_dir: Path, relative: Any) -> Path:
    """Resolve an output-relative path without allowing escape or symlink escape."""
    if not isinstance(relative, str) or not relative.strip():
        raise ContractError("artifact path must be a non-empty string")
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ContractError(f"unsafe output-relative path: {relative!r}")
    root = output_dir.resolve()
    candidate = (output_dir / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ContractError(f"path escapes output directory: {relative!r}") from exc
    return candidate


def missing_value(value: Any) -> bool:
    return value is None or value == "" or value == "PENDING"


def bind_contract_values(contract: Any, values: Any, path: str = "") -> tuple[Any, list[str]]:
    """Recursively preserve contract keys while inserting actual compiled values."""
    if isinstance(contract, dict):
        actual = values if isinstance(values, dict) else {}
        bound: dict[str, Any] = {}
        missing: list[str] = []
        for key, specification in contract.items():
            child_path = f"{path}.{key}" if path else key
            bound[key], child_missing = bind_contract_values(
                specification, actual.get(key), child_path
            )
            missing.extend(child_missing)
        return bound, missing
    if missing_value(values):
        return "PENDING", [path]
    return values, []


def base_result(
    case_id: Any, output_contract: dict[str, Any], contract_values: Any = None
) -> tuple[dict[str, Any], list[str]]:
    """Preserve all original fields and populate them with actual delivery values."""
    if not isinstance(case_id, str) or not case_id.strip():
        raise ContractError("case.json requires a non-empty string case_id")
    if RESULT_KEY in output_contract:
        raise ContractError(f"output_contract uses reserved field {RESULT_KEY!r}")
    result, missing = bind_contract_values(output_contract, contract_values)
    result["case_id"] = case_id
    missing = [path for path in missing if path != "case_id"]
    return result, missing
