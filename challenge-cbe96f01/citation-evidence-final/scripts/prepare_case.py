#!/usr/bin/env python3
"""Discover case materials, snapshot them, extract text, and initialize outputs.

This script performs mechanical preparation only. It does not decide whether a
source supports a claim and does not perform semantic entailment.
"""

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl",
    ".html", ".htm", ".xml", ".tex", ".rst",
}
REQUIRED_RESULT_FIELDS = (
    "sources", "uncertainties", "change_records", "findings",
)


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(str(temporary), str(path))


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_id(value, fallback):
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "")).strip("._")
    return cleaned or fallback


def is_within(path, directory):
    try:
        Path(path).resolve().relative_to(Path(directory).resolve())
        return True
    except ValueError:
        return False


def append_log(work, output, event, **details):
    record = {"timestamp": utc_now(), "event": event, **details}
    for directory in (work, output):
        log_path = Path(directory) / "run_log.jsonl"
        with log_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def base_result(case_id, contract):
    result = {
        "case_id": case_id,
        "status": "blocked",
        "output_contract": copy.deepcopy(contract),
        "sources": [],
        "uncertainties": [],
        "change_records": [],
        "findings": [],
        "coverage": {},
        "unchecked_items": [],
        "materials": [],
        "input_files": {},
        "graph_path": "graph.json",
        "validation": {"status": "not_run"},
    }
    for key, specification in contract.items():
        if key not in result:
            result[key] = contract_default(key, specification)
    return result


def contract_default(key, specification):
    if isinstance(specification, dict) and "default" in specification:
        return copy.deepcopy(specification["default"])
    value_type = specification.get("type") if isinstance(specification, dict) else specification
    if value_type == "array":
        return []
    if value_type == "object":
        return {}
    if value_type == "boolean":
        return False
    if value_type in {"string", "number", "integer"}:
        return None
    lowered = key.lower()
    if any(token in lowered for token in ("findings", "sources", "records", "uncertaint", "assessments", "recommendations", "notes")):
        return []
    if any(token in lowered for token in ("summary", "counts", "metadata", "audit")):
        return {}
    return None


def add_uncertainty(result, uncertainty_id, description, affected_ids=None, severity="major"):
    result["uncertainties"].append({
        "uncertainty_id": uncertainty_id,
        "description": description,
        "affected_ids": affected_ids or [],
        "severity": severity,
        "status": "open",
    })


def save_early(result, work, output, event, **details):
    write_json(Path(output) / "result.json", result)
    append_log(work, output, event, **details)


def discover_files(input_dir, work, output):
    discovered = []
    skipped_symlinks = []
    for root, directories, filenames in os.walk(str(input_dir), followlinks=False):
        root_path = Path(root)
        kept_directories = []
        for name in sorted(directories):
            candidate = root_path / name
            if candidate.is_symlink():
                skipped_symlinks.append(str(candidate))
                continue
            if is_within(candidate, work) or is_within(candidate, output):
                continue
            kept_directories.append(name)
        directories[:] = kept_directories
        for name in sorted(filenames):
            path = root_path / name
            if path.is_symlink():
                skipped_symlinks.append(str(path))
                continue
            if path.name in {"case.json", "task.md", "graph.json", "result.json", "result_overrides.json"} and path.parent == input_dir:
                continue
            if path.suffix.lower() in TEXT_SUFFIXES or path.suffix.lower() == ".pdf":
                discovered.append(path)
    return sorted(discovered, key=lambda item: str(item.relative_to(input_dir))), skipped_symlinks


def extract_text(source, destination):
    suffix = source.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        try:
            with source.open("r", encoding="utf-8") as handle:
                text = handle.read()
        except (UnicodeDecodeError, OSError) as exc:
            return "unavailable", None, str(exc)
        destination.write_text(text, encoding="utf-8", newline="\n")
        return "available", destination, None
    if suffix == ".pdf":
        executable = shutil.which("pdftotext")
        if not executable:
            return "unavailable", None, "pdftotext is not installed; PDF full text was not extracted."
        try:
            completed = subprocess.run(
                [executable, "-layout", "-enc", "UTF-8", str(source), str(destination)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return "unavailable", None, str(exc)
        if completed.returncode != 0 or not destination.exists() or destination.stat().st_size == 0:
            return "unavailable", None, completed.stderr.strip() or "pdftotext returned no text."
        return "available", destination, None
    return "unavailable", None, "Unsupported material type."


def initialize_graph(case_id, synthetic, sources):
    return {
        "schema_version": "1.0",
        "case_id": case_id,
        "synthetic": bool(synthetic),
        "semantic_method": "Agent-authored after reading the actual materials; no automated entailment is claimed.",
        "claims": [],
        "sources": copy.deepcopy(sources),
        "evidence": [],
        "assessments": [],
        "facet_reviews": [],
        "argument_links": [],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", help="Input directory containing case.json, task.md, and materials.")
    parser.add_argument("--work", default="/app/work", help="Intermediate directory.")
    parser.add_argument("--output", default="/app/output", help="Final output directory.")
    args = parser.parse_args(argv)

    input_dir = Path(args.input).expanduser().resolve()
    work = Path(args.work).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    (work / "snapshots").mkdir(exist_ok=True)
    (work / "extracted").mkdir(exist_ok=True)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    if not case_path.is_file():
        result = base_result("unknown", {})
        result["change_records"].append({
            "timestamp": utc_now(), "actor": "prepare_case.py",
            "change": "Initialized a blocked result because case.json is missing.",
        })
        add_uncertainty(result, "U-CASE-MISSING", "case.json is missing.", severity="critical")
        save_early(result, work, output, "prepare_blocked", reason="missing_case_json")
        return 2

    try:
        case = read_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json must contain a JSON object.")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = base_result("unknown", {})
        result["change_records"].append({
            "timestamp": utc_now(), "actor": "prepare_case.py",
            "change": "Initialized a blocked result because case.json could not be parsed.",
        })
        add_uncertainty(result, "U-CASE-INVALID", str(exc), severity="critical")
        save_early(result, work, output, "prepare_blocked", reason="invalid_case_json")
        return 2

    case_id = str(case.get("case_id") or "unknown")
    contract = case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}
    result = base_result(case_id, contract)
    result["change_records"].append({
        "timestamp": utc_now(), "actor": "prepare_case.py",
        "change": "Discovered and snapshotted materials; initialized result and graph without semantic judgments.",
    })
    result["input_files"] = {
        "case_json": {"path": str(case_path), "sha256": sha256_file(case_path)},
        "task_md": {
            "path": str(task_path),
            "sha256": sha256_file(task_path) if task_path.is_file() else None,
            "present": task_path.is_file(),
        },
    }
    save_early(result, work, output, "prepare_started", case_id=case_id)

    if not task_path.is_file():
        add_uncertainty(result, "U-TASK-MISSING", "task.md is missing.", severity="critical")
    if not contract:
        add_uncertainty(result, "U-CONTRACT-MISSING", "case.output_contract is missing or is not an object.", severity="critical")

    declared_materials = case.get("materials") if isinstance(case.get("materials"), list) else []
    declared_by_path = {}
    for index, material in enumerate(declared_materials):
        if isinstance(material, dict) and material.get("path"):
            declared_by_path[str(material["path"]).replace(os.sep, "/")] = (index, material)

    files, skipped_symlinks = discover_files(input_dir, work, output)
    for skipped in skipped_symlinks:
        add_uncertainty(result, "U-SYMLINK-" + str(len(result["uncertainties"]) + 1), "Skipped symbolic link: " + skipped, severity="major")

    materials = []
    used_ids = set()
    handled_declarations = set()
    for index, path in enumerate(files, start=1):
        relative = str(path.relative_to(input_dir)).replace(os.sep, "/")
        declaration_index, declaration = declared_by_path.get(relative, (None, {}))
        if declaration_index is not None:
            handled_declarations.add(declaration_index)
        material_id = safe_id(declaration.get("material_id"), "M{:03d}".format(index))
        if material_id in used_ids:
            material_id = "{}_{:03d}".format(material_id, index)
        used_ids.add(material_id)
        suffix = path.suffix.lower()
        snapshot_path = work / "snapshots" / (material_id + suffix)
        extracted_path = work / "extracted" / (material_id + ".txt")
        record = {
            "material_id": material_id,
            "path": relative,
            "role": declaration.get("role", "unspecified"),
            "source_id": declaration.get("source_id"),
            "original_sha256": sha256_file(path),
            "snapshot": {
                "path": str(snapshot_path.relative_to(work)).replace(os.sep, "/"),
                "sha256": None,
            },
            "extraction_status": "pending",
            "extracted_text_path": None,
            "extraction_error": None,
        }
        try:
            shutil.copy2(str(path), str(snapshot_path))
            record["snapshot"]["sha256"] = sha256_file(snapshot_path)
            if record["snapshot"]["sha256"] != record["original_sha256"]:
                raise OSError("Snapshot SHA256 differs from the original.")
            status, extracted, error = extract_text(snapshot_path, extracted_path)
            record["extraction_status"] = status
            record["extracted_text_path"] = str(extracted.relative_to(work)).replace(os.sep, "/") if extracted else None
            record["extraction_error"] = error
        except OSError as exc:
            record["extraction_status"] = "unavailable"
            record["extraction_error"] = str(exc)
        materials.append(record)
        if record["extraction_status"] != "available":
            add_uncertainty(
                result,
                "U-EXTRACT-" + material_id,
                "Full text unavailable for {}: {}".format(relative, record["extraction_error"]),
                [material_id] + ([record["source_id"]] if record.get("source_id") else []),
            )

    for index, declaration in enumerate(declared_materials):
        if not isinstance(declaration, dict) or index in handled_declarations:
            continue
        material_id = safe_id(declaration.get("material_id"), "MISSING{:03d}".format(index + 1))
        materials.append({
            "material_id": material_id,
            "path": declaration.get("path"),
            "role": declaration.get("role", "unspecified"),
            "source_id": declaration.get("source_id"),
            "original_sha256": None,
            "snapshot": None,
            "extraction_status": "missing",
            "extracted_text_path": None,
            "extraction_error": "Declared material was not found.",
        })
        add_uncertainty(result, "U-MATERIAL-" + material_id, "Declared material is missing: " + str(declaration.get("path")), [material_id], severity="critical")

    result["materials"] = materials
    material_by_source = {
        material.get("source_id"): material
        for material in materials if material.get("source_id")
    }
    declared_sources = case.get("sources") if isinstance(case.get("sources"), list) else []
    sources = []
    seen_source_ids = set()
    for index, declaration in enumerate(declared_sources, start=1):
        if not isinstance(declaration, dict):
            continue
        source_id = safe_id(declaration.get("source_id"), "S{:03d}".format(index))
        if source_id in seen_source_ids:
            continue
        seen_source_ids.add(source_id)
        source = copy.deepcopy(declaration)
        source["source_id"] = source_id
        material = material_by_source.get(source_id)
        if material is None and declaration.get("path"):
            source_path = str(declaration["path"]).replace(os.sep, "/")
            material = next((item for item in materials if item.get("path") == source_path), None)
        has_snapshot = bool(material and material.get("snapshot") and material["snapshot"].get("sha256"))
        source["existence_status"] = "verified" if has_snapshot else "not_found"
        source["material_id"] = material.get("material_id") if material else None
        source["identity_version_status"] = declaration.get("identity_version_status", "pending_review")
        source["version_or_retraction_status"] = declaration.get("version_or_retraction_status", "unknown")
        source["full_text_status"] = (
            declaration.get("full_text_status", "available")
            if material and material.get("extraction_status") == "available"
            else "unavailable"
        )
        source["snapshot"] = copy.deepcopy(material.get("snapshot")) if material else None
        source["extracted_text_path"] = material.get("extracted_text_path") if material else None
        source["retrieval_date"] = declaration.get("retrieval_date")
        source["url"] = declaration.get("url")
        source["snapshot_ingested_at"] = utc_now() if has_snapshot else None
        if not source.get("retrieval_date"):
            add_uncertainty(result, "U-RETRIEVAL-" + source_id, "Source retrieval_date is missing.", [source_id])
        if not source.get("url") and not source.get("local_identifier"):
            add_uncertainty(result, "U-URL-" + source_id, "Source URL and local_identifier are both missing.", [source_id])
        sources.append(source)

    for material in materials:
        source_id = material.get("source_id")
        if source_id and source_id not in seen_source_ids:
            source = {
                "source_id": source_id,
                "material_id": material.get("material_id"),
                "title": None,
                "url": None,
                "local_identifier": material.get("path"),
                "retrieval_date": None,
                "existence_status": "verified" if material.get("snapshot") else "not_found",
                "identity_version_status": "pending_review",
                "version_or_retraction_status": "unknown",
                "full_text_status": "available" if material.get("extraction_status") == "available" else "unavailable",
                "snapshot": copy.deepcopy(material.get("snapshot")),
                "extracted_text_path": material.get("extracted_text_path"),
                "snapshot_ingested_at": utc_now(),
            }
            sources.append(source)
            seen_source_ids.add(source_id)
            add_uncertainty(result, "U-SOURCE-DECL-" + source_id, "Source metadata were inferred only from a material declaration; URL and retrieval date require review.", [source_id])

    result["sources"] = sources
    graph = initialize_graph(case_id, case.get("synthetic", False), sources)
    write_json(work / "graph.json", graph)

    has_manuscript = any(
        item.get("role") == "manuscript" and item.get("extraction_status") == "available"
        for item in materials
    )
    result["status"] = "partial" if has_manuscript else "blocked"
    if not has_manuscript:
        add_uncertainty(result, "U-MANUSCRIPT", "No readable manuscript text is available.", severity="critical")
    write_json(output / "result.json", result)
    append_log(
        work, output, "prepare_finished", case_id=case_id,
        status=result["status"], material_count=len(materials), source_count=len(sources),
    )
    return 0 if result["status"] == "partial" else 2


if __name__ == "__main__":
    sys.exit(main())
