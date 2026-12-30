#!/usr/bin/env python3
"""Shared stdlib-only contract and provenance helpers."""
from __future__ import annotations

import hashlib
from html.entities import html5
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET

STATUS_FALLBACKS = {
    "success": ["success", "completed", "complete", "ok", "成功"],
    "partial": ["partial", "partially_completed", "部分完成"],
    "insufficient_evidence": ["insufficient_evidence", "insufficient", "无法判断"],
    "failed": ["failed", "error", "失败"],
}
PATH_KEYS = ("path", "file", "file_path", "filepath", "relative_path", "uri")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def forbidden_xml_declarations(path: Path) -> bool:
    """Reject entity declarations; external JATS DOCTYPE is safe for ElementTree.

    ElementTree does not fetch the external DTD. Internal/external ENTITY
    declarations are still rejected across the whole file to avoid expansion.
    """
    declaration = re.compile(br"<!ENTITY", re.I)
    overlap = b""
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            if declaration.search(overlap + block):
                return True
            overlap = block[-32:]
    return False


def _expand_named_xml_entities(text: str) -> str:
    """Resolve standard HTML/MathML names without fetching a DTD or custom entities."""
    protected = re.compile(r"(<!--.*?-->|<!\[CDATA\[.*?\]\]>)", re.S)
    named = re.compile(r"&([A-Za-z][A-Za-z0-9]+);")
    xml_predefined = {"amp", "lt", "gt", "quot", "apos"}

    def expand(segment: str) -> str:
        def replace(match: re.Match) -> str:
            name = match.group(1)
            if name in xml_predefined:
                return match.group(0)
            return html5.get(name + ";", match.group(0))

        return named.sub(replace, segment)

    pieces = []
    position = 0
    for match in protected.finditer(text):
        pieces.append(expand(text[position:match.start()]))
        pieces.append(match.group(0))
        position = match.end()
    pieces.append(expand(text[position:]))
    return "".join(pieces)


def parse_xml(path: Path) -> ET.Element:
    """Parse local XML safely, with a fallback for DTD-defined standard names.

    ElementTree does not fetch external JATS DTDs. If that leaves names such as
    &alpha; or &nbsp; undefined, resolve only the standard library's fixed
    HTML/MathML entity table. Unknown names and all ENTITY declarations still
    fail closed; original file bytes remain the provenance/hash evidence.
    """
    if forbidden_xml_declarations(path):
        raise ET.ParseError("ENTITY declarations are not accepted; external DOCTYPE is allowed")
    try:
        return ET.parse(str(path)).getroot()
    except ET.ParseError as original:
        if "undefined entity" not in str(original):
            raise
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeError:
            raise original
        expanded = _expand_named_xml_entities(text)
        if expanded == text:
            raise
        return ET.fromstring(expanded)


def looks_like_xml(path: Path) -> bool:
    """Content sniffing must not turn ordinary prose such as ``a < b`` into XML."""
    with path.open("rb") as handle:
        prefix = handle.read(65536).lstrip(b"\xef\xbb\xbf \t\r\n")
    if not prefix.startswith(b"<"):
        return False
    if prefix.startswith((b"<?xml", b"<!--", b"<!DOCTYPE")):
        return True
    return re.match(br"<[A-Za-z_][A-Za-z0-9_.:-]*(?:\s|/?>)", prefix) is not None


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(str(temporary), str(path))


def _schema_parts(contract: Dict[str, Any]) -> Tuple[List[str], Dict[str, Any]]:
    required = contract.get("required_fields", contract.get("required", []))
    if isinstance(required, dict):
        required = list(required)
    if not isinstance(required, list):
        required = []
    properties = contract.get("properties", {})
    if not isinstance(properties, dict):
        properties = {}
    schema = contract.get("schema")
    if isinstance(schema, dict):
        if not required:
            candidate = schema.get("required", [])
            if isinstance(candidate, list):
                required = candidate
        nested = schema.get("properties")
        if isinstance(nested, dict):
            properties = {**nested, **properties}
    return [str(item) for item in required], properties


def required_fields(case: Dict[str, Any]) -> Tuple[List[str], Dict[str, Any]]:
    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        contract = {}
    required, properties = _schema_parts(contract)
    for key in ("case_id", "status", "sources", "uncertainties", "change_records"):
        if key not in required:
            required.append(key)
    return required, properties


def _find_status_enum(value: Any) -> List[str]:
    if isinstance(value, dict):
        for key in ("status_enum", "status_values"):
            candidate = value.get(key)
            if isinstance(candidate, list) and all(isinstance(x, str) for x in candidate):
                return candidate
        for key in ("status", "run_status"):
            candidate = value.get(key)
            if isinstance(candidate, dict) and isinstance(candidate.get("enum"), list):
                return [str(x) for x in candidate["enum"]]
        for key in ("properties", "schema", "output_contract"):
            if key in value:
                found = _find_status_enum(value[key])
                if found:
                    return found
    return []


def status_enum(case: Dict[str, Any], properties: Dict[str, Any]) -> List[str]:
    found = _find_status_enum(case.get("output_contract", {}))
    if found:
        return found
    status = properties.get("status")
    if isinstance(status, dict) and isinstance(status.get("enum"), list):
        return [str(x) for x in status["enum"]]
    return list(STATUS_FALLBACKS)


def choose_status(requested: str, allowed: Iterable[str]) -> str:
    values = list(allowed)
    if requested in values:
        return requested
    for candidate in STATUS_FALLBACKS.get(requested, []):
        if candidate in values:
            return candidate
    if requested in {"insufficient_evidence", "failed"}:
        return choose_status("partial", values)
    if requested == "partial" and "failed" in values:
        return "failed"
    if requested == "success" and "partial" in values:
        return "partial"
    return values[0] if values else requested


def placeholder_for(field: str, schema: Dict[str, Any]) -> Any:
    if field == "status" or field == "run_status":
        return "partial"
    kind = schema.get("type") if isinstance(schema, dict) else None
    if kind == "array" or field in {"sources", "uncertainties", "change_records"}:
        return []
    if kind == "object":
        return {}
    if kind == "boolean":
        return False
    if kind in {"number", "integer"}:
        return None
    return ""


def resolve_declared_path(input_dir: Path, raw: str) -> Optional[Path]:
    if not raw or raw.startswith(("http://", "https://", "data:")):
        return None
    # URIs in XML attributes are not local files; file:// is intentionally unsupported.
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = input_dir / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return resolved if resolved.is_file() else None


def declared_artifacts(case: Dict[str, Any], input_dir: Path) -> List[Dict[str, Any]]:
    """Resolve only paths explicitly declared by case.artifacts/materials; never name-guess."""
    declared: List[Tuple[str, str]] = []

    def visit(value: Any, context: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in PATH_KEYS and isinstance(item, str):
                    declared.append((item, context))
                elif isinstance(item, (dict, list)):
                    visit(item, context + "/" + str(key))
                elif isinstance(item, str) and key in {"artifacts", "materials", "files"}:
                    declared.append((item, context + "/" + str(key)))
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    declared.append((item, context))
                else:
                    visit(item, context)

    for key in ("artifacts", "materials"):
        if key in case:
            visit(case[key], key)
    records: List[Dict[str, Any]] = []
    seen = set()
    for raw, context in declared:
        actual = resolve_declared_path(input_dir, raw)
        key = (raw, str(actual) if actual else "")
        if key in seen:
            continue
        seen.add(key)
        record: Dict[str, Any] = {
            "declared_path": raw,
            "declaration_context": context,
            "actual_path": str(actual) if actual else None,
            "exists": actual is not None,
        }
        if actual:
            record["sha256"] = sha256_file(actual)
            record["bytes"] = actual.stat().st_size
            # Submission resources cannot use .xml, but runtime publisher XML
            # may have any suffix (including the safe .xml.txt fixture name).
            # Detect markup by content, never by filename alone.
            if looks_like_xml(actual):
                try:
                    root = parse_xml(actual)
                    maths = [node for node in root.iter() if local_name(node.tag) == "math"]
                    record["xml"] = {
                        "root": local_name(root.tag),
                        "math_count": len(maths),
                        "parse_error": None,
                        "detection": "content_or_declared_xml",
                    }
                except (ET.ParseError, OSError) as exc:
                    record["xml"] = {"root": None, "math_count": 0, "parse_error": str(exc)}
            else:
                record["xml"] = {"root": None, "math_count": 0, "parse_error": None,
                                 "detection": "not_xml_content"}
        records.append(record)
    return records


def source_records(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    sources = []
    for item in manifest.get("artifacts", []):
        if item.get("exists"):
            sources.append({
                "declared_path": item.get("declared_path"),
                "actual_path": item.get("actual_path"),
                "sha256": item.get("sha256"),
                "bytes": item.get("bytes"),
            })
    task_path = manifest.get("task", {}).get("actual_path")
    if task_path:
        sources.append({
            "declared_path": "task.md",
            "actual_path": task_path,
            "sha256": manifest.get("task", {}).get("sha256"),
        })
    return sources


def update_early_result(manifest_path: Path, updates: Dict[str, Any], change: Dict[str, Any]) -> None:
    manifest = read_json(manifest_path)
    result_path = Path(manifest["result_path"])
    result = read_json(result_path)
    result.update(updates)
    result.setdefault("change_records", []).append(change)
    write_json(result_path, result)


def resolve_locator_artifact(manifest: Dict[str, Any], raw: str) -> Optional[Dict[str, Any]]:
    for item in manifest.get("artifacts", []):
        if raw in {item.get("declared_path"), item.get("actual_path")}:
            return item
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = Path(manifest["input_dir"]) / candidate
    try:
        resolved = str(candidate.resolve(strict=True))
    except (OSError, RuntimeError):
        return None
    for item in manifest.get("artifacts", []):
        if item.get("actual_path") == resolved:
            return item
    return None
