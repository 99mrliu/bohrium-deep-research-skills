#!/usr/bin/env python3
"""Evidence-bound, standard-library-only research material ingest."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

CORE_FIELDS = {
    "case_id", "status", "sources", "uncertainties", "change_records",
    "failures_and_recovery", "contract_fields",
}
PATH_KEYS = {
    "file_path", "filepath", "path", "source_path", "relative_path", "filename",
    "file_name", "file", "document_path", "path_nfc", "文件路径", "文件名", "材料路径",
}
ACTION_KEYS = {"action", "relation", "version_relation", "操作", "关系", "版本关系"}
TARGET_KEYS = {
    "supersedes", "replaces", "target_path", "previous_path", "replaced_path", "old_path",
    "superseded_path", "替代", "取代", "被替代文件", "旧文件路径",
}
NOTE_KEYS = {"note", "notes", "remark", "admin_note", "administrative_note", "备注", "行政备注"}
DESCRIPTOR_KEYS = {"description", "type", "title", "required", "default", "example", "examples"}
CONTAINER_KEYS = {"fields", "properties", "items", "output", "outputs"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".xml",
    ".html", ".htm", ".py", ".r", ".tex", ".bib", ".log", ".srt", ".sql", ".cfg",
    ".ini", ".tsv", ".java", ".c", ".cpp", ".h", ".sh", ".m", ".fasta", ".fa",
}
BINARY_SUFFIXES = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".gz", ".tar",
    ".7z", ".rar", ".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp", ".mp3",
    ".mp4", ".wav", ".mov", ".h5", ".hdf5", ".parquet", ".feather", ".rds", ".mat",
}


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def norm_key(value: str) -> str:
    return nfc(str(value)).strip().casefold().replace("-", "_").replace(" ", "_")


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".write-", dir=str(path.parent))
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


def write_json(path: Path, value: object) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    atomic_text(path, "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def add_issue(issues: list[dict], kind: str, message: str, *, source_path=None,
              locator=None, severity="error", recovery=None, **extra) -> dict:
    item = {
        "issue_id": f"ISS-{len(issues) + 1:04d}", "kind": kind, "severity": severity,
        "message": message, "source_path": source_path, "locator": locator,
        "recovery": recovery or "Inspect the cited source; human resolution is required where evidence is insufficient.",
        "resolved": False,
    }
    item.update(extra)
    issues.append(item)
    return item


def inventory(root: Path, issues: list[dict], operations: list[dict]) -> list[dict]:
    records: list[dict] = []

    def visit(directory: Path, relative: Path) -> None:
        try:
            with os.scandir(directory) as scan:
                entries = sorted(scan, key=lambda e: nfc(e.name))
        except OSError as exc:
            add_issue(issues, "directory_read_failed", str(exc), source_path=relative.as_posix(),
                      recovery="Grant read/execute permission or supply an accessible copy, then rerun.")
            operations.append({"time": now_utc(), "action": "scan_directory", "path": relative.as_posix(),
                               "status": "failed", "error": str(exc)})
            return
        for entry in entries:
            rel = relative / entry.name
            rel_s = rel.as_posix()
            if not relative.parts and entry.name in {"case.json", "task.md"}:
                operations.append({"time": now_utc(), "action": "exclude_task_control", "path": rel_s,
                                   "status": "recorded"})
                continue
            base = {
                "source_path": rel_s, "path_nfc": nfc(rel_s), "basename_nfc": nfc(entry.name),
                "size": None, "mtime": None, "mtime_utc": None, "mode": None,
                "readable": False, "sha256": None, "content_id": None, "entry_type": None,
                "library_path": None, "alias_of": None, "copy_status": "pending",
            }
            try:
                stat = entry.stat(follow_symlinks=False)
                base.update({
                    "size": stat.st_size, "mtime": stat.st_mtime,
                    "mtime_utc": dt.datetime.fromtimestamp(stat.st_mtime, dt.timezone.utc).isoformat(),
                    "mode": oct(stat.st_mode & 0o7777),
                })
                if entry.is_symlink():
                    base.update({"entry_type": "symlink", "copy_status": "skipped_symlink"})
                    records.append(base)
                    add_issue(issues, "symlink_not_followed", "Symbolic links are inventoried but never followed or copied.",
                              source_path=rel_s, recovery="Replace with a regular file if its content must be ingested.")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    visit(directory / entry.name, rel)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    base.update({"entry_type": "other", "copy_status": "skipped_special_file"})
                    records.append(base)
                    add_issue(issues, "special_file_skipped", "Only regular files are ingested.", source_path=rel_s)
                    continue
                base["entry_type"] = "file"
                base["readable"] = os.access(directory / entry.name, os.R_OK)
                base["sha256"] = sha256_file(directory / entry.name)
                base["content_id"] = base["sha256"]
                records.append(base)
            except OSError as exc:
                base["entry_type"] = base["entry_type"] or "file"
                base["copy_status"] = "read_failed"
                base["read_error"] = str(exc)
                records.append(base)
                add_issue(issues, "file_read_failed", str(exc), source_path=rel_s,
                          recovery="Fix permissions or replace the unreadable source, then rerun; it was not silently skipped.")
                operations.append({"time": now_utc(), "action": "hash", "path": rel_s,
                                   "status": "failed", "error": str(exc)})
    visit(root, Path())
    return records


def safe_suffix(name: str) -> str:
    suffix = Path(name).suffix
    return suffix.lower() if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", suffix) else ""


def copy_unique_content(root: Path, output: Path, records: list[dict], issues: list[dict],
                        operations: list[dict]) -> list[dict]:
    canonical: dict[str, dict] = {}
    aliases: list[dict] = []
    for record in sorted(records, key=lambda r: r["path_nfc"]):
        digest = record.get("sha256")
        if record.get("entry_type") != "file" or not digest:
            continue
        if digest in canonical:
            first = canonical[digest]
            record["alias_of"] = first["source_path"]
            record["library_path"] = first.get("library_path")
            record["copy_status"] = "exact_alias" if first.get("library_path") else "alias_blocked"
            aliases.append({
                "relation": "exact_alias", "alias_path": record["source_path"],
                "canonical_path": first["source_path"], "content_id": digest,
                "evidence": {"match_basis": "sha256", "sha256": digest},
            })
            operations.append({"time": now_utc(), "action": "register_exact_alias", "path": record["source_path"],
                               "alias_of": first["source_path"], "status": "recorded"})
            continue
        canonical[digest] = record
        library_rel = Path("library") / "objects" / digest[:2] / (digest + safe_suffix(record["source_path"]))
        destination = output / library_rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() or destination.is_symlink():
            try:
                if destination.is_symlink() or not destination.is_file():
                    raise OSError("Destination exists but is not a regular file")
                existing_hash = sha256_file(destination)
                if existing_hash != digest:
                    raise OSError(f"Refusing to overwrite different content (existing SHA-256 {existing_hash})")
                record["library_path"] = library_rel.as_posix()
                record["copy_status"] = "already_present_verified"
                operations.append({"time": now_utc(), "action": "verify_existing_library_object",
                                   "path": record["source_path"], "library_path": library_rel.as_posix(),
                                   "sha256": digest, "status": "verified"})
                continue
            except OSError as exc:
                record["copy_status"] = "destination_conflict"
                add_issue(issues, "library_destination_conflict", str(exc), source_path=record["source_path"],
                          library_path=library_rel.as_posix(), recovery="Remove the conflicting destination only after independent review, then rerun.")
                continue
        source = root / record["source_path"]
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix=".ingest-", dir=str(destination.parent))
            copied_hash = hashlib.sha256()
            with os.fdopen(fd, "wb") as target, source.open("rb") as src:
                while True:
                    block = src.read(1024 * 1024)
                    if not block:
                        break
                    target.write(block)
                    copied_hash.update(block)
                target.flush()
                os.fsync(target.fileno())
            if copied_hash.hexdigest() != digest:
                raise OSError("Source changed between inventory and copy; temporary copy was discarded")
            if destination.exists():
                if not destination.is_file() or sha256_file(destination) != digest:
                    raise OSError("A different destination appeared during copy; refusing to overwrite it")
                os.unlink(tmp)
                tmp = None
            else:
                os.replace(tmp, destination)
                tmp = None
            record["library_path"] = library_rel.as_posix()
            record["copy_status"] = "copied"
            operations.append({"time": now_utc(), "action": "copy_to_library", "path": record["source_path"],
                               "library_path": library_rel.as_posix(), "sha256": digest, "status": "copied"})
        except OSError as exc:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            record["copy_status"] = "copy_failed"
            record["copy_error"] = str(exc)
            add_issue(issues, "copy_failed", str(exc), source_path=record["source_path"],
                      recovery="Restore source access and free destination space if needed, then rerun; sources were never moved.")
            operations.append({"time": now_utc(), "action": "copy_to_library", "path": record["source_path"],
                               "status": "failed", "error": str(exc)})
    for record in records:
        if record.get("alias_of") and not record.get("library_path"):
            add_issue(issues, "alias_canonical_copy_incomplete", "The exact alias is known, but its canonical object was not copied.",
                      source_path=record["source_path"], recovery="Resolve the canonical copy failure and rerun.")
    return aliases


def decode_text(path: Path) -> tuple[str | None, str | None]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"read failed: {exc}"
    if b"\x00" in raw and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None, "binary NUL bytes detected"
    encodings = ["utf-16"] if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ["utf-8-sig"]
    for encoding in encodings:
        try:
            return raw.decode(encoding), None
        except UnicodeDecodeError:
            pass
    return None, "not decodable as UTF-8 (or BOM-marked UTF-16)"


def resolve_reference(reference: object, root: Path, records: list[dict]) -> tuple[dict | None, str | None, str | None]:
    if not isinstance(reference, str) or not reference.strip():
        return None, None, "reference is missing or not a string"
    cleaned = nfc(reference.strip().strip("\"'").strip())
    cleaned = re.sub(r"[，,。；;]$", "", cleaned)
    candidate = Path(cleaned)
    if candidate.is_absolute():
        try:
            cleaned = candidate.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            return None, None, "absolute reference is outside the input root"
    cleaned = Path(cleaned).as_posix()
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    exact = [r for r in records if r["path_nfc"] == cleaned]
    if len(exact) == 1:
        return exact[0], "explicit_relative_path", None
    basename = nfc(Path(cleaned).name)
    matches = [r for r in records if r["basename_nfc"] == basename]
    if len(matches) == 1:
        return matches[0], "unique_basename", None
    if len(matches) > 1:
        return None, None, f"basename matches {len(matches)} material paths"
    return None, None, "no material path matches the explicit reference"


def json_pointer_token(value: object) -> str:
    return str(value).replace("~", "~0").replace("/", "~1")


def object_path_key(obj: dict) -> tuple[str | None, str | None]:
    found = [(key, value) for key, value in obj.items() if norm_key(key) in PATH_KEYS and value not in (None, "")]
    if not found:
        return None, None
    values = {nfc(str(value)) for _, value in found}
    if len(values) > 1:
        return "", "multiple path fields disagree"
    return found[0][0], str(found[0][1])


def clean_statement_ref(value: str) -> str:
    return value.strip().strip("\"'").rstrip(".,，。;；")


def parse_statement(text: str) -> list[tuple[str, str]]:
    token = r"(?:\"[^\"]+\"|'[^']+'|[A-Za-z0-9_./\\\-\u4e00-\u9fff]+)"
    patterns = [
        rf"(?P<new>{token})\s+(?:supersedes|replaces)\s+(?P<old>{token})",
        rf"(?P<new>{token})\s*(?:替代|取代)\s*(?P<old>{token})",
        rf"(?P<old>{token})\s*(?:已)?作废\s*[,，;；]?\s*以\s*(?P<new>{token})\s*为准",
        rf"以\s*(?P<new>{token})\s*为准\s*[,，;；]?\s*(?P<old>{token})\s*(?:已)?作废",
    ]
    found = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            found.append((clean_statement_ref(match.group("new")), clean_statement_ref(match.group("old"))))
    return found


def extract_metadata_and_versions(root: Path, records: list[dict], issues: list[dict]) -> tuple[list[dict], list[dict]]:
    ledger: list[dict] = []
    raw_edges: list[dict] = []

    def add_raw(new_ref: object, old_ref: object, source_path: str, locator: str, statement: str) -> None:
        raw_edges.append({"new_reference": new_ref, "old_reference": old_ref, "source_path": source_path,
                          "locator": locator, "statement": statement})

    def inspect_object(obj: dict, source_path: str, pointer: str, table: bool) -> None:
        # A full administrative sentence can establish an edge even without a row-level
        # source path. A row-level path is still required before attaching metadata.
        for note_key, note in obj.items():
            if norm_key(note_key) in NOTE_KEYS and isinstance(note, str):
                for new_ref, old_ref in parse_statement(note):
                    add_raw(new_ref, old_ref, source_path,
                            f"{pointer}&column={note_key}" if table else f"{pointer}/{json_pointer_token(note_key)}", note)
        path_key, path_value = object_path_key(obj)
        if path_key is None:
            if table:
                add_issue(issues, "unmatched_metadata_row", "Companion row has no explicit material path field; no fields were attached.",
                          source_path=source_path, locator=pointer,
                          recovery="Add a unique file_path/path value to this row or correct its schema, then rerun.")
            return
        if path_value is None or not path_key:
            add_issue(issues, "ambiguous_metadata_row", path_value or "Path fields are ambiguous; no fields were attached.",
                      source_path=source_path, locator=pointer)
            return
        target, basis, error = resolve_reference(path_value, root, records)
        if target is None:
            add_issue(issues, "unmatched_metadata_row", f"Metadata was not attached: {error}.",
                      source_path=source_path, locator=pointer, reference=path_value,
                      recovery="Correct the explicit path or disambiguate a repeated basename, then rerun.")
            return
        for key, value in obj.items():
            missing = value is None or (isinstance(value, str) and not value.strip())
            ledger.append({
                "target_path": target["source_path"], "target_content_id": target.get("content_id"),
                "original_field": str(key), "field_key_nfc": nfc(str(key)),
                "value": None if missing else value,
                "reason": "explicit blank or null in source" if missing else None,
                "source_path": source_path,
                "locator": f"{pointer}&column={key}" if table else f"{pointer}/{json_pointer_token(key)}",
                "match_basis": basis, "matched_reference": path_value,
            })
        action_pairs = [(key, value) for key, value in obj.items() if norm_key(key) in ACTION_KEYS]
        target_pairs = [(key, value) for key, value in obj.items() if norm_key(key) in TARGET_KEYS]
        for action_key, action in action_pairs:
            action_n = norm_key(str(action))
            if action_n in {"supersedes", "replaces", "替代", "取代"}:
                for target_key, old_ref in target_pairs:
                    if norm_key(target_key) in {"supersedes", "replaces", "替代", "取代"} and old_ref == action:
                        continue
                    add_raw(path_value, old_ref, source_path,
                            f"{pointer}&column={target_key}" if table else f"{pointer}/{json_pointer_token(target_key)}",
                            f"{action_key}={action}; {target_key}={old_ref}")
        for target_key, old_ref in target_pairs:
            if norm_key(target_key) in {"supersedes", "replaces", "替代", "取代"}:
                add_raw(path_value, old_ref, source_path,
                        f"{pointer}&column={target_key}" if table else f"{pointer}/{json_pointer_token(target_key)}",
                        f"{target_key}={old_ref}")

    for record in sorted(records, key=lambda r: r["path_nfc"]):
        source_path = record["source_path"]
        if record.get("entry_type") != "file" or not record.get("sha256"):
            continue
        suffix = Path(source_path).suffix.lower()
        path = root / source_path
        if suffix in {".csv", ".tsv"}:
            text, error = decode_text(path)
            if error:
                add_issue(issues, "metadata_decode_failed", error, source_path=source_path)
                continue
            try:
                reader = csv.DictReader(text.splitlines(), delimiter="\t" if suffix == ".tsv" else ",")
                if not reader.fieldnames:
                    continue
                has_path_column = any(norm_key(key) in PATH_KEYS for key in reader.fieldnames if key is not None)
                companion_name = any(marker in norm_key(source_path) for marker in (
                    "metadata", "manifest", "companion", "admin", "version", "note", "元数据", "伴随", "版本", "备注"
                ))
                if not has_path_column and not companion_name:
                    # Ordinary instrument/data tables remain searchable material; absence of
                    # a file_path column alone does not make every data row a failed sidecar.
                    continue
                for row_number, row in enumerate(reader, start=2):
                    clean_row = {str(key): value for key, value in row.items() if key is not None}
                    inspect_object(clean_row, source_path, f"#row={row_number}", True)
            except (csv.Error, UnicodeError) as exc:
                add_issue(issues, "metadata_parse_failed", str(exc), source_path=source_path)
        elif suffix == ".json":
            text, error = decode_text(path)
            if error:
                add_issue(issues, "metadata_decode_failed", error, source_path=source_path)
                continue
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                add_issue(issues, "metadata_parse_failed", str(exc), source_path=source_path,
                          locator=f"#line={exc.lineno}&column={exc.colno}")
                continue

            def walk_json(node: object, pointer: str) -> None:
                if isinstance(node, dict):
                    relevant_keys = PATH_KEYS | ACTION_KEYS | TARGET_KEYS | NOTE_KEYS
                    if any(norm_key(key) in relevant_keys for key in node):
                        inspect_object(node, source_path, pointer, False)
                    for key, value in node.items():
                        walk_json(value, f"{pointer}/{json_pointer_token(key)}")
                elif isinstance(node, list):
                    for index, value in enumerate(node):
                        walk_json(value, f"{pointer}/{index}")
            walk_json(data, "#")
        name_n = norm_key(source_path)
        is_admin_text = suffix in {".txt", ".md"} and any(
            marker in name_n for marker in ("admin", "note", "version", "revision", "remark", "备注", "版本", "行政")
        )
        if is_admin_text:
            text, error = decode_text(path)
            if error:
                add_issue(issues, "administrative_note_read_failed", error, source_path=source_path)
            else:
                for line_number, line in enumerate(text.splitlines(), start=1):
                    for new_ref, old_ref in parse_statement(line):
                        add_raw(new_ref, old_ref, source_path, f"#line={line_number}", line.strip())

    confirmed: list[dict] = []
    edge_index: dict[tuple[str, str], dict] = {}
    for raw in raw_edges:
        new, new_basis, new_error = resolve_reference(raw["new_reference"], root, records)
        old, old_basis, old_error = resolve_reference(raw["old_reference"], root, records)
        if new is None or old is None:
            add_issue(issues, "ambiguous_version_reference",
                      f"Version statement was not converted to an edge: new={new_error or 'ok'}; old={old_error or 'ok'}.",
                      source_path=raw["source_path"], locator=raw["locator"], statement=raw["statement"],
                      recovery="Use unique relative paths in the administrative statement; no version fact was inferred.")
            continue
        if new["source_path"] == old["source_path"]:
            add_issue(issues, "self_version_edge", "A version statement points to the same material path at both ends.",
                      source_path=raw["source_path"], locator=raw["locator"])
            continue
        key = (new["source_path"], old["source_path"])
        evidence = {
            "source_path": raw["source_path"], "locator": raw["locator"],
            "statement": raw["statement"], "match_basis": "explicit_administrative_statement",
            "new_path_match": new_basis, "old_path_match": old_basis,
        }
        if key not in edge_index:
            edge = {"relation": "supersedes", "status": "confirmed", "new_path": key[0], "old_path": key[1],
                    "new_content_id": new.get("content_id"), "old_content_id": old.get("content_id"),
                    "evidence": [evidence]}
            edge_index[key] = edge
            confirmed.append(edge)
        elif evidence not in edge_index[key]["evidence"]:
            edge_index[key]["evidence"].append(evidence)
    return ledger, confirmed


def detect_metadata_conflicts(ledger: list[dict], issues: list[dict]) -> None:
    groups: dict[tuple[str, str], list[dict]] = {}
    for entry in ledger:
        if entry["value"] is not None:
            groups.setdefault((entry["target_path"], norm_key(entry["original_field"])), []).append(entry)
    for (target, field), entries in sorted(groups.items()):
        values: dict[str, list[dict]] = {}
        for entry in entries:
            encoded = json.dumps(entry["value"], ensure_ascii=False, sort_keys=True)
            values.setdefault(encoded, []).append(entry)
        if len(values) > 1:
            competitors = [{
                "value": entry["value"], "original_field": entry["original_field"],
                "source_path": entry["source_path"], "locator": entry["locator"],
                "match_basis": entry["match_basis"],
            } for entry in entries]
            add_issue(issues, "unresolved_metadata_conflict",
                      f"Field {field!r} on {target!r} has {len(values)} competing values; no voting or guessing was applied.",
                      source_path=target, competing_values=competitors,
                      recovery="A human must cite an authoritative source and update agent_updates.contract_values or the source metadata; all values remain in the ledger.")


def normalized_version_key(path: str) -> tuple[str, bool]:
    name = nfc(Path(path).name).casefold()
    stem, suffix = os.path.splitext(name)
    original = stem
    patterns = [
        r"(?:[ _.-](?:v|ver|version|rev|revision|final|copy|draft)\d*)$",
        r"(?:[ _.-](?:版本|修订版?|最终版?|副本|备份|草稿)\d*)$",
        r"(?:[ _.-]\d{4}[-_]\d{2}[-_]\d{2})$",
    ]
    changed = True
    while changed:
        changed = False
        for pattern in patterns:
            updated = re.sub(pattern, "", stem, flags=re.IGNORECASE)
            if updated != stem:
                stem = updated
                changed = True
    return stem + suffix.lower(), stem != original


def version_candidates(records: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    versioned_keys: set[str] = set()
    for record in records:
        if record.get("entry_type") != "file" or not record.get("sha256") or record.get("alias_of"):
            continue
        key, versioned = normalized_version_key(record["source_path"])
        groups.setdefault(key, []).append(record)
        if versioned:
            versioned_keys.add(key)
    candidates = []
    for key, group in sorted(groups.items()):
        if key not in versioned_keys:
            continue
        unique: dict[str, dict] = {}
        for record in group:
            unique.setdefault(record["sha256"], record)
        ordered = sorted(unique.values(), key=lambda r: (r["mtime"] if r["mtime"] is not None else float("inf"), r["path_nfc"]))
        if len(ordered) < 2:
            continue
        for old, new in zip(ordered, ordered[1:]):
            candidates.append({
                "relation": "supersedes", "status": "version_candidate", "confirmed": False,
                "new_path": new["source_path"], "old_path": old["source_path"],
                "new_content_id": new["sha256"], "old_content_id": old["sha256"],
                "match_basis": "normalized_filename_and_mtime_only",
                "normalized_filename_key": key,
                "warning": "Candidate only: filename normalization and mtime do not establish an administrative version fact.",
            })
    return candidates


def graph_issues(confirmed: list[dict], issues: list[dict]) -> None:
    incoming: dict[str, set[str]] = {}
    outgoing: dict[str, set[str]] = {}
    for edge in confirmed:
        incoming.setdefault(edge["new_path"], set()).add(edge["old_path"])
        outgoing.setdefault(edge["old_path"], set()).add(edge["new_path"])
    for path, parents in sorted(incoming.items()):
        if len(parents) > 1:
            add_issue(issues, "multiple_version_parents", f"{path!r} explicitly supersedes multiple parents: {sorted(parents)}.",
                      source_path=path, recovery="Review whether this is a merge or an ambiguous administrative record; the graph was not auto-repaired.")
    for path, children in sorted(outgoing.items()):
        if len(children) > 1:
            add_issue(issues, "ambiguous_version_successors", f"{path!r} has multiple explicit successors: {sorted(children)}.",
                      source_path=path, recovery="Clarify branching versus linear replacement; all explicit edges were retained.")
    graph = {node: sorted(children) for node, children in outgoing.items()}
    visiting: set[str] = set()
    visited: set[str] = set()
    reported: set[tuple[str, ...]] = set()

    def visit(node: str, stack: list[str]) -> None:
        if node in visiting:
            start = stack.index(node)
            cycle = tuple(stack[start:] + [node])
            key = tuple(sorted(set(cycle)))
            if key not in reported:
                reported.add(key)
                add_issue(issues, "version_cycle", f"Explicit version edges contain a cycle: {' -> '.join(cycle)}.",
                          source_path=node, recovery="Correct the cited administrative records; no edge was removed automatically.")
            return
        if node in visited:
            return
        visiting.add(node)
        for child in graph.get(node, []):
            visit(child, stack + [child])
        visiting.remove(node)
        visited.add(node)
    for node in sorted(graph):
        visit(node, [node])


def build_search_index(root: Path, records: list[dict], issues: list[dict]) -> list[dict]:
    index: list[dict] = []
    for record in sorted(records, key=lambda r: r["path_nfc"]):
        path_s = record["source_path"]
        if record.get("entry_type") != "file" or not record.get("sha256"):
            index.append({"path": path_s, "line": None, "indexed": False,
                          "reason": "source is not a readable hashed regular file"})
            continue
        suffix = Path(path_s).suffix.lower()
        if suffix in BINARY_SUFFIXES:
            reason = "unsupported binary/document format; no parser was claimed" if suffix == ".pdf" else "unsupported binary format"
            index.append({"path": path_s, "line": None, "indexed": False, "reason": reason})
            continue
        if suffix not in TEXT_SUFFIXES:
            index.append({"path": path_s, "line": None, "indexed": False,
                          "reason": "extension is not on the conservative decodable-text allowlist"})
            continue
        text, error = decode_text(root / path_s)
        if error:
            index.append({"path": path_s, "line": None, "indexed": False, "reason": error})
            add_issue(issues, "text_index_decode_failed", error, source_path=path_s, severity="warning",
                      recovery="Supply a UTF-8/UTF-16 text representation if this source must be searchable.")
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            index.append({"path": path_s, "line": line_number, "locator": f"{path_s}#line={line_number}",
                          "indexed": True, "text": line})
        if not text.splitlines():
            index.append({"path": path_s, "line": None, "indexed": False, "reason": "empty text; there are no lines to index"})
    return index


def collect_contract(contract: object) -> list[dict]:
    fields: list[dict] = []

    def add(name: str, path: list[str], descriptor: object) -> None:
        if name and not any(item["name"] == name and item["contract_path"] == ".".join(path) for item in fields):
            fields.append({"name": name, "contract_path": ".".join(path), "descriptor": descriptor})

    def walk(node: object, path: list[str], root=False, field_map=True) -> None:
        if isinstance(node, dict):
            # A schema root describes fields through properties/fields. Without that
            # structure, even names such as "description" may themselves be fields.
            if root and any(key in CONTAINER_KEYS for key in node) and any(key in DESCRIPTOR_KEYS for key in node):
                field_map = False
            for key, value in node.items():
                key_s = str(key)
                if key_s in DESCRIPTOR_KEYS and not field_map:
                    continue
                if key_s in CONTAINER_KEYS:
                    walk(value, path + [key_s], field_map=True)
                    continue
                if key_s == "name" and path and isinstance(value, str):
                    continue
                add(key_s, path + [key_s], value)
                if isinstance(value, (dict, list)):
                    walk(value, path + [key_s], field_map=False)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, str):
                    add(value, path + [str(index)], None)
                elif isinstance(value, dict) and isinstance(value.get("name"), str):
                    name = value["name"]
                    add(name, path + [str(index), name], value)
                    for container in CONTAINER_KEYS:
                        if container in value:
                            walk(value[container], path + [str(index), name, container], field_map=True)
                else:
                    walk(value, path + [str(index)], field_map=field_map)
        elif isinstance(node, str) and root:
            add(node, [node], None)
    walk(contract, [], True)
    return fields


def derived_contract_value(name: str, output: Path) -> tuple[object, str | None, str | None]:
    key = norm_key(name)
    artifacts = {
        "catalog": "catalog.jsonl", "catalog_path": "catalog.jsonl", "inventory": "catalog.jsonl",
        "file_inventory": "catalog.jsonl", "file_list": "catalog.jsonl", "files": "catalog.jsonl",
        "metadata": "metadata_ledger.jsonl", "metadata_ledger": "metadata_ledger.jsonl",
        "metadata_path": "metadata_ledger.jsonl", "metadata_ledger_path": "metadata_ledger.jsonl",
        "relations": "relations.json", "versions": "relations.json",
        "version_relations": "relations.json", "relations_path": "relations.json",
        "search_index": "search_index.jsonl", "search_index_path": "search_index.jsonl",
        "operations": "operations.jsonl", "operation_log": "operations.jsonl",
        "issues": "issues.json", "audit": "audit.json", "handoff": "HANDOFF.md",
        "library": "library", "library_path": "library", "qa_log": "QA_LOG.json",
    }
    if key in artifacts:
        artifact = artifacts[key]
        if artifact == "QA_LOG.json" and not (output / artifact).exists():
            return {"value": None, "reason": "agent_updates.json was not supplied, so QA_LOG.json was not produced"}, None, artifact
        return artifact, "derived_artifact_path", artifact
    return {"value": None, "reason": "no evidence-backed value was derived; supply agent_updates.contract_values or clarify this contract field"}, None, None


def load_agent_updates(work: Path, issues: list[dict]) -> tuple[dict | None, list[dict]]:
    path = work / "agent_updates.json"
    if not path.exists():
        return None, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("agent_updates.json root must be an object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        add_issue(issues, "invalid_agent_updates", str(exc), source_path=str(path),
                  recovery="Supply valid UTF-8 JSON with qa, contract_values, uncertainties, and change_records.")
        return None, []
    qa = data.get("qa", [])
    if not isinstance(qa, list):
        add_issue(issues, "invalid_agent_updates_qa", "qa must be an array; its answers were not merged.", source_path=str(path))
        qa = []
    validated = []
    for index, item in enumerate(qa):
        if not isinstance(item, dict):
            add_issue(issues, "invalid_qa_entry", "QA entry must be an object.", source_path=str(path), locator=f"/qa/{index}")
            continue
        answer = item.get("answer")
        locators = item.get("evidence_locators")
        if answer not in (None, "") and (not isinstance(locators, list) or not locators):
            add_issue(issues, "qa_missing_evidence", "A non-empty answer must retain at least one evidence locator.",
                      source_path=str(path), locator=f"/qa/{index}/evidence_locators",
                      recovery="Add source_path#line=N, table locators, or JSON pointers; do not invent an answer.")
        validated.append({
            "question": item.get("question"), "answer": answer,
            "evidence_locators": locators if isinstance(locators, list) else [],
        })
    for key, expected in (("contract_values", dict), ("uncertainties", list), ("change_records", list)):
        if key in data and not isinstance(data[key], expected):
            add_issue(issues, "invalid_agent_updates_section", f"{key} must be {expected.__name__}.",
                      source_path=str(path), locator=f"/{key}")
    return data, validated


def make_handoff(case_id: str, status: str, records: list[dict], ledger: list[dict], relations: dict,
                 issues: list[dict], uncertainties: list, output: Path) -> str:
    unresolved = [item for item in issues if not item.get("resolved")]
    lines = [
        "# Evidence-bound ingest handoff", "", f"- Case: `{case_id}`", f"- Status: **{status}**",
        f"- Catalog entries: {len(records)} (including aliases and skipped entries)",
        f"- Metadata assertions: {len(ledger)}", f"- Exact aliases: {len(relations['exact_aliases'])}",
        f"- Confirmed version edges: {len(relations['confirmed_versions'])}",
        f"- Unconfirmed version candidates: {len(relations['version_candidates'])}",
        f"- Open issues: {len(unresolved)}", "",
        "## Artifact map", "",
        "`catalog.jsonl` inventories every source path; `library/` stores one canonical object per distinct copied SHA-256. "
        "Aliases retain their own catalog rows and use `alias_of`.", "",
        "`metadata_ledger.jsonl` keeps original field names, competing values, source paths and locators. "
        "`relations.json` separates confirmed administrative edges from filename/mtime candidates.", "",
        "`search_index.jsonl` contains decoded text lines only. `issues.json`, `operations.jsonl`, `audit.json`, and "
        "`result.json` record limitations, changes, independent checks and contract coverage.", "",
        "## Search", "",
        "```bash", "python3 /skills/weekly-skill/scripts/search.py --index /app/output/search_index.jsonl --query 'your query'",
        "```", "", "## Open uncertainties", "",
    ]
    lines.extend([f"- {json.dumps(item, ensure_ascii=False)}" for item in uncertainties] or ["- None recorded."])
    lines.extend(["", "## Open issues and recovery", ""])
    lines.extend([f"- `{item['issue_id']}` {item['kind']}: {item['message']} Recovery: {item['recovery']}" for item in unresolved] or ["- None recorded."])
    lines.extend(["", "Candidates are not confirmed versions. Null contract values require evidence-backed human input; they are not zero, empty-string, or negative findings.", ""])
    return "\n".join(lines)


def build_result(case_id: str, case_data: dict, output: Path, records: list[dict], updates: dict | None,
                 uncertainties: list, change_records: list[dict], failures: list[dict], status: str,
                 issues: list[dict]) -> dict:
    contract_fields = collect_contract(case_data.get("output_contract"))
    seen_names: dict[str, int] = {}
    for field in contract_fields:
        seen_names[field["name"]] = seen_names.get(field["name"], 0) + 1
    for name, count in seen_names.items():
        if count > 1:
            add_issue(issues, "duplicate_contract_field_name", f"Nested output_contract declares {name!r} {count} times; top-level mapping is ambiguous.",
                      source_path="case.json", recovery="Use unique field names or inspect contract_fields contract_path values.")
    supplied = updates.get("contract_values", {}) if updates and isinstance(updates.get("contract_values", {}), dict) else {}
    result: dict = {"case_id": case_id}
    mapping = {}
    for field in contract_fields:
        name = field["name"]
        if name in supplied:
            value = supplied[name]
            origin = "agent_updates.contract_values"
            artifact = None
        else:
            value, origin, artifact = derived_contract_value(name, output)
        mapping[name] = {"contract_path": field["contract_path"], "value_origin": origin, "artifact_path": artifact}
        if name in CORE_FIELDS:
            add_issue(issues, "reserved_contract_field", f"Contract field {name!r} cannot overwrite the protected result core field.",
                      source_path="case.json", locator=f"output_contract.{field['contract_path']}",
                      requested_value=value, recovery="Use contract_fields for the requested mapping; the protected core value remains authoritative.")
            mapping[name]["protected_core"] = True
            mapping[name]["requested_value"] = value
        else:
            result[name] = value
    sources = [{"source_path": name, "role": "task_control"} for name in ("case.json", "task.md") if (Path(case_data.get("_input_root", ".")) / name).exists()]
    sources.extend({"source_path": r["source_path"], "content_id": r.get("content_id"),
                    "library_path": r.get("library_path"), "role": "material"} for r in records)
    if updates:
        for key in ("uncertainties", "change_records"):
            value = updates.get(key, [])
            if isinstance(value, list):
                (uncertainties if key == "uncertainties" else change_records).extend(value)
    result.update({
        "status": status, "sources": sources, "uncertainties": uncertainties,
        "change_records": change_records, "failures_and_recovery": failures,
        "contract_fields": mapping,
    })
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest research files with evidence-bound metadata and verifiable identities.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root, work, output = args.input, args.work, args.output
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    (output / "library").mkdir(parents=True, exist_ok=True)
    initial = {"case_id": "unknown_case", "status": "blocked", "sources": [], "uncertainties": [],
               "change_records": [], "failures_and_recovery": [{"message": "Initialization is in progress."}],
               "contract_fields": {}}
    write_json(output / "result.json", initial)
    issues: list[dict] = []
    operations: list[dict] = [{"time": now_utc(), "action": "run_start", "status": "started"}]
    records: list[dict] = []
    ledger: list[dict] = []
    search_index: list[dict] = []
    relations = {"exact_aliases": [], "confirmed_versions": [], "version_candidates": []}
    case_id = "unknown_case"
    case_data: dict = {"_input_root": str(root)}
    try:
        if not root.is_dir():
            raise OSError(f"Input directory does not exist or is not a directory: {root}")
        try:
            loaded = json.loads((root / "case.json").read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("case.json root must be an object")
            case_data = loaded
            case_id = str(case_data.get("case_id", case_data.get("id", "unknown_case")))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            add_issue(issues, "invalid_case_control", str(exc), source_path="case.json",
                      recovery="Provide readable UTF-8 case.json; no material facts can repair task-control failure.")
        case_data["_input_root"] = str(root)
        records = inventory(root, issues, operations)
        relations["exact_aliases"] = copy_unique_content(root, output, records, issues, operations)
        ledger, relations["confirmed_versions"] = extract_metadata_and_versions(root, records, issues)
        detect_metadata_conflicts(ledger, issues)
        graph_issues(relations["confirmed_versions"], issues)
        relations["version_candidates"] = version_candidates(records)
        search_index = build_search_index(root, records, issues)
        updates, qa = load_agent_updates(work, issues)
        if updates is not None:
            write_json(output / "QA_LOG.json", {"qa": qa, "source": "agent_updates.json",
                                                "policy": "Answers are transcribed only; no questions were auto-answered."})
        uncertainties: list = []
        for entry in ledger:
            if entry.get("value") is None:
                uncertainties.append({"target_path": entry.get("target_path"), "field": entry.get("original_field"),
                                      "source_path": entry.get("source_path"), "locator": entry.get("locator"),
                                      "reason": entry.get("reason") or "metadata value is unknown",
                                      "needed_action": "Supply evidence-backed metadata if this field is required."})
        for qa_index, qa_entry in enumerate(qa):
            if qa_entry.get("answer") in (None, ""):
                uncertainties.append({"qa_index": qa_index, "question": qa_entry.get("question"),
                                      "reason": "No evidence-backed answer was supplied; the question remains unanswered."})
        for record in records:
            if record.get("copy_status") == "pending":
                add_issue(issues, "incomplete_copy", "A regular source file has no verified library copy.",
                          source_path=record["source_path"], recovery="Resolve the cited read/copy issue and rerun.")
        contract_preview = collect_contract(case_data.get("output_contract"))
        supplied = updates.get("contract_values", {}) if updates and isinstance(updates.get("contract_values", {}), dict) else {}
        for field in contract_preview:
            value, _, _ = derived_contract_value(field["name"], output)
            if field["name"] not in supplied and isinstance(value, dict) and value.get("value") is None:
                uncertainties.append({"field": field["name"], "reason": value["reason"],
                                      "needed_action": "Human evidence-backed metadata or contract clarification required."})
        if not records:
            uncertainties.append({"reason": "No ingestible material records were discovered; this is not evidence of an empty scientific dataset."})
        change_records = [op for op in operations if op.get("action") in {
            "copy_to_library", "verify_existing_library_object", "register_exact_alias"
        }]
        failures = [{"issue_id": issue["issue_id"], "kind": issue["kind"], "message": issue["message"],
                     "source_path": issue.get("source_path"), "locator": issue.get("locator"),
                     "recovery": issue["recovery"]} for issue in issues if issue["severity"] == "error"]
        blocking = any(issue["severity"] == "error" for issue in issues)
        status = "partial" if blocking or uncertainties else "complete"
        result = build_result(case_id, case_data, output, records, updates, uncertainties, change_records,
                              failures, status, issues)
        # Status may gain reserved-contract issues while building the result.
        if any(issue["severity"] == "error" for issue in issues):
            result["status"] = "partial"
            result["failures_and_recovery"] = [{"issue_id": i["issue_id"], "kind": i["kind"], "message": i["message"],
                                                "source_path": i.get("source_path"), "locator": i.get("locator"),
                                                "recovery": i["recovery"]} for i in issues if i["severity"] == "error"]
        write_jsonl(output / "catalog.jsonl", records)
        write_jsonl(output / "metadata_ledger.jsonl", ledger)
        write_json(output / "relations.json", relations)
        write_jsonl(output / "search_index.jsonl", search_index)
        write_json(output / "issues.json", {"issues": issues})
        write_json(output / "result.json", result)
        write_json(output / "HANDOFF.md", make_handoff(case_id, result["status"], records, ledger, relations,
                                                        issues, result["uncertainties"], output))
        verifier = Path(__file__).resolve().with_name("verify.py")
        completed = subprocess.run([sys.executable, "-B", str(verifier), "--input", str(root), "--output", str(output)],
                                   check=False)
        if completed.returncode != 0:
            add_issue(issues, "verification_failed", "Independent verify.py reported one or more failed checks.",
                      source_path="audit.json", recovery="Read audit.json checks, repair the cited source/output mismatch, and rerun ingest and verify.")
            result["status"] = "partial"
            result["failures_and_recovery"] = [{"issue_id": i["issue_id"], "kind": i["kind"], "message": i["message"],
                                                "source_path": i.get("source_path"), "locator": i.get("locator"),
                                                "recovery": i["recovery"]} for i in issues if i["severity"] == "error"]
            write_json(output / "issues.json", {"issues": issues})
            write_json(output / "result.json", result)
            write_json(output / "HANDOFF.md", make_handoff(case_id, "partial", records, ledger, relations,
                                                            issues, result["uncertainties"], output))
            subprocess.run([sys.executable, "-B", str(verifier), "--input", str(root), "--output", str(output)], check=False)
        operations.append({"time": now_utc(), "action": "run_finish", "status": result["status"]})
        write_jsonl(output / "operations.jsonl", operations)
        # Recheck after the final operation log is present.
        final_verify = subprocess.run([sys.executable, "-B", str(verifier), "--input", str(root), "--output", str(output)], check=False)
        print(json.dumps({"case_id": case_id, "status": result["status"], "catalog_entries": len(records),
                          "metadata_entries": len(ledger), "issues": len(issues),
                          "verify_exit": final_verify.returncode}, ensure_ascii=False))
        return 0 if final_verify.returncode == 0 else 1
    except Exception as exc:
        add_issue(issues, "fatal_ingest_exception", f"{type(exc).__name__}: {exc}",
                  recovery="Inspect the partial artifacts and exception; no missing data was fabricated.")
        status = "partial" if records else "blocked"
        try:
            fallback = build_result(case_id, case_data, output, records, None, [str(exc)], operations,
                                    issues, status, issues)
            write_jsonl(output / "catalog.jsonl", records)
            write_jsonl(output / "metadata_ledger.jsonl", ledger)
            write_json(output / "relations.json", relations)
            write_jsonl(output / "search_index.jsonl", search_index)
            write_json(output / "issues.json", {"issues": issues})
            write_jsonl(output / "operations.jsonl", operations)
            write_json(output / "audit.json", {"generated_at": now_utc(), "status": "failed", "verifier": "not completed",
                                               "checks": [{"name": "ingest_execution", "status": "failed", "details": str(exc)}]})
            write_json(output / "result.json", fallback)
            write_json(output / "HANDOFF.md", make_handoff(case_id, status, records, ledger, relations,
                                                            issues, fallback["uncertainties"], output))
        except Exception as nested:
            print(f"Failed to write fallback result: {nested}", file=sys.stderr)
        print(f"Ingest failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
