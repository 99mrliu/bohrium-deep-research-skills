#!/usr/bin/env python3
"""Shared standard-library helpers for chart-evidence."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

SCHEMA_VERSION = "chart-evidence-result/1.0"
STATUSES = {"success", "partial", "input_error"}
READINGS = {"direct", "estimate", "inference", "not_determinable"}
DISPOSITIONS = {
    "pending",
    "observed",
    "not_visible",
    "not_reported",
    "not_applicable",
    "unreadable",
    "conflicting",
    "missing_material",
}
ELEMENT_TYPES = {
    "figure",
    "panel",
    "axis",
    "legend",
    "series",
    "data_mark",
    "error_bar",
    "significance",
    "scale_bar",
    "table",
    "table_row",
    "table_column",
    "table_cell",
    "caption",
    "caption_mentioned_figure",
    "other",
}
SOURCE_KINDS = {"case", "task", "original_figure", "original_table", "caption", "other"}


class JsonInputError(ValueError):
    """A JSON input is not strict, finite, and duplicate-key free."""


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise JsonInputError("duplicate JSON key: %r" % key)
        result[key] = value
    return result


def _no_nonfinite(token):
    raise JsonInputError("non-finite JSON number: %s" % token)


def loads_json(text, source="<memory>"):
    """Parse strict JSON text, rejecting duplicate keys and NaN/Infinity."""
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_no_nonfinite,
        )
    except (json.JSONDecodeError, JsonInputError) as exc:
        raise JsonInputError("invalid JSON in %s: %s" % (source, exc)) from exc


def load_json(path):
    """Load UTF-8 JSON, rejecting duplicate keys and NaN/Infinity."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise JsonInputError("cannot read UTF-8 JSON %s: %s" % (path, exc)) from exc
    return loads_json(text, str(path))


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"


def atomic_write_text(path, text):
    """Write text without leaving a partially written destination."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".chart-evidence-", dir=str(destination.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temporary, destination)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def write_json(path, value):
    atomic_write_text(path, json_text(value))


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def output_contract_fields(contract):
    """Return field names from schema, mapping, descriptor, or string forms."""
    fields = []
    active = set()

    def add(field):
        if isinstance(field, str) and field not in fields:
            fields.append(field)

    def walk(value):
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith(("[", "{")):
                try:
                    parsed = loads_json(stripped)
                except (ValueError, RecursionError):
                    parsed = None
                if isinstance(parsed, (list, dict)):
                    walk(parsed)
                    return
            for field in re.split(r"[\n,;]", value):
                if field.strip():
                    add(field.strip())
            return
        if isinstance(value, list):
            identity = id(value)
            if identity in active:
                return
            active.add(identity)
            try:
                for item in value:
                    if isinstance(item, str):
                        add(item)
                    elif isinstance(item, dict):
                        for key in ("name", "key", "field", "path"):
                            if isinstance(item.get(key), str):
                                add(item[key])
                                break
            finally:
                active.remove(identity)
            return
        if not isinstance(value, dict):
            return
        identity = id(value)
        if identity in active:
            return
        active.add(identity)
        try:
            if isinstance(value.get("properties"), dict):
                for key in value["properties"]:
                    add(key)
                return
            if "fields" in value:
                walk(value["fields"])
                return
            schema_words = {
                "$schema", "$id", "title", "description", "type", "required",
                "additionalProperties", "items",
            }
            declared = [key for key in value if key not in schema_words]
            if not declared and isinstance(value.get("required"), list):
                declared = value["required"]
            for key in declared:
                add(key)
        finally:
            active.remove(identity)

    try:
        walk(contract)
    except RecursionError:
        # Deeply nested non-JSON input must not crash scaffolding or validation.
        pass
    return fields


def _kind_for(relative_path):
    name = relative_path.name.lower()
    suffix = relative_path.suffix.lower()
    if name == "case.json":
        return "case"
    if name == "task.md":
        return "task"
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".tif", ".tiff"}:
        return "original_figure"
    if suffix in {".csv", ".tsv", ".tab", ".xlsx", ".xls", ".ods"}:
        return "original_table"
    if "caption" in name or suffix in {".md", ".txt"}:
        return "caption"
    return "other"


def discover_sources(input_dir):
    """Inventory every supplied file deterministically; never invent missing pixels."""
    root = Path(input_dir).resolve()
    sources = []
    files = sorted(
        (path for path in root.rglob("*") if path.is_file() and not path.is_symlink()),
        key=lambda path: path.relative_to(root).as_posix(),
    )
    figure_number = 0
    table_number = 0
    for index, path in enumerate(files, 1):
        relative = path.relative_to(root).as_posix()
        kind = _kind_for(Path(relative))
        source = {
            "source_id": "src-%04d" % index,
            "kind": kind,
            "path": relative,
            "sha256": sha256_file(path),
            "supplied": True,
        }
        if kind == "original_figure":
            figure_number += 1
            source["figure_id"] = "Figure %d" % figure_number
        if kind == "original_table":
            table_number += 1
            source["table_id"] = "Table %d" % table_number
        if kind == "caption":
            source["mentions"] = []
        sources.append(source)
    return sources


def baseline_requirements(sources):
    requirements = []
    counters = {}
    for source in sources:
        kind = source["kind"]
        if kind not in {"original_figure", "original_table", "caption"}:
            continue
        counters[kind] = counters.get(kind, 0) + 1
        requirement_id = "req-%s-%04d" % (kind, counters[kind])
        base = {
            "requirement_id": requirement_id,
            "source_ids": [source["source_id"]],
            "rationale": "Baseline supplied-material coverage; refine after reading task and source.",
        }
        if kind == "original_figure":
            base.update({"element_type": "figure", "figure_id": source["figure_id"]})
        elif kind == "original_table":
            base.update({"element_type": "table", "table_id": source["table_id"]})
        else:
            base.update({"element_type": "caption"})
        requirements.append(base)
    return requirements


def scaffold_result(case, sources):
    fields = output_contract_fields(case.get("output_contract"))
    requirements = baseline_requirements(sources)
    result = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case.get("case_id"),
        "status": "partial",
        "status_reason": "Scaffold only: supplied materials and required work have not yet been reviewed.",
        "output_contract": case.get("output_contract"),
        "required_elements": requirements,
        "element_dispositions": [
            {
                "requirement_id": requirement["requirement_id"],
                "disposition": "pending",
                "source_ids": requirement["source_ids"],
                "details": "Awaiting source inspection.",
                "observation_ids": [],
            }
            for requirement in requirements
        ],
        "sources": sources,
        "observations": [],
        "claims": [],
        "uncertainties": [],
        "conflicts": [],
        "gaps": [],
        "pending_work": [
            {
                "task_id": "pending-source-review",
                "description": "Read task.md, the one supplied figure, every supplied table, and captions; expand the element inventory and bind all claims to evidence.",
                "related_requirement_ids": [item["requirement_id"] for item in requirements],
            }
        ],
        "input_errors": [],
        "change_records": [
            {
                "record_id": "change-0001",
                "sequence": 1,
                "action": "scaffold",
                "details": "Created an honest partial result from strict JSON input and supplied-file inventory.",
            }
        ],
    }
    for field in fields:
        if field not in result:
            result[field] = None
    return result
