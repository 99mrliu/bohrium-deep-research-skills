#!/usr/bin/env python3
"""Deterministic, stdlib-only audit and repair for document-library cases.

The input tree is never modified.  Mutating operations are accepted only through
an explicit validated plan and are resolved beneath the work mirror.
"""
from __future__ import annotations

import argparse
import copy
import csv
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys

TOOL_VERSION = "1.0.0"
CONTROL_NAMES = {"case.json", "task.md"}
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
SUPPORTED_OPS = {
    "copy", "restore", "move", "alias", "write_text", "json_patch",
    "rebuild_index", "version_link",
}


class AuditError(Exception):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AuditError(f"cannot read JSON {path}: {exc}") from exc


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temp, path)


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


def issue(code, message, op_id=None, path=None, recovery=None):
    item = {"code": code, "message": message, "severity": "issue"}
    if op_id is not None:
        item["operation_id"] = op_id
    if path is not None:
        item["path"] = path
    if recovery:
        item["recovery"] = recovery
    return item


def resolved(path):
    return Path(path).expanduser().resolve(strict=False)


def is_within(child, parent):
    try:
        return os.path.commonpath([str(child), str(parent)]) == str(parent)
    except (ValueError, OSError):
        return False


def disjoint(a, b):
    a, b = resolved(a), resolved(b)
    return not is_within(a, b) and not is_within(b, a)


def guard_output(path, input_root):
    target = resolved(path)
    if is_within(target, resolved(input_root)):
        raise AuditError(f"refusing to write inside read-only input: {target}")


def safe_path(root, relative):
    """Return a non-escaping path; reject absolute, parent and symlink escapes."""
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise AuditError("path must be a non-empty string without NUL")
    if "\\" in relative:
        raise AuditError(f"backslash paths are not accepted: {relative!r}")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
        raise AuditError(f"unsafe relative path: {relative!r}")
    root = resolved(root)
    cursor = root
    for part in pure.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise AuditError(f"symlink path component is not accepted: {relative!r}")
    candidate = root.joinpath(*pure.parts)
    target = candidate.resolve(strict=False)
    if not is_within(target, root):
        raise AuditError(f"path escapes its allowed root: {relative!r}")
    return candidate


def relative(path, root):
    return Path(path).resolve(strict=False).relative_to(resolved(root)).as_posix()


def file_record(path, root):
    path = Path(path)
    st = path.lstat()
    record = {
        "path": relative(path, root),
        "type": "file",
        "bytes": st.st_size,
        "mode": f"{stat.S_IMODE(st.st_mode):04o}",
        "readable": os.access(path, os.R_OK),
        "sha256": None,
        "hash_status": "pending",
    }
    try:
        with open(path, "rb"):
            pass
        record["sha256"] = digest_file(path)
        record["hash_status"] = "ok"
        record["readable"] = True
    except OSError as exc:
        record["hash_status"] = "error"
        record["error"] = str(exc)
        record["readable"] = False
    return record


def scan_tree(root):
    root = resolved(root)
    files, directories, problems = [], [], []
    if not root.is_dir():
        raise AuditError(f"input is not a directory: {root}")
    root_stat = root.lstat()
    directories.append({"path": ".", "mode": f"{stat.S_IMODE(root_stat.st_mode):04o}", "readable": os.access(root, os.R_OK)})
    def walk_error(exc):
        problems.append(issue("directory_read_failed", str(exc)))

    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False, onerror=walk_error):
        current_path = Path(current)
        kept = []
        for name in sorted(dirnames):
            path = current_path / name
            if path.is_symlink():
                problems.append(issue("symlink_skipped", "directory symlink was not followed", path=relative(path, root)))
            else:
                kept.append(name)
                try:
                    st = path.lstat()
                    directories.append({
                        "path": relative(path, root), "mode": f"{stat.S_IMODE(st.st_mode):04o}",
                        "readable": os.access(path, os.R_OK),
                    })
                except OSError as exc:
                    problems.append(issue("stat_failed", str(exc), path=relative(path, root)))
        dirnames[:] = kept
        for name in sorted(filenames):
            path = current_path / name
            rel = relative(path, root)
            if path.is_symlink():
                problems.append(issue("symlink_skipped", "file symlink was not hashed or mirrored", path=rel))
                continue
            if not path.is_file():
                problems.append(issue("special_file_skipped", "not a regular file", path=rel))
                continue
            try:
                record = file_record(path, root)
                record["role"] = "control" if rel in CONTROL_NAMES else "material"
                files.append(record)
                if record["hash_status"] != "ok":
                    problems.append(issue("unreadable_file", record.get("error", "hash failed"), path=rel))
            except OSError as exc:
                problems.append(issue("stat_failed", str(exc), path=rel))
    files.sort(key=lambda item: item["path"])
    directories.sort(key=lambda item: item["path"])
    return files, directories, problems


def duplicate_groups(files):
    groups = {}
    for record in files:
        if record.get("role") == "material" and record.get("sha256"):
            groups.setdefault(record["sha256"], []).append(record["path"])
    return [
        {"sha256": digest, "paths": sorted(paths), "detection": "sha256_only"}
        for digest, paths in sorted(groups.items()) if len(paths) > 1
    ]


def load_case(input_root):
    path = resolved(input_root) / "case.json"
    if not path.is_file():
        return {}, [issue("missing_case_json", "case.json is absent; case_id and output_contract are unknown")]
    try:
        value = read_json(path)
        if not isinstance(value, dict):
            return {}, [issue("invalid_case_json", "case.json must contain an object")]
        return value, []
    except AuditError as exc:
        return {}, [issue("invalid_case_json", str(exc))]


def command_inventory(args):
    input_root = resolved(args.input)
    guard_output(args.output, input_root)
    files, directories, problems = scan_tree(input_root)
    case, case_issues = load_case(input_root)
    problems.extend(case_issues)
    inventory = {
        "schema": "literature-annotation-audit/inventory-v1",
        "tool_version": TOOL_VERSION,
        "input_root": str(input_root),
        "case_id": case.get("case_id", case.get("id")),
        "files": files,
        "directories": directories,
        "duplicates": duplicate_groups(files),
        "issues": problems,
        "policy": {
            "source_access": "read_only",
            "duplicate_rule": "Only equal SHA-256 content is a duplicate; names and similarity are insufficient.",
            "version_rule": "Only explicit evidence-backed administrative relations are authoritative.",
        },
    }
    atomic_json(args.output, inventory)
    print(json.dumps({"status": "partial" if problems else "ok", "files": len(files), "duplicates": len(inventory["duplicates"]), "output": str(args.output)}, ensure_ascii=False))
    return 0


def inventory_map(inventory):
    return {item["path"]: item for item in inventory.get("files", [])}


def validate_hash(value):
    return isinstance(value, str) and bool(HASH_RE.fullmatch(value))


def evidence_with_text(evidence, input_root):
    if not isinstance(evidence, dict):
        raise AuditError("evidence must be an object")
    required = ("source_path", "line_start", "line_end", "quote")
    if any(key not in evidence for key in required):
        raise AuditError("evidence requires source_path, line_start, line_end and quote")
    if not isinstance(evidence["line_start"], int) or not isinstance(evidence["line_end"], int):
        raise AuditError("evidence line numbers must be integers")
    start, end = evidence["line_start"], evidence["line_end"]
    if start < 1 or end < start:
        raise AuditError("invalid evidence line range")
    path = safe_path(input_root, evidence["source_path"])
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.readlines()
    if end > len(lines):
        raise AuditError("evidence line range exceeds source file")
    captured = "".join(lines[start - 1:end])
    quote = evidence["quote"]
    if not isinstance(quote, str) or not quote or quote not in captured:
        raise AuditError("evidence quote is not present verbatim in the cited lines")
    normalized = dict(evidence)
    normalized["captured_text"] = captured
    normalized["source_sha256"] = digest_file(path)
    return normalized


def normalize_operation(raw, index, input_root, inv_map):
    if not isinstance(raw, dict):
        raise AuditError("operation must be an object")
    op = copy.deepcopy(raw)
    op_id = op.get("op_id", f"op-{index:04d}")
    if not isinstance(op_id, str) or op_id in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._-]+", op_id):
        raise AuditError("op_id must be a non-navigation name containing only letters, digits, dot, underscore or hyphen")
    op["op_id"] = op_id
    kind = op.get("op")
    if kind not in SUPPORTED_OPS:
        raise AuditError(f"unsupported operation: {kind!r}")
    for key in ("source", "target", "alias_path", "from", "to"):
        if key in op:
            safe_path(input_root, op[key])  # syntax and absolute/parent checks; root checked again on apply
    if kind in {"copy", "move"}:
        if "source" not in op or "target" not in op or not validate_hash(op.get("expected_source_sha256")):
            raise AuditError(f"{kind} requires source, target and expected_source_sha256")
        source_record = inv_map.get(op["source"])
        if not source_record:
            raise AuditError(f"source is absent from inventory: {op['source']}")
        if source_record.get("sha256") != op["expected_source_sha256"]:
            raise AuditError("expected_source_sha256 does not match the inventoried source")
    elif kind == "restore":
        if "source" not in op or "target" not in op or not validate_hash(op.get("expected_source_sha256")):
            raise AuditError("restore requires source, target and expected_source_sha256")
        source_record = inv_map.get(op["source"])
        if not source_record or source_record.get("sha256") != op["expected_source_sha256"]:
            raise AuditError("restore source or expected hash does not match inventory")
    elif kind == "alias":
        if "alias_id" not in op or "target" not in op or "alias_path" not in op:
            raise AuditError("alias requires alias_id, target and alias_path")
        op["evidence"] = evidence_with_text(op.get("evidence"), input_root)
    elif kind == "write_text":
        if "target" not in op or not isinstance(op.get("content"), str):
            raise AuditError("write_text requires target and string content")
        if PurePosixPath(op["target"]).suffix.lower() not in {".json", ".jsonl", ".md", ".txt", ".csv"}:
            raise AuditError("write_text only supports .json, .jsonl, .md, .txt and .csv")
        validate_text_format(op["target"], op["content"])
        if "expected_target_sha256" in op and not validate_hash(op["expected_target_sha256"]):
            raise AuditError("expected_target_sha256 must be a SHA-256 hex digest")
    elif kind == "json_patch":
        if "target" not in op or not validate_hash(op.get("expected_target_sha256")):
            raise AuditError("json_patch requires target and expected_target_sha256")
        if not isinstance(op.get("updates"), list) or not op["updates"]:
            raise AuditError("json_patch requires a non-empty updates list")
        for update in op["updates"]:
            if not isinstance(update, dict) or not isinstance(update.get("path"), list) or not update["path"]:
                raise AuditError("each JSON patch update requires a non-empty object-key path")
            if not all(isinstance(part, str) and part for part in update["path"]) or "value" not in update:
                raise AuditError("JSON patch paths contain object keys only and require value")
    elif kind == "rebuild_index":
        if "target" not in op or PurePosixPath(op["target"]).suffix.lower() not in {".json", ".jsonl"}:
            raise AuditError("rebuild_index target must end in .json or .jsonl")
        if "expected_target_sha256" in op and not validate_hash(op["expected_target_sha256"]):
            raise AuditError("expected_target_sha256 must be a SHA-256 hex digest")
    elif kind == "version_link":
        if op.get("relation") not in {"supersedes", "predecessor_of", "version_of"}:
            raise AuditError("version_link relation must be supersedes, predecessor_of or version_of")
        if "from" not in op or "to" not in op:
            raise AuditError("version_link requires from and to")
        if op.get("authority") != "administrative":
            raise AuditError("version_link requires authority='administrative'")
        op["evidence"] = evidence_with_text(op.get("evidence"), input_root)
        if op["from"] == op["to"]:
            raise AuditError("a version cannot relate to itself")
    return op


def validate_text_format(path, content):
    suffix = PurePosixPath(path).suffix.lower()
    try:
        if suffix == ".json":
            json.loads(content)
        elif suffix == ".jsonl":
            for number, line in enumerate(content.splitlines(), 1):
                if line.strip():
                    json.loads(line)
        elif suffix == ".csv":
            list(csv.reader(content.splitlines()))
    except (json.JSONDecodeError, csv.Error) as exc:
        raise AuditError(f"invalid text format for {path}: {exc}") from exc


def detect_version_conflicts(operations):
    links = [op for op in operations if op["op"] == "version_link"]
    pairs, graph = {}, {}
    problems = []
    blocked = set()
    for op in links:
        if op["relation"] == "supersedes":
            newer, older = op["from"], op["to"]
        elif op["relation"] == "predecessor_of":
            newer, older = op["to"], op["from"]
        else:
            continue
        if (older, newer) in pairs:
            problems.append(issue("version_conflict", "contradictory administrative supersedes relations; neither was applied", op_id=op["op_id"]))
            blocked.add(op["op_id"])
            blocked.add(pairs[(older, newer)])
        pairs[(newer, older)] = op["op_id"]
        graph.setdefault(newer, []).append((older, op["op_id"]))
    # Any directed supersedes cycle is administratively inconsistent, not just A<->B.
    state, stack = {}, []

    def visit(node):
        state[node] = 1
        stack.append(node)
        for child, op_id in sorted(graph.get(node, [])):
            if state.get(child, 0) == 0:
                visit(child)
            elif state.get(child) == 1:
                cycle = stack[stack.index(child):] + [child]
                problems.append(issue("version_conflict", "cyclic administrative supersedes relations: " + " -> ".join(cycle), op_id=op_id))
                for start, end in zip(cycle, cycle[1:]):
                    blocked.add(pairs[(start, end)])
        stack.pop()
        state[node] = 2

    for node in sorted(graph):
        if state.get(node, 0) == 0:
            visit(node)
    return problems, blocked


def command_plan(args):
    input_root = resolved(args.input)
    guard_output(args.output, input_root)
    inventory = read_json(args.inventory)
    if resolved(inventory.get("input_root", input_root)) != input_root:
        raise AuditError("inventory input_root does not match --input")
    raw = read_json(args.plan)
    if not isinstance(raw, dict) or not isinstance(raw.get("operations"), list):
        raise AuditError("raw plan must be an object containing an operations list")
    inv_map = inventory_map(inventory)
    operations, problems = [], list(inventory.get("issues", []))
    seen = set()
    for index, raw_op in enumerate(raw["operations"], 1):
        op_id = raw_op.get("op_id", f"op-{index:04d}") if isinstance(raw_op, dict) else f"op-{index:04d}"
        try:
            op = normalize_operation(raw_op, index, input_root, inv_map)
            if op["op_id"] in seen:
                raise AuditError("duplicate op_id")
            seen.add(op["op_id"])
            operations.append(op)
        except (AuditError, OSError, UnicodeError) as exc:
            problems.append(issue("operation_rejected", str(exc), op_id=op_id, recovery="Correct the plan explicitly; no part of this operation was applied."))
    conflicts, blocked = detect_version_conflicts(operations)
    problems.extend(conflicts)
    if blocked:
        operations = [op for op in operations if op["op_id"] not in blocked]
    case_id = raw.get("case_id", inventory.get("case_id"))
    if inventory.get("case_id") is not None and case_id != inventory.get("case_id"):
        problems.append(issue("case_id_mismatch", "plan case_id differs from inventory; all operations were withheld until corrected"))
        operations = []
    normalized = {
        "schema": "literature-annotation-audit/plan-v1",
        "tool_version": TOOL_VERSION,
        "case_id": case_id,
        "input_root": str(input_root),
        "operations": operations,
        "issues": problems,
        "duplicates": inventory.get("duplicates", []),
        "policy": "Unsupported or ambiguous operations are issues, never guesses.",
    }
    normalized["plan_sha256"] = digest_bytes(canonical({k: v for k, v in normalized.items() if k != "plan_sha256"}).encode("utf-8"))
    atomic_json(args.output, normalized)
    print(json.dumps({"status": "partial" if problems else "ok", "operations": len(operations), "issues": len(problems), "output": str(args.output)}, ensure_ascii=False))
    return 0


def require_plan(plan, input_root):
    if plan.get("schema") != "literature-annotation-audit/plan-v1" or not isinstance(plan.get("operations"), list):
        raise AuditError("apply requires output from the plan subcommand")
    if resolved(plan.get("input_root", "")) != input_root:
        raise AuditError("plan input_root does not match --input")
    if not validate_hash(plan.get("plan_sha256")):
        raise AuditError("validated plan lacks plan_sha256")
    actual = digest_bytes(canonical({key: value for key, value in plan.items() if key != "plan_sha256"}).encode("utf-8"))
    if actual != plan["plan_sha256"]:
        raise AuditError("validated plan hash mismatch; rerun the plan subcommand after edits")


def ensure_same_hash(path, expected, label):
    actual = digest_file(path)
    if actual != expected:
        raise AuditError(f"{label} hash conflict: expected {expected}, got {actual}")


def text_diff(before_path, before, after_path, after):
    if before is None and after is None:
        return None
    before_text = "" if before is None else before.decode("utf-8")
    after_text = "" if after is None else after.decode("utf-8")
    return "".join(difflib.unified_diff(
        before_text.splitlines(keepends=True), after_text.splitlines(keepends=True),
        fromfile=before_path, tofile=after_path,
    ))


def make_diff(before_path, before, after_path, after):
    try:
        diff = text_diff(before_path, before, after_path, after)
        return {"format": "unified", "text": diff}
    except UnicodeDecodeError:
        return {"format": "hash_only", "reason": "non-UTF-8 or binary content"}



def write_mirror_file(path, data, expected_target=None):
    """Return (changed, before_bytes). Existing unexpected content is never replaced."""
    if path.exists():
        before = path.read_bytes()
        if before == data:
            return False, before
        actual = digest_bytes(before)
        if expected_target is None:
            raise AuditError(f"overwrite protection: target exists ({actual}); provide expected_target_sha256 in a revised plan")
        if actual != expected_target:
            raise AuditError(f"overwrite protection: expected target {expected_target}, got {actual}")
        path.write_bytes(data)
        return True, before
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True, None


def mirror_input(input_root, work_root):
    mirror = work_root / "repaired_library"
    if mirror.is_symlink() or not is_within(resolved(mirror), work_root):
        raise AuditError("repaired_library must be a real directory confined to --work")
    records = []
    files, _, scan_issues = scan_tree(input_root)
    # Unreadable/symlink entries are skipped and recorded by the final source scan;
    # readable, unrelated materials can still be repaired into an honest partial.
    for record in files:
        if record.get("role") != "material" or not record.get("sha256"):
            continue
        source = safe_path(input_root, record["path"])
        target = safe_path(mirror, record["path"])
        if target.exists():
            if digest_file(target) != record["sha256"]:
                records.append({"path": record["path"], "state": "existing_modified_preserved"})
            else:
                records.append({"path": record["path"], "state": "already_mirrored"})
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        records.append({"path": record["path"], "state": "copied", "sha256": record["sha256"]})
    return mirror, records


def apply_json_patch(path, updates):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise AuditError("json_patch target root must be an object")
    updated = copy.deepcopy(data)
    for update in updates:
        cursor = updated
        for part in update["path"][:-1]:
            if part not in cursor or not isinstance(cursor[part], dict):
                raise AuditError(f"JSON patch parent path does not identify an object: {update['path']}")
            cursor = cursor[part]
        key = update["path"][-1]
        exists = key in cursor
        if "expected_exists" in update and exists != update["expected_exists"]:
            raise AuditError(f"JSON patch existence conflict at {update['path']}")
        if exists and "expected" in update and cursor[key] != update["expected"]:
            raise AuditError(f"JSON patch value conflict at {update['path']}")
        if not exists and "expected" in update:
            raise AuditError(f"JSON patch expected a value but key is absent at {update['path']}")
        cursor[key] = update["value"]
    return (json.dumps(updated, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def index_payload(mirror, target, versions, aliases):
    files, directories, problems = scan_tree(mirror)
    target_rel = relative(target, mirror)
    for record in files:
        record.pop("role", None)
    files = [record for record in files if record["path"] != target_rel]
    return {
        "schema": "literature-annotation-audit/library-index-v1",
        "files": files,
        "directories": directories,
        "aliases": aliases,
        "version_relations": versions,
        "issues": problems,
        "semantic_answers": "not_inferred",
    }


def command_apply(args):
    input_root = resolved(args.input)
    work_root = resolved(args.work)
    output_root = resolved(args.output_dir)
    if not disjoint(input_root, work_root):
        raise AuditError("--work and --input must be disjoint")
    guard_output(output_root, input_root)
    plan = read_json(args.plan)
    require_plan(plan, input_root)
    output_root.mkdir(parents=True, exist_ok=True)
    report_path = output_root / "apply_report.json"
    previous_report = read_json(report_path) if report_path.exists() else None
    previous_after = {}
    if previous_report and previous_report.get("plan_sha256") == plan.get("plan_sha256"):
        previous_after = {record.get("operation_id"): record.get("after_sha256") for record in previous_report.get("operations", [])}
    mirror, mirror_records = mirror_input(input_root, work_root)
    versions, aliases = [], []
    records, run_issues, recovery = [], [], []
    backup_payloads = {}
    for op in plan["operations"]:
        op_id = op["op_id"]
        kind = op["op"]
        before_path = after_path = None
        before = after = None
        rec = {"operation_id": op_id, "op": kind, "status": "pending"}
        try:
            if kind in {"copy", "restore"}:
                source_root = mirror if kind == "copy" else input_root
                source = safe_path(source_root, op["source"])
                target = safe_path(mirror, op["target"])
                ensure_same_hash(source, op["expected_source_sha256"], "source")
                data = source.read_bytes()
                changed, before = write_mirror_file(target, data)
                before_path, after_path = f"before/{op['target']}", f"after/{op['target']}"
                after = data
                rec.update({"source": op["source"], "target": op["target"], "changed": changed})
                if changed:
                    recovery.append({"operation_id": op_id, "kind": "created", "path": op["target"], "before_sha256": digest_bytes(before) if before is not None else None, "backup_path": None})
            elif kind == "move":
                source, target = safe_path(mirror, op["source"]), safe_path(mirror, op["target"])
                if not source.exists() and target.exists():
                    ensure_same_hash(target, op["expected_source_sha256"], "already moved target")
                    rec.update({"source": op["source"], "target": op["target"], "changed": False, "state": "already_applied"})
                else:
                    ensure_same_hash(source, op["expected_source_sha256"], "source")
                    if target.exists():
                        raise AuditError("move target exists; refusing overwrite")
                    before = source.read_bytes()
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source.rename(target)
                    after = target.read_bytes()
                    rec.update({"source": op["source"], "target": op["target"], "changed": True})
                    recovery.append({"operation_id": op_id, "kind": "moved", "source": op["source"], "target": op["target"], "sha256": op["expected_source_sha256"]})
                before_path, after_path = f"before/{op['source']}", f"after/{op['target']}"
            elif kind == "alias":
                target = safe_path(mirror, op["target"])
                if not target.is_file():
                    raise AuditError("alias target is not a regular file in the work mirror")
                alias_path = safe_path(mirror, op["alias_path"])
                pointer = {
                    "schema": "literature-annotation-audit/alias-v1", "alias_id": op["alias_id"],
                    "target": op["target"], "target_sha256": digest_file(target), "evidence": op["evidence"],
                    "implementation": "UTF-8 JSON pointer; no symlink",
                }
                data = (json.dumps(pointer, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
                changed, before = write_mirror_file(alias_path, data, op.get("expected_target_sha256"))
                before_path, after_path = f"before/{op['alias_path']}", f"after/{op['alias_path']}"
                after = data
                rec.update({"alias_path": op["alias_path"], "target": op["target"], "changed": changed})
                aliases.append({k: pointer[k] for k in ("alias_id", "target", "target_sha256", "evidence")})
                if changed:
                    recovery.append({"operation_id": op_id, "kind": "created" if before is None else "overwritten", "path": op["alias_path"], "before_sha256": digest_bytes(before) if before is not None else None, "backup_path": None})
            elif kind == "write_text":
                target = safe_path(mirror, op["target"])
                data = op["content"].encode("utf-8")
                changed, before = write_mirror_file(target, data, op.get("expected_target_sha256"))
                before_path, after_path = f"before/{op['target']}", f"after/{op['target']}"
                after = data
                rec.update({"target": op["target"], "changed": changed})
                if changed:
                    recovery.append({"operation_id": op_id, "kind": "created" if before is None else "overwritten", "path": op["target"], "before_sha256": digest_bytes(before) if before is not None else None, "backup_path": None})
            elif kind == "json_patch":
                target = safe_path(mirror, op["target"])
                actual_hash = digest_file(target)
                if actual_hash != op["expected_target_sha256"] and previous_after.get(op_id) == actual_hash:
                    rec.update({"target": op["target"], "changed": False, "state": "already_applied"})
                else:
                    ensure_same_hash(target, op["expected_target_sha256"], "JSON patch target")
                    before = target.read_bytes()
                    data = apply_json_patch(target, op["updates"])
                    changed, original = write_mirror_file(target, data, op["expected_target_sha256"])
                    before = original
                    before_path, after_path = f"before/{op['target']}", f"after/{op['target']}"
                    after = data
                    rec.update({"target": op["target"], "changed": changed})
                    if changed:
                        recovery.append({"operation_id": op_id, "kind": "overwritten", "path": op["target"], "before_sha256": digest_bytes(before), "backup_path": None})
            elif kind == "rebuild_index":
                target = safe_path(mirror, op["target"])
                # Create the parent before scanning so first-run and replay indexes agree.
                target.parent.mkdir(parents=True, exist_ok=True)
                payload = index_payload(mirror, target, versions, aliases)
                if op["target"].endswith(".jsonl"):
                    text = "".join(canonical(record) + "\n" for record in payload["files"])
                else:
                    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
                data = text.encode("utf-8")
                changed, before = write_mirror_file(target, data, op.get("expected_target_sha256"))
                before_path, after_path = f"before/{op['target']}", f"after/{op['target']}"
                after = data
                rec.update({"target": op["target"], "changed": changed})
                if changed:
                    recovery.append({"operation_id": op_id, "kind": "created" if before is None else "overwritten", "path": op["target"], "before_sha256": digest_bytes(before) if before is not None else None, "backup_path": None})
            elif kind == "version_link":
                for key in ("from", "to"):
                    path = safe_path(mirror, op[key])
                    if not path.is_file():
                        raise AuditError(f"version endpoint is absent from work mirror: {op[key]}")
                relation = {
                    "from": op["from"], "to": op["to"], "relation": op["relation"],
                    "authority": "administrative", "evidence": op["evidence"],
                }
                if relation not in versions:
                    versions.append(relation)
                rec.update({"from": op["from"], "to": op["to"], "relation": op["relation"], "changed": False, "state": "recorded"})
            rec["status"] = "applied"
            rec["diff"] = make_diff(before_path, before, after_path, after) if (before is not None or after is not None) else None
            if rec.get("changed"):
                rec["before_sha256"] = digest_bytes(before) if before is not None else None
                rec["after_sha256"] = digest_bytes(after) if after is not None else None
                if before is not None and kind != "move":
                    backup_payloads[op_id] = before
            records.append(rec)
        except (AuditError, OSError, UnicodeError, json.JSONDecodeError) as exc:
            rec["status"] = "conflict"
            rec["changed"] = False
            records.append(rec)
            run_issues.append(issue("operation_conflict", str(exc), op_id=op_id, recovery="No automatic resolution. Inspect the conflict, revise hashes/paths explicitly, or use recovery_manifest.json."))
    # Preserve exact pre-overwrite bytes under a content-addressed work-only path.
    record_by_id = {record["operation_id"]: record for record in records}
    for entry in recovery:
        record = record_by_id.get(entry["operation_id"], {})
        entry["after_sha256"] = record.get("after_sha256")
        payload = backup_payloads.get(entry["operation_id"])
        if entry["kind"] == "overwritten" and payload is not None:
            backup_rel = f"recovery_backups/{digest_bytes(payload)}/{entry['operation_id']}"
            backup_path = safe_path(work_root, backup_rel)
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            if backup_path.exists():
                ensure_same_hash(backup_path, digest_bytes(payload), "existing recovery backup")
            else:
                backup_path.write_bytes(payload)
            entry["backup_path"] = backup_rel
            entry["backup_sha256"] = digest_bytes(payload)
            entry["recovery_note"] = "Rollback quarantines the current file and restores these exact pre-overwrite bytes."
    source_files, _, source_scan_issues = scan_tree(input_root)
    all_issues = list(plan.get("issues", [])) + run_issues + source_scan_issues
    changed_count = sum(1 for record in records if record.get("changed"))
    report_path = output_root / "apply_report.json"
    manifest_path = output_root / "recovery_manifest.json"
    changes_path = output_root / "change_records.jsonl"
    audit_path = output_root / "library_audit.json"
    # Idempotent replay retains the original evidence instead of erasing it with a no-op report.
    if changed_count == 0 and not run_issues and report_path.exists() and manifest_path.exists():
        previous = read_json(report_path)
        if previous.get("plan_sha256") == plan["plan_sha256"]:
            print(json.dumps({"status": previous.get("status"), "changed": 0, "replayed": True, "output": str(report_path)}, ensure_ascii=False))
            return 0
    status = "partial" if all_issues or any(r["status"] != "applied" for r in records) else "complete"
    report = {
        "schema": "literature-annotation-audit/apply-v1", "tool_version": TOOL_VERSION,
        "case_id": plan.get("case_id"), "plan_sha256": plan["plan_sha256"], "status": status,
        "work_mirror": str(mirror), "mirror_records": mirror_records,
        "operations": records, "issues": all_issues, "changed_count": changed_count,
        "source_files_after": source_files, "version_relations": versions, "aliases": aliases,
    }
    manifest = {
        "schema": "literature-annotation-audit/recovery-v1", "case_id": plan.get("case_id"),
        "work_mirror": str(mirror), "rollback_command": "audit_library.py rollback --work <WORK> --manifest <MANIFEST> --output <REPORT>",
        "entries": list(reversed(recovery)),
        "clean_room_recovery": "Discard only a disposable work mirror, then rerun inventory, plan and apply from unchanged input.",
    }
    audit = {
        "schema": "literature-annotation-audit/library-audit-v1", "case_id": plan.get("case_id"),
        "duplicates": plan.get("duplicates", []), "version_relations": versions, "aliases": aliases,
        "issues": all_issues, "repaired_library": str(mirror),
    }
    atomic_json(report_path, report)
    atomic_json(manifest_path, manifest)
    atomic_json(audit_path, audit)
    atomic_text(changes_path, "".join(canonical(record) + "\n" for record in records if record.get("changed")))
    atomic_text(output_root / "changes.md", changes_markdown(report))
    print(json.dumps({"status": status, "changed": changed_count, "issues": len(all_issues), "output": str(report_path)}, ensure_ascii=False))
    return 0


def changes_markdown(report):
    lines = ["# Change records", "", f"Status: **{report['status']}**", "", "| Operation | Action | Target | Changed | Before SHA256 | After SHA256 |", "|---|---|---|---|---|---|"]
    for rec in report["operations"]:
        target = rec.get("alias_path") if rec.get("op") == "alias" else rec.get("target", rec.get("from", ""))
        lines.append(f"| {rec['operation_id']} | {rec['op']} | {target} | {rec.get('changed', False)} | {rec.get('before_sha256', '')} | {rec.get('after_sha256', '')} |")
    lines.extend(["", "Machine-readable unified diffs are embedded in `apply_report.json` and `change_records.jsonl`.", ""])
    return "\n".join(lines)


def command_rollback(args):
    work_root = resolved(args.work)
    manifest = read_json(args.manifest)
    mirror = resolved(manifest.get("work_mirror", work_root / "repaired_library"))
    if not is_within(mirror, work_root):
        raise AuditError("manifest work mirror escapes --work")
    guard_output(args.output, mirror)
    reports = []
    for entry in manifest.get("entries", []):
        item = {"operation_id": entry.get("operation_id"), "status": "pending"}
        try:
            kind = entry["kind"]
            if kind == "moved":
                source, target = safe_path(mirror, entry["source"]), safe_path(mirror, entry["target"])
                ensure_same_hash(target, entry["sha256"], "rollback target")
                if source.exists():
                    raise AuditError("rollback source already exists")
                source.parent.mkdir(parents=True, exist_ok=True)
                target.rename(source)
                item.update({"status": "rolled_back", "restored": entry["source"]})
            elif kind in {"created", "overwritten"}:
                path = safe_path(mirror, entry["path"])
                backup = None
                if kind == "overwritten":
                    if not entry.get("backup_path"):
                        raise AuditError("overwrite rollback lacks an exact backup")
                    backup = safe_path(work_root, entry["backup_path"])
                    ensure_same_hash(backup, entry["backup_sha256"], "rollback backup")
                destination = None
                if path.exists():
                    if entry.get("after_sha256"):
                        ensure_same_hash(path, entry["after_sha256"], "rollback current file")
                    destination = safe_path(work_root, f"rollback_quarantine/{entry['operation_id']}/{entry['path']}")
                    if destination.exists():
                        raise AuditError("rollback quarantine destination exists")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    path.rename(destination)
                if kind == "overwritten":
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup, path)
                    ensure_same_hash(path, entry["before_sha256"], "restored file")
                    item.update({"status": "rolled_back", "restored": entry["path"], "backup_sha256": entry["backup_sha256"]})
                else:
                    item.update({"status": "quarantined" if destination else "already_absent"})
                if destination:
                    item["quarantine"] = str(destination)
            reports.append(item)
        except (AuditError, OSError) as exc:
            item.update({"status": "conflict", "message": str(exc)})
            reports.append(item)
    result = {"schema": "literature-annotation-audit/rollback-v1", "operations": reports, "status": "partial" if any(r["status"] == "conflict" for r in reports) else "complete"}
    atomic_json(args.output, result)
    print(json.dumps({"status": result["status"], "output": str(args.output)}, ensure_ascii=False))
    return 0


def source_comparison(before_files, after_files):
    before = {r["path"]: r for r in before_files}
    after = {r["path"]: r for r in after_files}
    changed = []
    for path in sorted(before.keys() & after.keys()):
        fields = {key: (before[path].get(key), after[path].get(key)) for key in ("sha256", "mode", "readable") if before[path].get(key) != after[path].get(key)}
        if fields:
            changed.append({"path": path, "differences": fields})
    return {
        "unchanged": not changed and before.keys() == after.keys(),
        "changed": changed, "missing": sorted(before.keys() - after.keys()), "added": sorted(after.keys() - before.keys()),
    }


def command_verify(args):
    input_root = resolved(args.input)
    guard_output(args.output, input_root)
    baseline = read_json(args.inventory)
    report = read_json(args.apply_report)
    if resolved(baseline.get("input_root", "")) != input_root:
        raise AuditError("inventory input_root does not match --input")
    current_files, directories, scan_issues = scan_tree(input_root)
    comparison = source_comparison(baseline.get("files", []), current_files)
    before_dirs = {item["path"]: item for item in baseline.get("directories", [])}
    after_dirs = {item["path"]: item for item in directories}
    directory_changes = [path for path in sorted(before_dirs.keys() & after_dirs.keys()) if any(before_dirs[path].get(key) != after_dirs[path].get(key) for key in ("mode", "readable"))]
    directory_changes.extend(sorted(before_dirs.keys() ^ after_dirs.keys()))
    comparison["directory_changes"] = sorted(set(directory_changes))
    comparison["unchanged"] = comparison["unchanged"] and not directory_changes
    mirror = resolved(report.get("work_mirror", ""))
    work_root = resolved(args.work)
    problems = list(scan_issues)
    if not is_within(mirror, work_root):
        problems.append(issue("work_mirror_escape", "apply report work mirror is outside --work"))
        work_files, work_directories = [], []
    elif not mirror.is_dir():
        problems.append(issue("missing_work_mirror", "repaired_library is absent"))
        work_files, work_directories = [], []
    else:
        work_files, work_directories, work_issues = scan_tree(mirror)
        problems.extend(work_issues)
    if not comparison["unchanged"]:
        problems.append(issue("source_modified", "source hashes, permissions, readability or file set changed"))
    last_writers = {}
    for rec in report.get("operations", []):
        target = rec.get("alias_path") if rec.get("op") == "alias" else rec.get("target")
        if rec.get("changed") and target and rec.get("after_sha256"):
            last_writers[target] = rec["after_sha256"]
    for target, expected in sorted(last_writers.items()):
        path = safe_path(mirror, target)
        if not path.is_file():
            problems.append(issue("missing_changed_file", "changed target is absent", path=target))
        elif digest_file(path) != expected:
            problems.append(issue("changed_hash_mismatch", "final work file differs from last change record", path=target))
    changes_file = Path(args.apply_report).parent / "change_records.jsonl"
    if changes_file.exists():
        try:
            for line in changes_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    json.loads(line)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            problems.append(issue("invalid_change_records", str(exc)))
    manifest_file = Path(args.apply_report).parent / "recovery_manifest.json"
    if not manifest_file.exists():
        problems.append(issue("missing_recovery_manifest", "recovery_manifest.json is absent"))
    else:
        try:
            manifest = read_json(manifest_file)
            for entry in manifest.get("entries", []):
                if entry.get("kind") == "overwritten":
                    backup = safe_path(work_root, entry.get("backup_path"))
                    if not backup.is_file():
                        problems.append(issue("missing_recovery_backup", "exact pre-overwrite backup is absent", path=entry.get("backup_path")))
                    elif digest_file(backup) != entry.get("backup_sha256"):
                        problems.append(issue("recovery_backup_hash_mismatch", "exact pre-overwrite backup hash differs", path=entry.get("backup_path")))
        except (AuditError, OSError, json.JSONDecodeError) as exc:
            problems.append(issue("invalid_recovery_manifest", str(exc)))
    result = {
        "schema": "literature-annotation-audit/verification-v1", "tool_version": TOOL_VERSION,
        "status": "pass" if not problems else "fail", "source_comparison": comparison,
        "work_mirror": str(mirror), "work_files": work_files, "work_directories": work_directories,
        "issues": problems,
        "checks": ["source_sha256_mode_readability_and_file_set", "work_mirror_confinement", "last_writer_hashes", "change_records_jsonl_parse", "exact_overwrite_backup_hashes"],
    }
    atomic_json(args.output, result)
    print(json.dumps({"status": result["status"], "issues": len(problems), "output": str(args.output)}, ensure_ascii=False))
    return 0


def command_deliver(args):
    """Copy the verified mirror to output without deleting or overwriting changes."""
    input_root = resolved(args.input)
    work_root = resolved(args.work)
    output_root = resolved(args.output_dir)
    if not disjoint(input_root, work_root) or not disjoint(work_root, output_root) or not disjoint(input_root, output_root):
        raise AuditError("input, work and output must be pairwise disjoint for delivery")
    guard_output(output_root, input_root)
    verification = read_json(args.verification)
    if verification.get("status") != "pass":
        raise AuditError("delivery requires a passing verification report")
    report = read_json(args.apply_report)
    mirror = resolved(report.get("work_mirror", ""))
    if not is_within(mirror, work_root) or not mirror.is_dir():
        raise AuditError("apply report does not identify a mirror inside --work")
    files, directories, problems = scan_tree(mirror)
    if problems:
        raise AuditError("work mirror has unreadable or unsafe entries: " + canonical(problems))
    destination = output_root / "repaired_library"
    if destination.is_symlink() or not is_within(resolved(destination), output_root):
        raise AuditError("delivery repaired_library must be a real directory confined to output")
    copies = []
    for record in files:
        source = safe_path(mirror, record["path"])
        target = safe_path(destination, record["path"])
        if target.exists():
            ensure_same_hash(target, record["sha256"], "existing delivery")
            copies.append({"path": record["path"], "sha256": record["sha256"], "state": "already_delivered"})
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            ensure_same_hash(target, record["sha256"], "delivered copy")
            copies.append({"path": record["path"], "sha256": record["sha256"], "state": "copied"})
    delivery_path = output_root / "delivery.json"
    if copies and all(item["state"] == "already_delivered" for item in copies) and delivery_path.exists():
        previous = read_json(delivery_path)
        previous_files = [{"path": item.get("path"), "sha256": item.get("sha256")} for item in previous.get("files", [])]
        current_files = [{"path": item["path"], "sha256": item["sha256"]} for item in copies]
        if previous.get("source_mirror") == str(mirror) and previous_files == current_files:
            print(json.dumps({"status": previous.get("status"), "files": len(copies), "replayed": True, "repaired_library": str(destination)}, ensure_ascii=False))
            return 0
    delivery = {
        "schema": "literature-annotation-audit/delivery-v1", "tool_version": TOOL_VERSION,
        "case_id": report.get("case_id"), "status": "complete", "repaired_library": str(destination),
        "source_mirror": str(mirror), "files": copies, "source_verification": "pass",
    }
    atomic_json(delivery_path, delivery)
    print(json.dumps({"status": "complete", "files": len(copies), "repaired_library": str(destination)}, ensure_ascii=False))
    return 0


def contract_fields(contract):
    """Return [(name, descriptor)] for common list, mapping and JSON-schema forms."""
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append((item, {}))
            elif isinstance(item, dict) and isinstance(item.get("name", item.get("field")), str):
                result.append((item.get("name", item.get("field")), item))
        return result
    if not isinstance(contract, dict):
        return []
    if "fields" in contract:
        return contract_fields(contract["fields"])
    if "properties" in contract and isinstance(contract["properties"], dict):
        return [(str(name), descriptor) for name, descriptor in contract["properties"].items()]
    excluded = {"$schema", "title", "description", "type", "required", "additionalProperties"}
    return [(name, descriptor) for name, descriptor in contract.items() if name not in excluded]


def descriptor_type(descriptor):
    if isinstance(descriptor, str) and descriptor in {"array", "object", "string", "boolean", "integer", "number", "null"}:
        return descriptor
    if not isinstance(descriptor, dict):
        return None
    kind = descriptor.get("type")
    if isinstance(kind, list):
        return next((item for item in kind if item != "null"), kind[0] if kind else None)
    return kind


def default_for(descriptor):
    if isinstance(descriptor, dict) and "default" in descriptor:
        return copy.deepcopy(descriptor["default"])
    kind = descriptor_type(descriptor)
    return {"array": [], "object": {}, "string": "", "boolean": False, "integer": 0, "number": 0}.get(kind)


def adapt_type(value, descriptor):
    kind = descriptor_type(descriptor)
    if kind == "array" and not isinstance(value, list):
        return [value]
    if kind == "object" and isinstance(value, list):
        return {"items": value}
    if kind == "string" and not isinstance(value, str):
        return canonical(value)
    if kind == "boolean":
        return bool(value)
    return value


def question_records(case, question_results_path, input_root):
    questions = case.get("questions", case.get("searches", []))
    if isinstance(questions, dict):
        questions = [dict(value, id=key) if isinstance(value, dict) else {"id": key, "question": value} for key, value in questions.items()]
    if not isinstance(questions, list):
        return [], [issue("invalid_questions", "questions/searches must be a list or object")]
    supplied = {}
    problems = []
    if question_results_path:
        raw = read_json(question_results_path)
        entries = raw.get("questions", raw) if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            raise AuditError("question results must be a list or an object with questions list")
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get("question_id"):
                problems.append(issue("invalid_question_result", "question result lacks question_id"))
                continue
            try:
                if entry.get("status") == "answered":
                    if not entry.get("evidence"):
                        raise AuditError("answered question requires evidence")
                    entry = copy.deepcopy(entry)
                    entry["evidence"] = [evidence_with_text(item, input_root) for item in entry["evidence"]]
                supplied[entry["question_id"]] = entry
            except (AuditError, OSError, UnicodeError) as exc:
                problems.append(issue("question_result_rejected", str(exc)))
    results = []
    for index, question in enumerate(questions, 1):
        if isinstance(question, dict):
            qid = str(question.get("id", question.get("question_id", f"question-{index:04d}")))
            text = question.get("question", question.get("query", question.get("text")))
        else:
            qid, text = f"question-{index:04d}", str(question)
        if qid in supplied:
            results.append(supplied[qid])
        else:
            results.append({"question_id": qid, "question": text, "status": "insufficient_evidence", "answer": None, "evidence": [], "uncertainty": "No evidence-backed answer was supplied; no semantic answer was inferred."})
    return results, problems


def command_result(args):
    input_root = resolved(args.input)
    guard_output(args.output, input_root)
    case, case_issues = load_case(input_root)
    inventory = read_json(args.inventory) if args.inventory else {"files": [], "duplicates": [], "issues": []}
    plan = read_json(args.plan) if args.plan else {"operations": [], "issues": []}
    report = read_json(args.apply_report) if args.apply_report else None
    verification = read_json(args.verification) if args.verification else None
    recovery = read_json(args.recovery) if args.recovery else None
    delivery = read_json(args.delivery) if args.delivery else None
    questions, question_issues = question_records(case, args.question_results, input_root)
    for question in questions:
        if question.get("status") != "answered":
            question_issues.append(issue("question_unanswered", "Question remains unanswered with honest uncertainty.", path=question.get("question_id"), recovery="Supply an answer only with verbatim, validated source evidence."))
    issues = case_issues + list(inventory.get("issues", [])) + list(plan.get("issues", [])) + question_issues
    if report:
        # Inventory issues are already carried into plan; avoid duplicating them.
        issues.extend(report.get("issues", [])[len(plan.get("issues", [])):] if report.get("issues", [])[:len(plan.get("issues", []))] == plan.get("issues", []) else report.get("issues", []))
    if verification:
        issues.extend(verification.get("issues", []))
    missing_run = []
    if report is None:
        missing_run.append("apply")
    if verification is None:
        missing_run.append("verification")
    if delivery is None:
        missing_run.append("delivery")
    for name in missing_run:
        issues.append(issue("stage_not_run", f"{name} has not run; this is an honest partial result"))
    failed_ops = any(op.get("status") != "applied" for op in (report or {}).get("operations", []))
    status = "partial" if issues or failed_ops or missing_run else "complete"
    if verification and verification.get("status") != "pass":
        status = "partial"
    case_id = case.get("case_id", case.get("id", inventory.get("case_id", plan.get("case_id"))))
    work_files = (verification or {}).get("work_files", [])
    versions = (report or {}).get("version_relations", [])
    aliases = (report or {}).get("aliases", [])
    changes = [op for op in (report or {}).get("operations", []) if op.get("changed")]
    contract = case.get("output_contract")
    fields = contract_fields(contract)
    if not fields:
        fields = [(name, {}) for name in ("status", "summary", "files", "version_relations", "aliases", "issues", "questions", "change_records", "recovery")]
        issues.append(issue("missing_output_contract", "output_contract was absent; standard audit fields were used"))
        status = "partial"
    values = {
        "status": status,
        "state": status,
        "summary": f"{len(work_files)} work files; {len(changes)} changed operations; {len(versions)} version relations; {len(issues)} issues.",
        "files": work_files,
        "file_inventory": work_files,
        "inventory": work_files,
        "library": {"repaired_library": (delivery or {}).get("repaired_library", (report or {}).get("work_mirror")), "files": work_files, "duplicates": inventory.get("duplicates", [])},
        "sources": inventory.get("files", []),
        "evidence": versions + aliases,
        "version_relations": versions,
        "versions": versions,
        "aliases": aliases,
        "duplicates": inventory.get("duplicates", []),
        "issues": issues,
        "errors": issues,
        "uncertainty": issues,
        "questions": questions,
        "answers": questions,
        "change_records": changes,
        "changes": changes,
        "operations": (report or {}).get("operations", []),
        "recovery": recovery or {"entries": [], "status": "not_available"},
        "verification": verification,
        "delivery": delivery or {"status": "not_available"},
        "metadata": case.get("metadata"),
        "artifacts": {"repaired_library": (delivery or {}).get("repaired_library", (report or {}).get("work_mirror")), "inventory": args.inventory, "plan": args.plan, "apply_report": args.apply_report, "verification": args.verification, "delivery": args.delivery},
    }
    result = {"case_id": case_id}
    unpopulated = []
    for name, descriptor in fields:
        if name == "case_id":
            continue
        if name in values and values[name] is not None:
            result[name] = adapt_type(values[name], descriptor)
        else:
            result[name] = default_for(descriptor)
            unpopulated.append(name)
    # Preserve case_id even when it is also a declared contract field.
    if "case_id" in dict(fields):
        result["case_id"] = case_id
    if case_id is None:
        issues.append(issue("missing_case_id", "case.json has no case_id or id; result case_id remains null"))
        status = "partial"
    if unpopulated:
        issues.append(issue("unpopulated_contract_fields", "Unknown or unavailable fields were not guessed: " + ", ".join(unpopulated)))
        status = "partial"
    for key in ("status", "state"):
        if key in result:
            result[key] = status
    if "summary" in result:
        result["summary"] = f"{len(work_files)} work files; {len(changes)} changed operations; {len(versions)} version relations; {len(issues)} issues."
    result["_audit"] = {
        "schema": "literature-annotation-audit/result-v1", "tool_version": TOOL_VERSION,
        "status": status, "unpopulated_contract_fields": unpopulated,
        "issues": issues, "semantic_answers_inferred": False,
        "note": "Unknown contract fields stay empty/null and are listed, never filled with guesses.",
    }
    atomic_json(args.output, result)
    print(json.dumps({"status": status, "contract_fields": len(fields), "unpopulated": unpopulated, "output": str(args.output)}, ensure_ascii=False))
    return 0


def command_contract(args):
    result = read_json(args.result)
    input_root = resolved(args.input)
    case, problems = load_case(input_root)
    fields = contract_fields(case.get("output_contract"))
    missing = [name for name, _ in fields if name not in result]
    if "case_id" not in result:
        missing.append("case_id")
    if missing:
        problems.append(issue("missing_contract_fields", ", ".join(missing)))
    expected_id = case.get("case_id", case.get("id"))
    if expected_id is not None and result.get("case_id") != expected_id:
        problems.append(issue("case_id_mismatch", "result case_id differs from case.json"))
    output = {"status": "pass" if not problems else "fail", "required_fields": ["case_id"] + [name for name, _ in fields if name != "case_id"], "missing": missing, "issues": problems}
    if args.output:
        guard_output(args.output, input_root)
        atomic_json(args.output, output)
    print(json.dumps(output, ensure_ascii=False))
    return 0 if not problems else 1


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=TOOL_VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    inv = sub.add_parser("inventory", help="hash and inspect the read-only input")
    inv.add_argument("--input", required=True)
    inv.add_argument("--output", required=True)
    inv.set_defaults(func=command_inventory)
    plan = sub.add_parser("plan", help="validate an explicit JSON repair plan")
    plan.add_argument("--input", required=True)
    plan.add_argument("--inventory", required=True)
    plan.add_argument("--plan", required=True, help="raw plan JSON")
    plan.add_argument("--output", required=True)
    plan.set_defaults(func=command_plan)
    apply_p = sub.add_parser("apply", help="apply a validated plan to the work mirror only")
    apply_p.add_argument("--input", required=True)
    apply_p.add_argument("--work", required=True)
    apply_p.add_argument("--plan", required=True, help="validated plan JSON")
    apply_p.add_argument("--output-dir", required=True)
    apply_p.set_defaults(func=command_apply)
    verify = sub.add_parser("verify", help="verify source immutability and final work hashes")
    verify.add_argument("--input", required=True)
    verify.add_argument("--work", required=True)
    verify.add_argument("--inventory", required=True)
    verify.add_argument("--apply-report", required=True)
    verify.add_argument("--output", required=True)
    verify.set_defaults(func=command_verify)
    deliver = sub.add_parser("deliver", help="copy a verified mirror to output/repaired_library")
    deliver.add_argument("--input", required=True)
    deliver.add_argument("--work", required=True)
    deliver.add_argument("--apply-report", required=True)
    deliver.add_argument("--verification", required=True)
    deliver.add_argument("--output-dir", required=True)
    deliver.set_defaults(func=command_deliver)
    rollback = sub.add_parser("rollback", help="explicitly reverse recorded work-only operations")
    rollback.add_argument("--work", required=True)
    rollback.add_argument("--manifest", required=True)
    rollback.add_argument("--output", required=True)
    rollback.set_defaults(func=command_rollback)
    result = sub.add_parser("result", aliases=["contract-result"], help="build case_id + dynamic output_contract result")
    result.add_argument("--input", required=True)
    result.add_argument("--inventory")
    result.add_argument("--plan")
    result.add_argument("--apply-report")
    result.add_argument("--verification")
    result.add_argument("--recovery")
    result.add_argument("--delivery")
    result.add_argument("--question-results")
    result.add_argument("--output", required=True)
    result.set_defaults(func=command_result)
    contract = sub.add_parser("contract", help="check an existing result against case output_contract")
    contract.add_argument("--input", required=True)
    contract.add_argument("--result", required=True)
    contract.add_argument("--output")
    contract.set_defaults(func=command_contract)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except AuditError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
