#!/usr/bin/env python3
"""Independently verify ingest identities, locators, library coverage and result contract."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".verify-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError(f"{path.name} line {line_number} is not an object")
                rows.append(value)
    return rows


def collect_contract(contract: object) -> list[dict]:
    fields = []
    descriptors = {"description", "type", "title", "required", "default", "example", "examples"}
    containers = {"fields", "properties", "items", "output", "outputs"}

    def add(name, path, descriptor):
        if name and not any(x["name"] == name and x["contract_path"] == ".".join(path) for x in fields):
            fields.append({"name": name, "contract_path": ".".join(path), "descriptor": descriptor})

    def walk(node, path, root=False, field_map=True):
        if isinstance(node, dict):
            if root and any(key in containers for key in node) and any(key in descriptors for key in node):
                field_map = False
            for key, value in node.items():
                key = str(key)
                if key in descriptors and not field_map:
                    continue
                if key in containers:
                    walk(value, path + [key], field_map=True)
                    continue
                if key == "name" and path and isinstance(value, str):
                    continue
                add(key, path + [key], value)
                if isinstance(value, (dict, list)):
                    walk(value, path + [key], field_map=False)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, str):
                    add(value, path + [str(index)], None)
                elif isinstance(value, dict) and isinstance(value.get("name"), str):
                    name = value["name"]
                    add(name, path + [str(index), name], value)
                    for container in containers:
                        if container in value:
                            walk(value[container], path + [str(index), name, container], field_map=True)
                else:
                    walk(value, path + [str(index)], field_map=field_map)
        elif isinstance(node, str) and root:
            add(node, [node], None)
    walk(contract, [], True)
    return fields


def decode_text(path: Path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def resolve_json_pointer(document, pointer: str):
    if pointer in ("", "#"):
        return document
    if pointer.startswith("#"):
        pointer = pointer[1:]
    if not pointer.startswith("/"):
        raise ValueError(f"Not a JSON pointer: {pointer}")
    current = document
    for raw_token in pointer[1:].split("/"):
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(token)]
        elif isinstance(current, dict):
            current = current[token]
        else:
            raise ValueError(f"Cannot descend JSON pointer at {token}")
    return current


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify an evidence-bound ingest output independently.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root, output = args.input, args.output
    checks = []

    def check(name: str, passed: bool, details: object) -> None:
        checks.append({"name": name, "status": "passed" if passed else "failed", "details": details})

    try:
        catalog = load_jsonl(output / "catalog.jsonl")
        ledger = load_jsonl(output / "metadata_ledger.jsonl")
        search_index = load_jsonl(output / "search_index.jsonl")
        relations = load_json(output / "relations.json")
        result = load_json(output / "result.json")
        case_data = load_json(root / "case.json")
        issue_document = load_json(output / "issues.json")
        issues = issue_document.get("issues", []) if isinstance(issue_document, dict) else []
    except Exception as exc:
        audit = {"generated_at": now_utc(), "status": "failed", "verifier": "verify.py",
                 "checks": [{"name": "load_artifacts", "status": "failed", "details": str(exc)}]}
        atomic_text(output / "audit.json", json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 2

    source_errors = []
    paths = [entry.get("source_path") for entry in catalog]
    if len(paths) != len(set(paths)):
        source_errors.append("catalog source_path values are not unique")
    by_path = {entry.get("source_path"): entry for entry in catalog}
    for entry in catalog:
        rel = entry.get("source_path")
        if entry.get("entry_type") != "file" or not entry.get("sha256"):
            continue
        try:
            candidate = Path(rel)
            if candidate.is_absolute() or ".." in candidate.parts:
                raise ValueError("unsafe source path")
            source = root / candidate
            if source.is_symlink() or not source.is_file():
                raise OSError("source is not a regular non-symlink file")
            actual = sha256_file(source)
            if actual != entry.get("sha256"):
                raise ValueError(f"SHA-256 mismatch: expected {entry.get('sha256')}, got {actual}")
            if source.stat().st_size != entry.get("size"):
                raise ValueError("source size differs from catalog")
        except Exception as exc:
            source_errors.append({"source_path": rel, "error": str(exc)})
    check("source_hashes", not source_errors, {"checked": sum(1 for x in catalog if x.get("sha256")), "errors": source_errors})

    library_errors = []
    expected_objects = {}
    for entry in catalog:
        library_path = entry.get("library_path")
        if not library_path:
            continue
        content_id = entry.get("content_id")
        if library_path in expected_objects and expected_objects[library_path] != content_id:
            library_errors.append({"library_path": library_path, "error": "multiple content IDs claim one object"})
        expected_objects[library_path] = content_id
    for library_path, content_id in sorted(expected_objects.items()):
        try:
            relative = Path(library_path)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("unsafe library path")
            target = output / relative
            if target.is_symlink() or not target.is_file():
                raise OSError("library object is missing or not a regular non-symlink file")
            actual = sha256_file(target)
            if actual != content_id:
                raise ValueError(f"library SHA-256 mismatch: expected {content_id}, got {actual}")
        except Exception as exc:
            library_errors.append({"library_path": library_path, "error": str(exc)})
    actual_objects = set()
    library_root = output / "library"
    if library_root.exists():
        for directory, dirnames, filenames in os.walk(library_root, followlinks=False):
            for name in dirnames:
                path = Path(directory) / name
                if path.is_symlink():
                    actual_objects.add(path.relative_to(output).as_posix())
            for name in filenames:
                path = Path(directory) / name
                actual_objects.add(path.relative_to(output).as_posix())
    missing = sorted(set(expected_objects) - actual_objects)
    unexpected = sorted(actual_objects - set(expected_objects))
    if missing or unexpected:
        library_errors.append({"missing_objects": missing, "unexpected_objects": unexpected})
    alias_errors = []
    for entry in catalog:
        if entry.get("copy_status") == "exact_alias":
            canonical = by_path.get(entry.get("alias_of"))
            if not canonical or canonical.get("content_id") != entry.get("content_id"):
                alias_errors.append({"source_path": entry.get("source_path"), "error": "alias_of is missing or has different content"})
            if entry.get("library_path") != (canonical or {}).get("library_path"):
                alias_errors.append({"source_path": entry.get("source_path"), "error": "alias does not reference canonical library object"})
    library_errors.extend(alias_errors)
    check("catalog_library_bijection", not library_errors,
          {"canonical_objects": len(expected_objects), "disk_objects": len(actual_objects), "errors": library_errors})

    metadata_errors = []
    csv_cache = {}
    json_cache = {}
    for entry in ledger:
        source_rel = entry.get("source_path")
        locator = entry.get("locator", "")
        try:
            if entry.get("target_path") not in by_path:
                raise ValueError("metadata target_path is absent from catalog")
            if source_rel not in by_path:
                raise ValueError("metadata source_path is absent from catalog")
            source = root / source_rel
            if locator.startswith("#row="):
                row_part, column = locator[1:].split("&column=", 1)
                row_number = int(row_part.split("=", 1)[1])
                if source_rel not in csv_cache:
                    text = decode_text(source)
                    delimiter = "\t" if source.suffix.lower() == ".tsv" else ","
                    csv_cache[source_rel] = list(csv.DictReader(text.splitlines(), delimiter=delimiter))
                rows = csv_cache[source_rel]
                raw = rows[row_number - 2][column]
                if raw in (None, ""):
                    valid = entry.get("value") is None and entry.get("reason")
                else:
                    valid = entry.get("value") == raw
                if not valid:
                    raise ValueError(f"ledger value does not match cited CSV cell; raw={raw!r}")
            else:
                if source_rel not in json_cache:
                    json_cache[source_rel] = load_json(source)
                raw = resolve_json_pointer(json_cache[source_rel], locator)
                if raw in (None, ""):
                    valid = entry.get("value") is None and entry.get("reason")
                else:
                    valid = entry.get("value") == raw
                if not valid:
                    raise ValueError("ledger value does not match cited JSON value")
        except Exception as exc:
            metadata_errors.append({"source_path": source_rel, "locator": locator, "error": str(exc)})
    check("metadata_source_locators", not metadata_errors, {"checked": len(ledger), "errors": metadata_errors})

    relation_errors = []
    for section in ("confirmed_versions", "version_candidates", "exact_aliases"):
        for edge in relations.get(section, []):
            if section == "confirmed_versions":
                if edge.get("status") != "confirmed" or not edge.get("evidence"):
                    relation_errors.append({"section": section, "edge": edge, "error": "confirmed edge lacks evidence"})
                for evidence in edge.get("evidence", []):
                    if evidence.get("source_path") not in by_path or not str(evidence.get("locator", "")).startswith("#"):
                        relation_errors.append({"section": section, "evidence": evidence, "error": "bad evidence source or locator"})
            elif section == "version_candidates":
                if edge.get("confirmed") is not False or edge.get("match_basis") != "normalized_filename_and_mtime_only":
                    relation_errors.append({"section": section, "edge": edge, "error": "candidate is not explicitly unconfirmed"})
            else:
                if edge.get("alias_path") not in by_path or edge.get("canonical_path") not in by_path:
                    relation_errors.append({"section": section, "edge": edge, "error": "alias endpoint absent from catalog"})
    check("relation_evidence", not relation_errors, {"errors": relation_errors})

    index_errors = []
    text_cache = {}
    for entry in search_index:
        rel = entry.get("path")
        try:
            if rel not in by_path:
                raise ValueError("indexed path absent from catalog")
            if entry.get("indexed"):
                line_number = entry.get("line")
                if not isinstance(line_number, int) or line_number < 1:
                    raise ValueError("indexed entry lacks a positive line number")
                if rel not in text_cache:
                    text_cache[rel] = decode_text(root / rel).splitlines()
                actual = text_cache[rel][line_number - 1]
                if entry.get("text") != actual:
                    raise ValueError("index text differs from cited source line")
            elif not entry.get("reason"):
                raise ValueError("unindexed entry lacks a reason")
        except Exception as exc:
            index_errors.append({"path": rel, "line": entry.get("line"), "error": str(exc)})
    check("search_source_locators", not index_errors, {"entries": len(search_index), "errors": index_errors})

    contract_errors = []
    expected_case_id = str(case_data.get("case_id", case_data.get("id", "unknown_case")))
    if result.get("case_id") != expected_case_id:
        contract_errors.append(f"case_id expected {expected_case_id!r}, got {result.get('case_id')!r}")
    for core in ("case_id", "status", "sources", "uncertainties", "change_records", "failures_and_recovery"):
        if core not in result:
            contract_errors.append(f"missing protected core field: {core}")
    declared = collect_contract(case_data.get("output_contract"))
    for field in declared:
        name = field["name"]
        if name not in result:
            contract_errors.append(f"output_contract field absent from result top level: {name}")
        if name not in result.get("contract_fields", {}):
            contract_errors.append(f"output_contract field absent from contract_fields: {name}")
    source_failures = []
    for item in result.get("sources", []):
        rel = item.get("source_path") if isinstance(item, dict) else None
        if rel not in by_path and rel not in {"case.json", "task.md"}:
            source_failures.append(rel)
    if source_failures:
        contract_errors.append({"unknown_result_sources": source_failures})
    must_partial = any(issue.get("severity") == "error" and not issue.get("resolved") for issue in issues)
    if must_partial and result.get("status") == "complete":
        contract_errors.append("open error issues require partial status")
    check("result_contract_and_status", not contract_errors,
          {"declared_contract_occurrences": len(declared), "unique_contract_names": len({x['name'] for x in declared}),
           "errors": contract_errors})

    failed = [item for item in checks if item["status"] == "failed"]
    audit = {
        "generated_at": now_utc(), "status": "passed" if not failed else "failed", "verifier": "verify.py",
        "input_root": "supplied --input", "output_root": "supplied --output",
        "summary": {"checks": len(checks), "passed": len(checks) - len(failed), "failed": len(failed)},
        "checks": checks,
    }
    atomic_text(output / "audit.json", json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": audit["status"], "checks": len(checks), "failed": len(failed)}, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
