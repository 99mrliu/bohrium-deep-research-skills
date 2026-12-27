#!/usr/bin/env python3
"""Transactional, standard-library research-file archive and handoff writer."""

import argparse
import csv
import datetime as _datetime
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import shutil
import stat
import sys
import zipfile

SCHEMA = "transactional-research-archive/v1"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # Resource anchor; never depends on cwd.
CHUNK = 1024 * 1024
CORE_FIELDS = {
    "case_id", "status", "sources", "uncertainties", "change_records",
    "failures_and_recovery", "contract_fields", "artifacts", "archive",
    "version_relations", "exact_aliases", "output_contract",
}
VERSION_KEYS = {"supersedes", "replaces", "替代"}
PATH_KEYS = ("path", "source_path", "file", "subject")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def iso_ns(value):
    return _datetime.datetime.fromtimestamp(
        value / 1_000_000_000, tz=_datetime.timezone.utc
    ).isoformat()


def atomic_bytes(path, payload):
    temporary = path + ".tmp"
    with open(temporary, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def write_json(path, value):
    payload = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    atomic_bytes(path, payload)


def write_jsonl(path, records):
    payload = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records
    ).encode("utf-8")
    atomic_bytes(path, payload)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default


def relpath(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def safe_archive_name(relative):
    """Retain Unicode, encode ZIP-ambiguous/control characters, and reject traversal."""
    if not isinstance(relative, str) or not relative or relative.startswith(("/", "\\")):
        raise ValueError("archive path must be a non-empty relative path")
    relative = relative.replace(os.sep, "/")
    output = []
    for segment in relative.split("/"):
        if segment in ("", ".", ".."):
            raise ValueError("empty, dot, or parent archive path segment")
        encoded = []
        for char in segment:
            code = ord(char)
            if char in ("%", "\\") or code < 32 or code == 127:
                encoded.extend("%{:02X}".format(byte) for byte in char.encode("utf-8"))
            else:
                encoded.append(char)
        output.append("".join(encoded))
    return "/".join(output)


def safe_zip_member(name):
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        return False
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return False
    parts = name.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def safe_output_destination(output_root, destination):
    """Reject traversal and symlinked parents before any archive write."""
    output_root = os.path.abspath(output_root)
    destination = os.path.abspath(destination)
    try:
        if os.path.commonpath((output_root, destination)) != output_root:
            return False
    except ValueError:
        return False
    relative = os.path.relpath(destination, output_root)
    current = output_root
    for part in relative.split(os.sep):
        current = os.path.join(current, part)
        if os.path.islink(current):
            return False
    return True


def base_record(path, root, kind, role="material"):
    relative = relpath(path, root)
    record = {
        "schema": SCHEMA,
        "role": role,
        "kind": kind,
        "source_path": relative,
        "source_uri": "input://" + relative,
        "depth": 0 if relative == "." else len(relative.split("/")) - 1,
        "unicode": {
            "non_ascii": not relative.isascii(),
            "nfc": __import__("unicodedata").normalize("NFC", relative),
            "nfd": __import__("unicodedata").normalize("NFD", relative),
        },
        "sha256": None,
        "archive_path": None,
        "status": "discovered",
    }
    try:
        info = os.lstat(path)
        record.update({
            "size": info.st_size,
            "mtime_ns": info.st_mtime_ns,
            "mtime": iso_ns(info.st_mtime_ns),
            "mode": oct(stat.S_IMODE(info.st_mode)),
            "permissions": stat.filemode(info.st_mode),
        })
    except OSError as exc:
        record["status"] = "stat_failed"
        record["error"] = str(exc)
    return record


def scan_input(root, task_policy, add_issue):
    records = []
    by_path = {}

    def visit(directory):
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError as exc:
            add_issue("error", "directory_read_failed", relpath(directory, root), str(exc),
                      "Restore read permission or supply the missing directory, then rerun.")
            return
        for entry in entries:
            path = entry.path
            relative = relpath(path, root)
            role = "control" if relative in ("case.json", "task.md") else "material"
            try:
                if entry.is_symlink():
                    record = base_record(path, root, "symlink", role)
                    record["status"] = "skipped_symlink"
                    try:
                        record["link_target"] = os.readlink(path)
                    except OSError as exc:
                        record["error"] = str(exc)
                    records.append(record)
                    by_path[relative] = record
                    add_issue("error", "symlink_not_followed", relative,
                              "Symbolic links are recorded but never followed or archived.",
                              "Replace the link with a regular file under the input root if it must be archived.")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    record = base_record(path, root, "directory", role)
                    record["status"] = "enumerated"
                    records.append(record)
                    by_path[relative] = record
                    if record["depth"] > 32:
                        add_issue("info", "deep_path", relative, "Directory depth exceeds 32; traversal continues.",
                                  "No action unless the runtime filesystem imposes a path-length limit.")
                    if record["unicode"]["non_ascii"]:
                        add_issue("info", "unicode_name", relative, "Unicode directory name retained in JSON and ZIP.",
                                  "Use a Unicode-capable filesystem when restoring.")
                    visit(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    record = base_record(path, root, "special", role)
                    record["status"] = "skipped_special_file"
                    records.append(record)
                    by_path[relative] = record
                    add_issue("error", "special_file_not_archived", relative,
                              "Only regular files are archived.", "Provide a regular-file snapshot.")
                    continue
                record = base_record(path, root, "file", role)
                if record["depth"] > 32:
                    add_issue("info", "deep_path", relative, "File depth exceeds 32; it is still processed.",
                              "No action unless the runtime filesystem imposes a path-length limit.")
                if record["unicode"]["non_ascii"]:
                    add_issue("info", "unicode_name", relative,
                              "Unicode name retained; NFC/NFD forms are recorded for portability review.",
                              "Use a Unicode-capable filesystem when restoring.")
                try:
                    record["sha256"] = sha256_file(path)
                    record["status"] = "source_hashed"
                except (OSError, PermissionError) as exc:
                    record["status"] = "source_unreadable"
                    record["error"] = str(exc)
                    add_issue("error", "source_read_failed", relative, str(exc),
                              "Fix permission/readability and rerun; no archive success is claimed for this source.")
                records.append(record)
                by_path[relative] = record
            except OSError as exc:
                record = base_record(path, root, "unknown", role)
                record["status"] = "scan_failed"
                record["error"] = str(exc)
                records.append(record)
                by_path[relative] = record
                add_issue("error", "source_scan_failed", relative, str(exc),
                          "Inspect the source and rerun; it was not silently skipped.")

    visit(root)
    for required in task_policy.get("required_sources", []):
        if required not in by_path:
            record = {
                "schema": SCHEMA, "role": "material", "kind": "missing",
                "source_path": required, "source_uri": "input://" + required,
                "sha256": None, "archive_path": None, "status": "required_source_missing",
            }
            records.append(record)
            by_path[required] = record
            add_issue("error", "required_source_missing", required,
                      "A task_policy.json required_sources entry does not exist.",
                      "Supply the exact source or correct the explicit task rule, then rerun.")
    records.sort(key=lambda item: (item["source_path"], item["kind"]))
    return records, by_path


def assign_archive_paths(records, task_policy, add_issue):
    path_map = task_policy.get("path_map", {})
    used = {}
    for record in records:
        if record["kind"] != "file" or record["role"] != "material":
            continue
        source = record["source_path"]
        requested = path_map.get(source, source)
        try:
            archive_relative = safe_archive_name(requested)
        except ValueError as exc:
            add_issue("error", "unsafe_archive_path", source, str(exc),
                      "Correct task_policy.json path_map to a safe relative path and rerun.")
            record["status"] = "invalid_archive_path"
            continue
        record["archive_path"] = "archive/" + archive_relative
        if archive_relative in used and used[archive_relative] != source:
            add_issue("error", "planned_path_collision", source,
                      "Explicit/default archive path also belongs to " + used[archive_relative],
                      "Change the explicit path_map; deterministic conflict naming will preserve both sources.")
        else:
            used[archive_relative] = source


def metadata_value(value, sidecar, locator):
    return {"value": value, "source": sidecar, "locator": locator}


def normalize_target(value):
    if not isinstance(value, str):
        return None
    return value.strip().replace("\\", "/").lstrip("./")


def apply_metadata_and_versions(records, by_path, input_root, add_issue):
    relations = []

    def add_relation(new_path, old_path, evidence, locator, verbatim):
        new_path = normalize_target(new_path)
        old_path = normalize_target(old_path)
        relation = {
            "type": "superseded_by", "old_source_path": old_path,
            "new_source_path": new_path, "evidence_source": evidence,
            "locator": locator, "verbatim": verbatim, "assertion": "explicit_administrative_record",
        }
        old_record = by_path.get(old_path)
        new_record = by_path.get(new_path)
        resolved = all(
            record and record.get("kind") == "file" and record.get("role") == "material"
            and record.get("sha256") for record in (old_record, new_record)
        )
        if not resolved:
            relation["status"] = "unresolved_target"
            add_issue("error", "version_target_unresolved", evidence,
                      "Explicit version relation did not resolve to two scanned sources: " + json.dumps(relation, ensure_ascii=False),
                      "Correct the companion record path; no filename/mtime inference is substituted.")
        else:
            relation["status"] = "explicit"
        relations.append(relation)

    def consume_row(row, sidecar, locator, json_row=False):
        target = next((row.get(key) for key in PATH_KEYS if row.get(key)), None)
        target = normalize_target(target)
        if not target:
            return
        metadata = {}
        nested = row.get("metadata")
        if isinstance(nested, dict):
            for key, value in nested.items():
                metadata[key] = metadata_value(value, sidecar, locator + ", metadata." + key)
        for key, value in row.items():
            if key in PATH_KEYS or key in VERSION_KEYS or key == "metadata":
                continue
            metadata[key] = metadata_value(value, sidecar, locator + ", column " + key if not json_row else locator + "." + key)
        if target in by_path and metadata:
            by_path[target].setdefault("metadata", {}).update(metadata)
            by_path[target]["metadata_policy"] = "explicit_companion_values_only"
        elif metadata:
            add_issue("error", "metadata_target_unresolved", sidecar,
                      "Metadata row target was not scanned: " + target,
                      "Correct the explicit companion path; values were not reassigned by filename similarity.")
        for key in VERSION_KEYS:
            if row.get(key):
                add_relation(target, row[key], sidecar, locator + ", field " + key,
                             "{}: {}".format(key, row[key]))

    for sidecar in list(records):
        if sidecar["kind"] != "file" or sidecar["role"] != "material" or not sidecar.get("sha256"):
            continue
        suffix = os.path.splitext(sidecar["source_path"])[1].lower()
        if suffix not in (".json", ".csv", ".tsv", ".md", ".txt"):
            continue
        if sidecar.get("size", 0) > 1024 * 1024:
            continue
        path = os.path.join(input_root, sidecar["source_path"])
        try:
            with open(path, "r", encoding="utf-8-sig") as handle:
                text = handle.read()
        except (OSError, UnicodeError):
            continue
        if suffix in (".csv", ".tsv"):
            try:
                reader = csv.DictReader(text.splitlines(), delimiter="\t" if suffix == ".tsv" else ",")
                for index, row in enumerate(reader, 2):
                    consume_row(row, sidecar["source_path"], "line {}".format(index))
            except csv.Error as exc:
                add_issue("warning", "companion_table_unparsed", sidecar["source_path"], str(exc),
                          "Correct the table; no metadata was inferred from the file name.")
        elif suffix == ".json":
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                value = None
            rows = value.get("records") if isinstance(value, dict) else value
            if isinstance(rows, list):
                for index, row in enumerate(rows):
                    if isinstance(row, dict):
                        consume_row(row, sidecar["source_path"], "records[{}]".format(index), True)
        else:
            subject = None
            for number, line in enumerate(text.splitlines(), 1):
                subject_match = re.match(r"^\s*(?:subject|path)\s*[:：]\s*(.+?)\s*$", line, re.I)
                if subject_match:
                    subject = subject_match.group(1)
                match = re.match(r"^\s*(supersedes|replaces)\s*[:：]\s*(.+)$", line, re.I)
                if not match:
                    match = re.match(r"^\s*(替代)\s*[:：]\s*(.+)$", line)
                if match and subject:
                    add_relation(subject, match.group(2).strip(), sidecar["source_path"],
                                 "line {}".format(number), line.strip())

    unique = []
    seen = set()
    for relation in relations:
        identity = (relation["old_source_path"], relation["new_source_path"],
                    relation["evidence_source"], relation["locator"])
        if identity not in seen:
            seen.add(identity)
            unique.append(relation)
            if relation["status"] == "explicit":
                old = by_path[relation["old_source_path"]]
                old.setdefault("superseded_by", []).append(relation)

    adjacency = {}
    for relation in unique:
        if relation["status"] == "explicit":
            adjacency.setdefault(relation["old_source_path"], set()).add(relation["new_source_path"])

    def reaches(start, target):
        pending = [start]
        seen = set()
        while pending:
            node = pending.pop()
            if node == target:
                return True
            if node in seen:
                continue
            seen.add(node)
            pending.extend(adjacency.get(node, ()))
        return False

    for relation in unique:
        if relation["status"] != "explicit":
            continue
        cyclic = relation["old_source_path"] == relation["new_source_path"] or reaches(
            relation["new_source_path"], relation["old_source_path"]
        )
        relation["topology_status"] = "cycle" if cyclic else "acyclic"
        if cyclic:
            add_issue("error", "version_relation_cycle", relation["evidence_source"],
                      "Explicit version relation participates in a cycle: {} -> {}".format(
                          relation["old_source_path"], relation["new_source_path"]),
                      "Correct the companion evidence or record a human adjudication; no edge was silently removed.")
    return unique


def mark_aliases(records):
    groups = {}
    for record in records:
        if record["kind"] == "file" and record["role"] == "material" and record.get("sha256"):
            groups.setdefault(record["sha256"], []).append(record)
    summaries = []
    for digest, group in sorted(groups.items()):
        if len(group) < 2:
            continue
        group.sort(key=lambda item: item["source_path"])
        canonical = group[0]["source_path"]
        paths = [item["source_path"] for item in group]
        for item in group:
            item["exact_alias"] = item["source_path"] != canonical
            if item["exact_alias"]:
                item["exact_alias_of"] = canonical
            else:
                item["exact_aliases"] = paths[1:]
        summaries.append({"sha256": digest, "canonical_source_path": canonical, "source_paths": paths})
    return summaries


def field_name(text, fallback):
    text = str(text).strip()
    ticked = re.findall(r"`([^`]+)`", text)
    if ticked:
        text = ticked[0]
    text = re.sub(r"^[-*+\d.\s]+", "", text).split(":", 1)[0].strip()
    return (text or fallback)[:160]


def collect_contract(node, path="output_contract", fallback="contract", out=None):
    """Defensive leaf collection for dict/list/string and nested field descriptions."""
    if out is None:
        out = []
    if isinstance(node, dict):
        for special in ("output_contract", "fields", "properties"):
            if special in node and isinstance(node[special], (dict, list)):
                return collect_contract(node[special], path + "." + special, fallback, out)
        if "name" in node and isinstance(node["name"], str) and len(node) <= 8:
            out.append({"name": node["name"], "path": path, "description": node})
            return out
        if not node:
            out.append({"name": fallback, "path": path, "description": node})
            return out
        for key, value in node.items():
            if isinstance(value, dict) and any(k in value for k in ("fields", "properties", "output_contract")):
                collect_contract(value, path + "." + str(key), str(key), out)
            elif isinstance(value, dict) and not any(k in value for k in ("name", "value", "description", "type", "required")):
                collect_contract(value, path + "." + str(key), str(key), out)
            else:
                out.append({"name": str(key), "path": path + "." + str(key), "description": value})
        return out
    if isinstance(node, list):
        if not node:
            out.append({"name": fallback, "path": path, "description": node})
        for index, value in enumerate(node):
            item_path = "{}[{}]".format(path, index)
            if isinstance(value, str):
                out.append({"name": field_name(value, fallback + "_" + str(index)),
                            "path": item_path, "description": value})
            elif isinstance(value, dict) and isinstance(value.get("name"), str):
                out.append({"name": value["name"], "path": item_path, "description": value})
            else:
                collect_contract(value, item_path, fallback + "_" + str(index), out)
        return out
    out.append({"name": field_name(node, fallback), "path": path, "description": node})
    return out


def automatic_contract_value(name):
    normalized = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    values = {
        "manifest": "manifest.jsonl", "manifest_path": "manifest.jsonl", "file_manifest": "manifest.jsonl",
        "transaction_plan": "transaction_plan.json", "plan": "transaction_plan.json",
        "operations": "operations.jsonl", "operations_log": "operations.jsonl",
        "issues": "issues.json", "restore": "RESTORE.md", "restore_instructions": "RESTORE.md",
        "recovery_instructions": "RESTORE.md", "handoff": "HANDOFF.md", "handoff_instructions": "HANDOFF.md",
        "handoff_zip": "handoff.zip", "archive_package": "handoff.zip", "archive_zip": "handoff.zip",
        "audit": "audit.json", "archive_audit": "audit.json", "qa_log": "QA_LOG.json",
        "archive_contents": "archive_contents.json", "archive_directory": "archive/",
    }
    return values.get(normalized)


def build_contract_fields(case, updates, package_path, add_issue):
    original = case.get("output_contract") if isinstance(case, dict) else None
    fields = collect_contract(original) if original is not None else []
    supplied = updates.get("contract_values", {}) if isinstance(updates, dict) else {}
    if not isinstance(supplied, dict):
        supplied = {}
    direct = {}
    mapping = {}
    used = set(CORE_FIELDS)
    for index, field in enumerate(fields):
        original_name = field["name"]
        result_key = original_name
        if result_key in CORE_FIELDS:
            add_issue("error", "contract_core_name_collision", field["path"],
                      "Contract field {} is protected and cannot replace a core result member.".format(original_name),
                      "Read contract_fields[{}]; rename the contract field for direct top-level mirroring.".format(field["path"]))
            result_key = None
        elif result_key in used:
            result_key = "{}__{}".format(original_name, hashlib.sha256(field["path"].encode("utf-8")).hexdigest()[:8])
            add_issue("warning", "contract_duplicate_name", field["path"],
                      "Duplicate leaf name mirrored as " + result_key, "Use contract_fields paths to disambiguate.")
        update = supplied.get(field["path"], supplied.get(original_name))
        if update is None:
            update = supplied.get("output_contract." + original_name)
        if update is not None:
            if isinstance(update, dict) and ("value" in update or "reason" in update):
                value = update.get("value")
                reason = update.get("reason")
                evidence = update.get("evidence", update.get("source"))
            else:
                value, reason, evidence = update, None, "agent_updates.contract_values"
            record = {"value": value, "contract_path": field["path"], "source": "agent_updates.contract_values"}
            if reason:
                record["reason"] = reason
            if evidence:
                record["evidence"] = evidence
        else:
            automatic = automatic_contract_value(original_name)
            if original_name in ("handoff_zip", "archive_package", "archive_zip") and package_path:
                automatic = package_path
            if automatic is not None:
                record = {"value": automatic, "contract_path": field["path"],
                          "source": "deterministic_generated_artifact"}
            else:
                record = {"value": None, "contract_path": field["path"],
                          "reason": "No agent_updates.contract_values entry or deterministic artifact mapping; not inferred."}
        record["description"] = field["description"]
        mapping[field["path"]] = dict(record, result_key=result_key, original_name=original_name)
        if result_key is not None:
            used.add(result_key)
            direct[result_key] = record
        if record.get("value") is None:
            add_issue("error", "contract_value_missing", field["path"], record.get("reason", "Unknown value"),
                      "Provide a sourced value in agent_updates.contract_values; do not invent an answer.")
    return original, direct, mapping


def conflict_destination(destination, digest, output_root):
    directory, filename = os.path.split(destination)
    stem, extension = os.path.splitext(filename)
    candidate = os.path.join(directory, "{}__conflict-{}{}".format(stem, digest[:16], extension))
    if not os.path.exists(candidate):
        return candidate
    if sha256_file(candidate) == digest:
        return candidate
    return os.path.join(directory, "{}__conflict-{}{}".format(stem, digest, extension))


def copy_materials(records, input_root, output_root, work_root, add_issue):
    staging = os.path.join(work_root, "staging")
    os.makedirs(staging, exist_ok=True)
    operations = []
    new_commits = []
    index = 0
    for record in records:
        if record["kind"] != "file" or record["role"] != "material":
            continue
        index += 1
        source = os.path.join(input_root, record["source_path"])
        operation = {"source_path": record["source_path"], "sha256": record.get("sha256"), "steps": []}
        operations.append(operation)
        if not record.get("sha256") or not record.get("archive_path"):
            operation["status"] = "skipped_source_unavailable"
            operation["steps"].append({"step": "stage", "before": record["status"], "after": None,
                                       "hash": record.get("sha256"), "status": "skipped_source_unavailable"})
            continue
        destination = os.path.join(output_root, record["archive_path"].replace("/", os.sep))
        if not safe_output_destination(output_root, destination):
            add_issue("error", "unsafe_destination_parent", record["source_path"],
                      "Archive destination escapes output_root or has a symlinked parent: " + record["archive_path"],
                      "Remove the symlink/unsafe path or choose a clean output directory, then rerun.")
            record["status"] = "unsafe_destination_parent"
            operation["status"] = "unsafe_destination_parent"
            continue
        if os.path.lexists(destination):
            if os.path.islink(destination) or not os.path.isfile(destination):
                add_issue("error", "destination_unsafe", record["source_path"],
                          "Destination exists and is not a regular file: " + record["archive_path"],
                          "Move the unrelated destination outside the output tree and rerun.")
                record["status"] = "destination_unsafe"
                operation["status"] = "destination_unsafe"
                continue
            try:
                existing_hash = sha256_file(destination)
            except OSError as exc:
                add_issue("error", "destination_read_failed", record["source_path"], str(exc),
                          "Fix destination permissions and rerun; it was not overwritten.")
                record["status"] = "destination_read_failed"
                operation["status"] = "destination_read_failed"
                continue
            if existing_hash == record["sha256"]:
                record["status"] = "verified"
                operation["status"] = "already_committed_identical"
                operation["steps"].append({
                    "step": "commit", "before": {"path": record["archive_path"], "sha256": existing_hash},
                    "after": {"path": record["archive_path"], "sha256": existing_hash},
                    "hash": existing_hash, "status": "already_committed_identical",
                })
                continue
            alternative = conflict_destination(destination, record["sha256"], output_root)
            original_archive_path = record["archive_path"]
            record["requested_archive_path"] = original_archive_path
            record["archive_path"] = relpath(alternative, output_root)
            record["conflict"] = {"with_archive_path": original_archive_path, "existing_sha256": existing_hash,
                                  "resolution": "deterministic_non_overwriting_alternate", "unresolved": True}
            destination = alternative
            add_issue("error", "destination_content_conflict", record["source_path"],
                      "Existing destination has different content; source preserved at " + record["archive_path"],
                      "Human review must reconcile the conflicting paths; the original destination was not overwritten.")
        before = {"path": record["archive_path"], "exists": os.path.lexists(destination)}
        if before["exists"]:
            if os.path.isfile(destination) and not os.path.islink(destination) and sha256_file(destination) == record["sha256"]:
                record["status"] = "verified"
                operation["status"] = "already_committed_identical"
                operation["steps"].append({"step": "commit", "before": before,
                                           "after": {"path": record["archive_path"], "sha256": record["sha256"]},
                                           "hash": record["sha256"], "status": "already_committed_identical"})
                continue
            add_issue("error", "deterministic_conflict_exhausted", record["source_path"],
                      "Even the full-hash conflict destination contains different content.",
                      "Preserve the unrelated file and choose a new output directory; nothing was overwritten.")
            record["status"] = "destination_conflict"
            operation["status"] = "destination_conflict"
            continue
        stage = os.path.join(staging, "{:06d}-{}.part".format(index, record["sha256"]))
        if os.path.exists(stage):
            os.unlink(stage)
        try:
            digest = hashlib.sha256()
            with open(source, "rb") as source_handle, open(stage, "xb") as stage_handle:
                while True:
                    block = source_handle.read(CHUNK)
                    if not block:
                        break
                    stage_handle.write(block)
                    digest.update(block)
                stage_handle.flush()
                os.fsync(stage_handle.fileno())
            stage_hash = digest.hexdigest()
            operation["steps"].append({"step": "stage", "before": {"source_sha256": record["sha256"]},
                                       "after": {"staging_path": relpath(stage, work_root), "sha256": stage_hash},
                                       "hash": stage_hash, "status": "staged"})
            if stage_hash != record["sha256"] or os.path.getsize(stage) != record["size"]:
                raise IOError("staging hash or size differs from scanned source")
            verified_hash = sha256_file(stage)
            operation["steps"].append({"step": "verify", "before": {"source_sha256": record["sha256"]},
                                       "after": {"staging_sha256": verified_hash}, "hash": verified_hash,
                                       "status": "verified" if verified_hash == record["sha256"] else "hash_mismatch"})
            if verified_hash != record["sha256"]:
                raise IOError("independent staging hash mismatch")
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            if os.path.lexists(destination):
                raise FileExistsError("destination appeared during staging; refusing os.replace overwrite")
            os.replace(stage, destination)
            new_commits.append({"path": destination, "before": before, "sha256": record["sha256"]})
            committed_hash = sha256_file(destination)
            if committed_hash != record["sha256"]:
                raise IOError("post-commit hash mismatch")
            record["status"] = "verified"
            operation["status"] = "committed"
            operation["steps"].append({"step": "commit", "before": before,
                                       "after": {"path": record["archive_path"], "sha256": committed_hash},
                                       "hash": committed_hash, "status": "committed"})
        except (OSError, IOError) as exc:
            if os.path.exists(stage):
                try:
                    os.unlink(stage)
                except OSError:
                    pass
            rolled_back = False
            was_new_commit = any(item["path"] == destination for item in new_commits)
            if was_new_commit and os.path.lexists(destination):
                try:
                    # The pre-commit snapshot proved absence, so even a bad new hash is ours to roll back.
                    if not os.path.islink(destination) and os.path.isfile(destination):
                        os.unlink(destination)
                        rolled_back = True
                except OSError as rollback_error:
                    add_issue("error", "rollback_failed", record["source_path"], str(rollback_error),
                              "Manual inspection required; only the new commit identified in operations may be removed.")
            record["status"] = "copy_failed"
            record["error"] = str(exc)
            operation["status"] = "rolled_back" if rolled_back else "failed_before_commit"
            operation["steps"].append({"step": "rollback", "before": {"new_commit": was_new_commit},
                                       "after": {"new_commit_removed": rolled_back}, "hash": record["sha256"],
                                       "status": "rolled_back" if rolled_back else "nothing_new_to_roll_back"})
            add_issue("error", "copy_transaction_failed", record["source_path"], str(exc),
                      "Only this run's new commit was eligible for rollback; fix the source/destination and rerun.")
    return operations, new_commits


RESTORE_TEXT = """# 独立恢复说明

本包是运行时生成的 `handoff.zip`。恢复不需要原 Skill、网络或第三方库，只需要 Python 3 标准库。

## 安全校验与解压

在校验前不要直接解压。将下列脚本保存为 `restore_check.py`，与 ZIP 放在同一目录；把 `handoff.zip` 替换为实际包名后运行 `python3 restore_check.py`。脚本拒绝绝对路径、`..`、反斜杠和重复成员，逐个读取成员以触发 CRC 检查，并对 `archive_contents.json` 列出的每个负载重算解压后 SHA-256。`archive_contents.json` 自身不列出自身哈希；有包外同名文件时还会逐字节比较，防止只信任包内自描述。

```python
import hashlib, json, pathlib, sys, zipfile
package = pathlib.Path("handoff.zip")
with zipfile.ZipFile(package) as z:
    names = z.namelist()
    assert len(names) == len(set(names)), "duplicate members"
    for name in names:
        p = pathlib.PurePosixPath(name)
        assert name and not name.startswith("/") and "\\\\" not in name
        assert ":" not in p.parts[0], "unsafe drive/ADS prefix"
        assert all(x not in ("", ".", "..") for x in p.parts)
    envelope = json.loads(z.read("archive_contents.json"))
    outside = package.parent / "archive_contents.json"
    if outside.exists():
        assert outside.read_bytes() == z.read("archive_contents.json")
    for item in envelope["members"]:
        h, size = hashlib.sha256(), 0
        with z.open(item["path"]) as f:  # EOF triggers CRC without loading a large member
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
                size += len(block)
        assert h.hexdigest() == item["sha256"], item["path"]
        assert size == item["size"], item["path"]
    expected = {x["path"] for x in envelope["members"]} | {"archive_contents.json"}
    assert set(names) == expected, "unlisted or missing member"
    z.extractall(package.parent / "restored")
print("CRC, paths, sizes and payload SHA-256 verified")
```

`manifest.jsonl` 另将每个 `source_path` 映射到 `archive_path`，记录源 SHA-256、大小、mtime、权限、别名及有原文 locator 的版本关系。恢复后可对照它再次核验 `restored/archive/` 中文件。

## 可迁移边界

- ZIP 使用安全相对路径；源路径是证据键，归档路径可能对反斜杠、控制字符和 `%` 作确定性的百分号编码，映射以清单为准。
- ZIP 条目的时间规范化为 1980-01-01，权限规范化为 `0600`，以保证重跑包字节收敛；原始 mtime 和权限只保存在清单，恢复不会自动还原它们。macOS 的 NFD/NFC、大小写折叠及 Windows 保留名仍可能要求人工检查。
- 恢复的是已提交文件及说明，不证明源设备此后未变化，不执行云上传、异地副本、加密、保留期限或长期保存策略。
- 若结果为 `partial`，必须先读 `issues.json` 与 `failures_and_recovery`；缺源、冲突或包校验失败不能被恢复步骤“修复”为完成。
"""

HANDOFF_TEXT = """# 归档交接

这是事务化归档交接包。先阅读 `RESTORE.md`，再用 `manifest.jsonl` 与 `archive_contents.json` 做独立校验；不要依据文件名判断版本或重复。

- `archive/`：每个可读实际材料的独立归档副本；相同内容的异名文件以 `exact_alias` 关联，但所有源路径和映射均保留。
- `manifest.jsonl`：控制文件、目录、普通文件、符号链接/缺失项的逐项记录。只有伴随表明确给出的元数据进入 `metadata`；`superseded_by` 必须带行政备注原文与 locator。
- `archive_contents.json`：ZIP 负载成员的大小与 SHA-256，以及自成员校验边界。
- 包外 `operations.jsonl`、`issues.json`、`audit.json` 和 `result.json` 提供本次操作、失败恢复、幂等和合同状态。

接手人应在另一目录执行恢复说明中的标准库校验。不要把“ZIP 已生成”等同于“任务 complete”；状态取决于源扫描、冲突、合同字段和包校验。该包不声称完成外部云上传或长期保存。
"""


def build_zip(output_root, work_root, records, add_issue):
    payload = []
    for record in records:
        if record["kind"] == "file" and record["role"] == "material" and record["status"] == "verified" and record.get("archive_path"):
            payload.append(record["archive_path"])
    payload.extend(["manifest.jsonl", "RESTORE.md", "HANDOFF.md"])
    payload = sorted(set(payload))
    members = []
    for relative in payload:
        path = os.path.join(output_root, relative.replace("/", os.sep))
        if not safe_zip_member(relative) or not os.path.isfile(path):
            raise IOError("unsafe or missing ZIP payload: " + relative)
        members.append({"path": relative, "size": os.path.getsize(path), "sha256": sha256_file(path)})
    envelope = {
        "format": SCHEMA + "/zip-contents", "self_member": "archive_contents.json",
        "self_verification": "CRC is checked; compare this member byte-for-byte with the external archive_contents.json when available.",
        "members": members,
    }
    envelope_path = os.path.join(output_root, "archive_contents.json")
    write_json(envelope_path, envelope)
    envelope_bytes = open(envelope_path, "rb").read()
    stage = os.path.join(work_root, "staging", "handoff.zip.part")
    if os.path.exists(stage):
        os.unlink(stage)
    with zipfile.ZipFile(stage, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for relative in payload:
            info = zipfile.ZipInfo(relative, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o600 << 16
            with open(os.path.join(output_root, relative.replace("/", os.sep)), "rb") as source, archive.open(info, "w") as target:
                shutil.copyfileobj(source, target, CHUNK)
        info = zipfile.ZipInfo("archive_contents.json", (1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 3
        info.external_attr = 0o600 << 16
        archive.writestr(info, envelope_bytes)
    verification = verify_zip_file(stage, envelope, envelope_bytes, records)
    if not verification["ok"]:
        raise IOError("internal ZIP verification failed: " + json.dumps(verification["failures"], ensure_ascii=False))
    digest = sha256_file(stage)
    destination = os.path.join(output_root, "handoff.zip")
    package_status = "committed"
    if os.path.exists(destination):
        if sha256_file(destination) == digest:
            os.unlink(stage)
            package_status = "already_committed_identical"
        else:
            destination = os.path.join(output_root, "handoff__conflict-{}.zip".format(digest[:16]))
            add_issue("error", "handoff_package_conflict", "handoff.zip",
                      "Existing handoff.zip differs; deterministic alternate package selected.",
                      "Reconcile packages manually; no existing package was overwritten.")
            if os.path.exists(destination):
                if sha256_file(destination) == digest:
                    os.unlink(stage)
                    package_status = "already_committed_identical"
                else:
                    raise IOError("deterministic package conflict destination has different content")
            else:
                os.replace(stage, destination)
    else:
        os.replace(stage, destination)
    if package_status == "committed" and sha256_file(destination) != digest:
        os.unlink(destination)
        raise IOError("package post-commit hash mismatch; new package rolled back")
    return {
        "path": relpath(destination, output_root), "sha256": digest, "size": os.path.getsize(destination),
        "compression": "ZIP_DEFLATED", "member_count": len(payload) + 1,
        "operation": package_status, "verification": verification,
    }


def verify_zip_file(package, envelope, envelope_bytes, records):
    failures = []
    expected = {item["path"]: item for item in envelope["members"]}
    try:
        with zipfile.ZipFile(package, "r") as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                failures.append("duplicate ZIP members")
            for name in names:
                if not safe_zip_member(name):
                    failures.append("unsafe member: " + name)
            if set(names) != set(expected) | {"archive_contents.json"}:
                failures.append("ZIP member set differs from archive_contents")
            for name in names:
                try:
                    digest = hashlib.sha256()
                    size = 0
                    with archive.open(name, "r") as member:
                        while True:
                            block = member.read(CHUNK)
                            if not block:
                                break
                            size += len(block)
                            digest.update(block)
                    if name == "archive_contents.json":
                        with archive.open(name, "r") as member:
                            if member.read() != envelope_bytes:
                                failures.append("archive_contents self member differs")
                    elif name in expected:
                        item = expected[name]
                        if digest.hexdigest() != item["sha256"] or size != item["size"]:
                            failures.append("member hash/size mismatch: " + name)
                except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                    failures.append("CRC/read failure {}: {}".format(name, exc))
            for record in records:
                if record["kind"] == "file" and record["role"] == "material" and record.get("archive_path") and record["status"] == "verified":
                    name = record["archive_path"]
                    if name not in names:
                        failures.append("archived source absent from ZIP: " + record["source_path"])
                    elif name in expected and expected[name]["sha256"] != record["sha256"]:
                        failures.append("source/archive/ZIP hash mismatch: " + record["source_path"])
    except (OSError, zipfile.BadZipFile) as exc:
        failures.append("ZIP open failed: " + str(exc))
    return {"ok": not failures, "crc_and_decompressed_sha256": not failures,
            "safe_relative_paths": not any("member" in failure and "unsafe" in failure for failure in failures),
            "failures": failures}


def minimal_result(case_id, status, message):
    return {
        "case_id": case_id, "status": status, "sources": [], "uncertainties": [message],
        "change_records": [], "failures_and_recovery": [{"status": status, "detail": message,
        "recovery": "Correct the runtime paths/permissions and rerun."}], "contract_fields": {},
    }


def run(args):
    input_root = os.path.abspath(args.input)
    work_root = os.path.abspath(args.work)
    output_root = os.path.abspath(args.output)
    os.makedirs(work_root, exist_ok=True)
    os.makedirs(output_root, exist_ok=True)
    if not os.path.isdir(input_root):
        write_json(os.path.join(output_root, "result.json"),
                   minimal_result("unknown_case", "blocked", "Input directory does not exist or is not a directory: " + input_root))
        return 2

    issues = []
    issue_keys = set()

    def add_issue(severity, code, source_path, detail, recovery):
        identity = (severity, code, source_path, detail)
        if identity not in issue_keys:
            issue_keys.add(identity)
            issues.append({"severity": severity, "code": code, "source_path": source_path,
                           "detail": detail, "recovery": recovery})

    case_path = os.path.join(input_root, "case.json")
    case = read_json(case_path)
    if not isinstance(case, dict):
        case = {}
        add_issue("error", "case_json_unreadable", "case.json", "Missing, malformed, or non-object case.json.",
                  "Provide valid UTF-8 JSON; output_contract cannot be invented.")
    case_id = case.get("case_id", case.get("id", "unknown_case"))
    if case_id == "unknown_case":
        add_issue("error", "case_id_missing", "case.json", "Neither case_id nor id is available.",
                  "Provide the case identifier in case.json.")
    task_path = os.path.join(input_root, "task.md")
    if not os.path.isfile(task_path):
        add_issue("warning", "task_md_missing", "task.md", "Task instructions were not found.",
                  "Supply task.md; default source-preserving layout is not a substitute for task rules.")

    updates_path = os.path.join(work_root, "agent_updates.json")
    updates = read_json(updates_path, {})
    if not isinstance(updates, dict):
        updates = {}
        add_issue("error", "agent_updates_invalid", "agent_updates.json", "Expected a JSON object.",
                  "Correct qa, contract_values, uncertainties and change_records; answers are not auto-filled.")
    policy_path = os.path.join(work_root, "task_policy.json")
    task_policy = read_json(policy_path, {})
    if not isinstance(task_policy, dict):
        task_policy = {}
        add_issue("error", "task_policy_invalid", "task_policy.json", "Expected a JSON object.",
                  "Correct explicit path_map and required_sources rules.")
    if set(task_policy) - {"path_map", "required_sources", "rationale"}:
        add_issue("warning", "task_policy_unknown_keys", "task_policy.json", "Only path_map, required_sources and rationale are interpreted.",
                  "Do not assume other policy keys have an effect.")

    original_contract = case.get("output_contract")
    early_original, early_direct, early_mapping = build_contract_fields(case, updates, None, add_issue)
    early = minimal_result(case_id, "partial", "Run in progress; scan and transaction results are not final yet.")
    early.update({"output_contract": early_original, "contract_fields": early_mapping, **early_direct})
    write_json(os.path.join(output_root, "result.json"), early)

    previous_manifest_path = os.path.join(output_root, "manifest.jsonl")
    previous_manifest_present = os.path.isfile(previous_manifest_path)
    records, by_path = scan_input(input_root, task_policy, add_issue)
    assign_archive_paths(records, task_policy, add_issue)
    relations = apply_metadata_and_versions(records, by_path, input_root, add_issue)
    aliases = mark_aliases(records)
    write_jsonl(previous_manifest_path, records)

    planned = []
    for record in records:
        if record["kind"] == "file" and record["role"] == "material":
            planned.append({"source_path": record["source_path"], "sha256": record.get("sha256"),
                            "destination": record.get("archive_path"),
                            "action": "stage_verify_commit" if record.get("sha256") and record.get("archive_path") else "record_failure_only"})
    plan = {
        "format": SCHEMA + "/plan", "state": "planned", "input_root": input_root,
        "work_root": work_root, "output_root": output_root,
        "directory_policy": "Explicit work/task_policy.json path_map first; otherwise preserve source-relative paths.",
        "conflict_policy": "Never overwrite. Identical content is already_committed_identical; different content uses a deterministic full-content-hash-derived alternate and remains an unresolved conflict.",
        "rollback_policy": "On transaction failure remove only files newly committed by this run with the expected hash; never remove pre-existing identical content.",
        "planned_operations": planned,
    }
    write_json(os.path.join(output_root, "transaction_plan.json"), plan)
    operations, new_commits = copy_materials(records, input_root, output_root, work_root, add_issue)
    write_jsonl(os.path.join(output_root, "operations.jsonl"), operations)
    # Rewrite the stable, final manifest after all archive paths and statuses are known.
    write_jsonl(previous_manifest_path, records)
    atomic_bytes(os.path.join(output_root, "RESTORE.md"), RESTORE_TEXT.encode("utf-8"))
    atomic_bytes(os.path.join(output_root, "HANDOFF.md"), HANDOFF_TEXT.encode("utf-8"))
    write_json(os.path.join(output_root, "issues.json"), issues)

    package = None
    try:
        package = build_zip(output_root, work_root, records, add_issue)
    except (OSError, IOError, zipfile.BadZipFile) as exc:
        add_issue("error", "handoff_package_failed", "handoff.zip", str(exc),
                  "Inspect staging/ZIP verification and regenerate; status cannot be complete without a verified package.")

    material = [r for r in records if r["kind"] == "file" and r["role"] == "material"]
    hashed = [r for r in material if r.get("sha256")]
    verified = [r for r in material if r["status"] == "verified" and r.get("archive_path")]
    one_to_one = len({r["source_path"] for r in verified}) == len(verified) and len({r["archive_path"] for r in verified}) == len(verified) and len(verified) == len(hashed)
    rerun_converged = None
    if previous_manifest_present:
        rerun_converged = all(op.get("status") == "already_committed_identical" for op in operations) and bool(package) and package["operation"] == "already_committed_identical"
        if not rerun_converged:
            add_issue("error", "rerun_not_converged", "operations.jsonl",
                      "A prior manifest existed but this run created/changed content instead of converging to identical commits.",
                      "Inspect operations and conflict records; do not claim idempotence.")
    plan["state"] = "committed" if not any(issue["severity"] == "error" for issue in issues) else "partial"
    write_json(os.path.join(output_root, "transaction_plan.json"), plan)
    write_json(os.path.join(output_root, "issues.json"), issues)

    original, direct_contract, contract_mapping = build_contract_fields(case, updates, package["path"] if package else None, add_issue)
    unresolved_contracts = sum(1 for item in contract_mapping.values() if item.get("value") is None)
    audit = {
        "format": SCHEMA + "/audit", "state": "audited",
        "counts": {"material_regular_files": len(material), "source_hashed": len(hashed),
                   "verified_archive_files": len(verified), "exact_alias_groups": len(aliases),
                   "explicit_version_relations": len([r for r in relations if r["status"] == "explicit"]),
                   "operations_committed": sum(op.get("status") == "committed" for op in operations),
                   "operations_already_identical": sum(op.get("status") == "already_committed_identical" for op in operations),
                   "errors": sum(i["severity"] == "error" for i in issues),
                   "contract_fields": len(contract_mapping), "contract_values_unresolved": unresolved_contracts},
        "source_to_archive_one_to_one": one_to_one,
        "rerun": {"previous_manifest_present": previous_manifest_present, "converged": rerun_converged,
                  "new_source_commits_this_run": sum(op.get("status") == "committed" for op in operations)},
        "package": package,
        "external_verification_required": "Run verify.py independently; internal package verification does not replace it.",
        "limitations": ["No cloud upload or retention policy is performed.", "ZIP timestamps/permissions are normalized; originals remain only in manifest."],
    }
    write_json(os.path.join(output_root, "audit.json"), audit)
    qa = {
        "format": SCHEMA + "/qa", "agent_qa": updates.get("qa", []),
        "automated_checks": {"source_to_archive_one_to_one": one_to_one,
                             "package_generated_and_internally_verified": bool(package and package["verification"]["ok"]),
                             "rerun_converged": rerun_converged},
        "note": "Agent QA is preserved, not invented. Automated checks do not answer task-specific questions.",
    }
    write_json(os.path.join(output_root, "QA_LOG.json"), qa)
    write_json(os.path.join(output_root, "issues.json"), issues)

    sources = []
    for record in records:
        if record["kind"] in ("file", "symlink", "missing"):
            sources.append({"source_path": record["source_path"], "source_uri": record["source_uri"],
                            "role": record["role"], "sha256": record.get("sha256"),
                            "archive_path": record.get("archive_path"), "status": record["status"]})
    changes = [{"source_path": op["source_path"], "status": op["status"],
                "steps": op.get("steps", [])} for op in operations]
    supplied_changes = updates.get("change_records", [])
    if isinstance(supplied_changes, list):
        changes.extend(supplied_changes)
    uncertainties = [{"code": issue["code"], "source_path": issue["source_path"], "detail": issue["detail"]}
                     for issue in issues if issue["severity"] in ("warning", "error")]
    supplied_uncertainties = updates.get("uncertainties", [])
    if isinstance(supplied_uncertainties, list):
        uncertainties.extend(supplied_uncertainties)
    elif supplied_uncertainties:
        uncertainties.append(supplied_uncertainties)
    failures = [issue for issue in issues if issue["severity"] == "error"]
    status = "partial" if failures or not one_to_one or not package or not package["verification"]["ok"] or rerun_converged is False else "complete"
    result = {
        "case_id": case_id, "status": status, "output_contract": original,
        "artifacts": {"manifest": "manifest.jsonl", "transaction_plan": "transaction_plan.json",
                      "operations": "operations.jsonl", "issues": "issues.json", "restore": "RESTORE.md",
                      "handoff": "HANDOFF.md", "archive_contents": "archive_contents.json",
                      "audit": "audit.json", "qa_log": "QA_LOG.json",
                      "handoff_zip": package["path"] if package else None},
        "archive": {"directory": "archive/", "package": package,
                    "source_to_archive_one_to_one": one_to_one},
        "sources": sources, "uncertainties": uncertainties, "change_records": changes,
        "failures_and_recovery": failures, "version_relations": relations,
        "exact_aliases": aliases, "contract_fields": contract_mapping,
    }
    # Core members always win over contract field names.
    for key, value in direct_contract.items():
        if key not in CORE_FIELDS:
            result[key] = value
    write_json(os.path.join(output_root, "result.json"), result)
    return 0 if status == "complete" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        return run(args)
    except Exception as exc:  # Last-resort honest artifact; traceback remains on stderr.
        try:
            output_root = os.path.abspath(args.output)
            os.makedirs(output_root, exist_ok=True)
            write_json(os.path.join(output_root, "result.json"),
                       minimal_result("unknown_case", "partial", "Unhandled workflow failure: " + repr(exc)))
        except Exception:
            pass
        print("archive.py failed: " + repr(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
