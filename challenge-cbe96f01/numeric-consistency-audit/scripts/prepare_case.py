#!/usr/bin/env python3
"""Discover, hash, extract UTF-8 text, and initialize a numeric audit.

This script deliberately does not parse PDF files or infer manuscript semantics.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_VERSION = "1.0"
TEXT_SUFFIXES = {".txt", ".text", ".md", ".csv"}
MATERIAL_SUFFIXES = TEXT_SUFFIXES | {".pdf"}
EXCLUDED_NAMES = {"case.json", "task.md", "ledger.json"}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".tmp-{os.getpid()}")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def append_log(work_dir: Path, event: str, **fields: Any) -> None:
    record = {"timestamp": utc_now(), "event": event, **fields}
    path = work_dir / "run_log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def read_log(work_dir: Path) -> list[dict[str, Any]]:
    path = work_dir / "run_log.jsonl"
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_").lower()
    return slug or "source"


def contract_default(specification: Any) -> Any:
    if isinstance(specification, dict):
        if "default" in specification:
            return copy.deepcopy(specification["default"])
        kind = specification.get("type", "null")
    elif isinstance(specification, str):
        kind = specification
    elif isinstance(specification, list):
        return []
    elif specification is None:
        return None
    else:
        kind = "null"
    return {
        "string": "",
        "array": [],
        "object": {},
        "boolean": False,
        "number": None,
        "integer": None,
        "null": None,
    }.get(kind, None)


def base_result(case: dict[str, Any], status: str) -> dict[str, Any]:
    contract = copy.deepcopy(case.get("output_contract", {}))
    if not isinstance(contract, dict):
        contract = {}
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": str(case.get("case_id", "UNKNOWN")),
        "status": status,
        "output_contract": contract,
        "findings": [],
        "sources": [],
        "uncertainties": [],
        "unchecked_items": [],
        "coverage": {},
        "change_records": [],
        "run_log": [],
        "qc": {},
        "numeric_recompute": {"check_count": 0, "passed_count": 0, "failed_count": 0, "checks": []},
        "executive_summary": "",
        "recommendations": [],
    }
    for key, specification in contract.items():
        if key not in result:
            result[key] = contract_default(specification)
    return result


def write_early_result(
    output_dir: Path,
    work_dir: Path,
    case: dict[str, Any],
    status: str,
    message: str,
    sources: list[dict[str, Any]] | None = None,
    unchecked_items: list[dict[str, Any]] | None = None,
) -> None:
    append_log(work_dir, "preparation_result", status=status, message=message)
    qc = {
        "overall_pass": False,
        "gates": [
            {
                "id": "preparation",
                "passed": False,
                "details": message,
            }
        ],
        "hard_errors": [message] if status == "blocked" else [],
        "duplicate_findings": [],
        "unverified_evidence": [],
    }
    result = base_result(case, status)
    result["sources"] = sources or []
    result["unchecked_items"] = unchecked_items or []
    result["qc"] = qc
    result["executive_summary"] = message
    result["run_log"] = read_log(work_dir)
    write_json(output_dir / "result.json", result)
    write_json(output_dir / "qc.json", qc)
    atomic_write_text(
        output_dir / "report.md",
        f"# Numeric consistency audit: {result['case_id']}\n\n"
        f"**Status:** {status}\n\n{message}\n\n"
        "No audit completeness is claimed. Resolve any preparation issue and complete the ledger/recompute workflow.\n",
    )
    atomic_write_text(
        output_dir / "run_log.jsonl",
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in result["run_log"]),
    )


def parse_extraction_mappings(values: list[str]) -> dict[str, Path]:
    mappings: dict[str, Path] = {}
    for value in values:
        if "=" not in value:
            raise ValueError(f"--extracted-text must be SOURCE_ID=PATH, got: {value}")
        source_id, raw_path = value.split("=", 1)
        source_id = source_id.strip()
        if not source_id or not raw_path.strip():
            raise ValueError(f"Invalid --extracted-text mapping: {value}")
        if source_id in mappings:
            raise ValueError(f"Duplicate extraction mapping for {source_id}")
        mappings[source_id] = Path(raw_path.strip()).expanduser()
    return mappings


def safe_input_path(input_dir: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"Material path must stay relative to input dir: {relative}")
    resolved = (input_dir / candidate).resolve()
    if input_dir.resolve() not in resolved.parents and resolved != input_dir.resolve():
        raise ValueError(f"Material path escapes input dir: {relative}")
    return resolved


def decode_text(data: bytes, label: str) -> str:
    if b"\x00" in data:
        raise ValueError(f"NUL byte indicates non-text material: {label}")
    text = data.decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def discover_materials(
    input_dir: Path,
    work_dir: Path,
    case: dict[str, Any],
    mappings: dict[str, Path],
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    expected = case.get("materials", [])
    if not isinstance(expected, list):
        raise ValueError("case.materials must be an array when present")

    selected: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    unchecked: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    for index, entry in enumerate(expected):
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            errors.append(f"case.materials[{index}] requires a path string")
            continue
        path = safe_input_path(input_dir, entry["path"])
        source_id = slugify(str(entry.get("source_id") or path.stem))
        if source_id in used_ids:
            errors.append(f"Duplicate expected source_id: {source_id}")
            continue
        used_ids.add(source_id)
        selected[str(path)] = {
            "source_id": source_id,
            "requested_path": entry["path"],
            "required": bool(entry.get("required", True)),
            "path": path,
        }

    if input_dir.exists():
        for path in sorted(input_dir.rglob("*"), key=lambda item: str(item.relative_to(input_dir))):
            if not path.is_file() or path.name in EXCLUDED_NAMES or path.suffix.lower() not in MATERIAL_SUFFIXES:
                continue
            relative_parts = path.relative_to(input_dir).parts
            if any(part.startswith(".") for part in relative_parts):
                continue
            if path.is_symlink():
                errors.append(f"Symbolic-link material is not accepted: {path}")
                continue
            resolved = path.resolve()
            if str(resolved) in selected:
                continue
            base_id = slugify(path.stem)
            source_id = base_id
            suffix = 2
            while source_id in used_ids:
                source_id = f"{base_id}_{suffix}"
                suffix += 1
            used_ids.add(source_id)
            selected[str(resolved)] = {
                "source_id": source_id,
                "requested_path": str(path.relative_to(input_dir)),
                "required": True,
                "path": resolved,
            }

    sources: list[dict[str, Any]] = []
    extracted_dir = work_dir / "extracted"
    extracted_dir.mkdir(parents=True, exist_ok=True)

    for key in sorted(selected, key=lambda item: selected[item]["requested_path"]):
        item = selected[key]
        path: Path = item["path"]
        source_id = item["source_id"]
        record: dict[str, Any] = {
            "source_id": source_id,
            "path": str(path),
            "input_relative_path": item["requested_path"],
            "required": item["required"],
            "media_type": "application/pdf" if path.suffix.lower() == ".pdf" else "text/plain",
        }
        if not path.exists() or not path.is_file():
            record.update({"sha256": None, "bytes": 0, "extraction_status": "missing", "text_path": None})
            sources.append(record)
            if item["required"]:
                errors.append(f"Required material is missing: {item['requested_path']}")
            continue

        raw = path.read_bytes()
        record.update({"sha256": sha256_bytes(raw), "bytes": len(raw)})
        extraction_path = mappings.get(source_id)
        try:
            if extraction_path is not None:
                if not extraction_path.is_absolute():
                    extraction_path = (Path.cwd() / extraction_path).resolve()
                extraction_raw = extraction_path.read_bytes()
                text = decode_text(extraction_raw, str(extraction_path))
                extraction_method = "agent_registered_utf8_text"
            elif path.suffix.lower() in TEXT_SUFFIXES:
                text = decode_text(raw, str(path))
                extraction_method = "direct_utf8_text"
            elif path.suffix.lower() == ".pdf":
                record.update({"extraction_status": "needs_extraction", "text_path": None, "text_sha256": None})
                sources.append(record)
                unchecked.append({
                    "id": f"UNCHECKED-{source_id}-TEXT",
                    "description": f"PDF {item['requested_path']} has no registered extracted text; page evidence cannot be script-verified.",
                    "source_id": source_id,
                })
                continue
            else:
                raise ValueError(f"Unsupported material type: {path.suffix}")

            text_path = extracted_dir / f"{source_id}.txt"
            atomic_write_text(text_path, text)
            record.update({
                "extraction_status": "extracted",
                "extraction_method": extraction_method,
                "text_path": str(text_path.relative_to(work_dir)),
                "text_sha256": sha256_bytes(text.encode("utf-8")),
                "text_characters": len(text),
                "text_lines": len(text.splitlines()),
            })
            if extraction_path is not None:
                record["registered_extraction_path"] = str(extraction_path)
                record["registered_extraction_sha256"] = sha256_bytes(extraction_raw)
        except (OSError, UnicodeError, ValueError) as exc:
            record.update({"extraction_status": "extraction_failed", "text_path": None, "text_sha256": None})
            errors.append(f"Cannot extract {item['requested_path']}: {exc}")
        sources.append(record)

    if not sources:
        errors.append("No PDF or supported UTF-8 text materials were discovered")
    return sources, errors, unchecked


def prepare(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir).expanduser().resolve()
    work_dir = Path(args.work_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    checkpoint_path = work_dir / "checkpoint.json"
    previous: dict[str, Any] = {}
    if checkpoint_path.exists():
        previous = read_json(checkpoint_path)
        if not args.force:
            message = "Checkpoint already exists; use --force to deliberately reinitialize preparation"
            write_early_result(output_dir, work_dir, {}, "blocked", message)
            return 2
    if args.force:
        atomic_write_text(work_dir / "run_log.jsonl", "")

    append_log(work_dir, "prepare_started", input_dir=str(input_dir), force=args.force)
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case: dict[str, Any] = {}
    if not case_path.is_file():
        message = f"Missing required case file: {case_path}"
        write_early_result(output_dir, work_dir, case, "blocked", message)
        return 2
    try:
        loaded_case = read_json(case_path)
        if not isinstance(loaded_case, dict):
            raise ValueError("case.json root must be an object")
        case = loaded_case
        if not isinstance(case.get("case_id"), str) or not case["case_id"].strip():
            raise ValueError("case.case_id must be a nonempty string")
        if not isinstance(case.get("output_contract", {}), dict):
            raise ValueError("case.output_contract must be an object")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        write_early_result(output_dir, work_dir, case, "blocked", f"Invalid case.json: {exc}")
        return 2

    if not task_path.is_file():
        message = f"Missing required task file: {task_path}"
        write_early_result(output_dir, work_dir, case, "blocked", message)
        return 2

    try:
        mappings = parse_extraction_mappings(args.extracted_text)
        sources, errors, unchecked = discover_materials(input_dir, work_dir, case, mappings)
    except (OSError, UnicodeError, ValueError) as exc:
        write_early_result(output_dir, work_dir, case, "blocked", f"Material discovery failed: {exc}")
        return 2

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case["case_id"],
        "created_at": utc_now(),
        "input_dir": str(input_dir),
        "case_sha256": sha256_file(case_path),
        "task_sha256": sha256_file(task_path),
        "sources": sources,
    }
    write_json(work_dir / "materials_manifest.json", manifest)
    append_log(work_dir, "materials_hashed", source_count=len(sources), extraction_statuses={item["source_id"]: item["extraction_status"] for item in sources})

    if errors:
        message = "; ".join(errors)
        write_early_result(output_dir, work_dir, case, "blocked", message, sources, unchecked)
        return 2

    attempt = int(previous.get("attempt", 0)) + 1 if previous else 1
    checkpoint = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case["case_id"],
        "attempt": attempt,
        "stage": "prepared",
        "status": "prepared",
        "updated_at": utc_now(),
        "completed_stages": ["prepare"],
        "fingerprints": {
            "case_sha256": manifest["case_sha256"],
            "task_sha256": manifest["task_sha256"],
            "materials_sha256": {item["source_id"]: item["sha256"] for item in sources},
            "ledger_sha256": None,
        },
    }
    write_json(work_dir / "checkpoint.json", checkpoint)

    if unchecked:
        message = "Preparation is partial: at least one material requires honest text extraction and verification"
        write_early_result(output_dir, work_dir, case, "partial", message, sources, unchecked)
        return 1

    append_log(work_dir, "prepare_completed", status="prepared", attempt=attempt, source_count=len(sources))
    write_early_result(
        output_dir, work_dir, case, "partial",
        "Preparation complete; agent ledger, recomputation, and six-facet QC are still pending",
        sources, [],
    )
    print(f"Prepared {len(sources)} material(s) for {case['case_id']}; ledger required at {work_dir / 'ledger.json'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/input", help="Directory containing case.json, task.md, and materials")
    parser.add_argument("--work-dir", default="/app/work", help="Checkpoint, extraction, manifest, ledger, and log directory")
    parser.add_argument("--output-dir", default="/app/output", help="Early/final result directory")
    parser.add_argument("--extracted-text", action="append", default=[], metavar="SOURCE_ID=PATH", help="Register agent-created UTF-8 extraction for a source; repeatable")
    parser.add_argument("--force", action="store_true", help="Deliberately start a new preparation attempt and reset its run log")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return prepare(args)
    except Exception as exc:  # Last-resort honest failure; no success is emitted.
        work_dir = Path(args.work_dir).expanduser().resolve()
        output_dir = Path(args.output_dir).expanduser().resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
        message = f"Preparation failed unexpectedly: {type(exc).__name__}: {exc}"
        write_early_result(output_dir, work_dir, {}, "blocked", message)
        print(message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
