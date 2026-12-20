#!/usr/bin/env python3
"""Shared, deterministic helpers for slide-render-engineering."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def find_tool(names: list[str], extra: list[Path] | None = None) -> str | None:
    """Discover a tool without installing it or assuming one machine layout."""
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    candidates = extra or []
    if sys.platform == "darwin":
        candidates += [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")]
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
            if base and "soffice" in names:
                candidates.append(Path(base) / "LibreOffice/program/soffice.exe")
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def office_tool() -> str | None:
    return find_tool(["soffice", "libreoffice"])


def pdftoppm_tool() -> str | None:
    return find_tool(["pdftoppm"])


def run_command(argv: list[str], timeout: int = 180) -> dict[str, Any]:
    try:
        completed = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
        return {
            "command": argv,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-12000:],
            "stderr": completed.stderr[-12000:],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": argv, "returncode": 127, "stdout": "", "stderr": str(exc)}


def output_fields(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize string/object/list/map output_contract.fields declarations."""
    contract = case.get("output_contract", {})
    fields = contract.get("fields", []) if isinstance(contract, dict) else []
    normalized: list[dict[str, Any]] = []
    if isinstance(fields, dict):
        for name, declaration in fields.items():
            if isinstance(declaration, dict):
                item = dict(declaration)
                item.setdefault("name", name)
            else:
                item = {"name": name, "type": declaration if declaration in {"string", "object", "array", "number", "boolean"} else "string", "description": str(declaration)}
            normalized.append(item)
    elif isinstance(fields, list):
        for declaration in fields:
            if isinstance(declaration, str):
                normalized.append({"name": declaration, "type": "string"})
            elif isinstance(declaration, dict):
                item = dict(declaration)
                name = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if name:
                    item["name"] = str(name)
                    normalized.append(item)
    return normalized


def empty_for_type(kind: Any) -> Any:
    kind = str(kind or "string").lower()
    if kind in {"array", "list"}:
        return []
    if kind in {"object", "map", "dict"}:
        return {}
    if kind in {"number", "integer", "float", "boolean", "bool", "null"}:
        return None
    return "Not yet produced."


def initial_result(case: dict[str, Any], case_id: str, message: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "case_id": case_id,
        "status": "partial",
        "summary": message,
        "artifacts": [],
        "evidence_map": {},
        "sources": [],
        "uncertainty": [message],
        "change_log": [{"event": "early_result", "detail": message}],
    }
    for field in output_fields(case):
        name = field["name"]
        if name not in result:
            result[name] = empty_for_type(field.get("type"))
    return result


def artifact(path: Path, output: Path, kind: str) -> dict[str, Any]:
    return {"path": rel(path, output), "kind": kind, "sha256": sha256(path), "bytes": path.stat().st_size}


def unique_artifacts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result = []
    for item in items:
        path = item.get("path", "")
        if path and path not in seen:
            seen.add(path)
            result.append(item)
    return result


def fill_dynamic_fields(result: dict[str, Any], case: dict[str, Any], values: dict[str, Any]) -> None:
    """Populate declared fields without overwriting reserved keys or declared JSON types."""
    reserved = {"case_id", "status", "summary", "artifacts", "evidence_map", "sources", "uncertainty", "change_log"}
    for field in output_fields(case):
        name = field["name"]
        if name in reserved:
            continue
        lowered = name.lower()
        value = values.get(name)
        semantic = "exact"
        if value is None:
            if any(token in lowered for token in ("pptx", "presentation", "deck", "演示")):
                value, semantic = values.get("pptx"), "pptx"
            elif any(token in lowered for token in ("evidence", "citation", "source_map", "证据")):
                value, semantic = result.get("evidence_map"), "evidence"
            elif any(token in lowered for token in ("render", "audit", "version", "渲染")):
                value, semantic = values.get("render_record"), "render"
            elif any(token in lowered for token in ("preview", "png", "contact", "预览")):
                value, semantic = values.get("previews"), "previews"
            elif "pdf" in lowered:
                value, semantic = values.get("pdf"), "pdf"
        if value is not None:
            kind = str(field.get("type") or "string").lower()
            compatible = True
            if kind in {"array", "list"}:
                value = list(value) if isinstance(value, (list, tuple)) else [value]
            elif kind in {"object", "map", "dict"}:
                if isinstance(value, dict):
                    pass
                elif isinstance(value, (list, tuple)):
                    value = {"items": list(value)}
                elif isinstance(value, str) and semantic in {"pptx", "pdf"}:
                    value = {"path": value}
                else:
                    compatible = False
            elif kind in {"number", "integer", "float"}:
                compatible = isinstance(value, (int, float)) and not isinstance(value, bool)
            elif kind in {"boolean", "bool"}:
                compatible = isinstance(value, bool)
            elif not isinstance(value, str):
                if semantic == "render" and isinstance(values.get("status"), str):
                    value = values["status"]
                else:
                    compatible = False
            if compatible:
                result[name] = value
            else:
                result.setdefault("uncertainty", []).append(f"Contract field {name!r} has no type-compatible measured value; its placeholder is retained.")
        elif result.get(name) == "Not yet produced.":
            result[name] = "Not produced; see status, summary, and uncertainty."
