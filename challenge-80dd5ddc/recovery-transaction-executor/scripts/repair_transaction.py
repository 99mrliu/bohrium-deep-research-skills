#!/usr/bin/env python3
"""Reversible, journaled document-library repair transactions (stdlib only)."""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

VERSION = "1.0.0"
SCHEMA_VERSION = 1
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class UsageError(Exception):
    pass


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise UsageError("cannot read JSON %s: %s" % (path, exc))
    if not isinstance(value, dict):
        raise UsageError("JSON object required: %s" % path)
    return value


def fsync_directory(path):
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        # Atomic replace is still used on filesystems without directory fsync.
        pass


def atomic_write_bytes(path, data):
    parent = os.path.dirname(path)
    if not os.path.isdir(parent):
        raise UsageError("parent directory does not exist: %s" % parent)
    fd, temporary = tempfile.mkstemp(prefix=".repair-transaction-", dir=parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        fsync_directory(parent)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def atomic_write_json(path, value):
    atomic_write_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def atomic_copy(source, target):
    parent = os.path.dirname(target)
    if not os.path.isdir(parent):
        raise UsageError("parent directory does not exist: %s" % parent)
    fd, temporary = tempfile.mkstemp(prefix=".repair-copy-", dir=parent)
    os.close(fd)
    try:
        shutil.copy2(source, temporary)
        with open(temporary, "rb") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        fsync_directory(parent)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def absolute_lexical(path):
    if not isinstance(path, str) or not path or "\x00" in path:
        raise UsageError("path must be a nonempty NUL-free string")
    if not os.path.isabs(path):
        raise UsageError("path must be absolute: %s" % path)
    if ".." in Path(path).parts:
        raise UsageError("path traversal is forbidden: %s" % path)
    return os.path.normpath(path)


def assert_no_symlink_components(path):
    absolute = absolute_lexical(path)
    current = os.sep
    for component in Path(absolute).parts[1:]:
        current = os.path.join(current, component)
        if os.path.lexists(current) and os.path.islink(current):
            raise UsageError("symlink path component is forbidden: %s" % current)
    return absolute


def path_kind(path):
    if not os.path.lexists(path):
        return "missing"
    if os.path.islink(path):
        return "symlink"
    if os.path.isfile(path):
        return "file"
    if os.path.isdir(path):
        return "dir"
    return "other"


def optional_hash(path):
    return sha256_file(path) if path_kind(path) == "file" else None


class PathPolicy:
    def __init__(self, source_roots, work_roots, target_roots):
        self.source_roots = self._roots(source_roots, "source")
        self.work_roots = self._roots(work_roots, "work")
        self.target_roots = self._roots(target_roots, "target")
        if not self.target_roots:
            raise UsageError("at least one --target-root is required")

    @staticmethod
    def _roots(values, label):
        roots = []
        for value in values or []:
            root = assert_no_symlink_components(value)
            if root in roots:
                continue
            roots.append(root)
        return roots

    def require_roots_exist(self):
        for root in self.source_roots + self.work_roots + self.target_roots:
            if path_kind(root) != "dir":
                raise UsageError("declared root is not an existing directory: %s" % root)

    @staticmethod
    def _inside(path, root, descendant=False):
        try:
            inside = os.path.commonpath([path, root]) == root
        except ValueError:
            inside = False
        return inside and (not descendant or path != root)

    def check(self, raw, role="read", descendant=False):
        path = assert_no_symlink_components(raw)
        if role == "target":
            roots = self.target_roots
            descendant = True
        elif role == "move_source":
            roots = self.target_roots
            descendant = True
        else:
            roots = self.source_roots + self.work_roots + self.target_roots
        if not any(self._inside(path, root, descendant) for root in roots):
            raise UsageError("path outside declared %s roots: %s" % (role, path))
        assert_no_symlink_components(path)
        return path

    def public(self):
        return {
            "source_roots": self.source_roots,
            "work_roots": self.work_roots,
            "target_roots": self.target_roots,
        }


def validate_hash(value, field, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or not HASH_RE.fullmatch(value):
        raise UsageError("%s must be a lowercase SHA-256 hex digest%s" % (field, "" if required else " or null"))
    return value


def validate_plan(raw, policy):
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise UsageError("plan schema_version must be 1")
    operations = raw.get("operations")
    if not isinstance(operations, list) or not operations:
        raise UsageError("plan operations must be a nonempty list")
    normalized = []
    identifiers = set()
    paths_to_check = []
    for index, item in enumerate(operations, 1):
        if not isinstance(item, dict):
            raise UsageError("operation %d must be an object" % index)
        action = item.get("action")
        if action not in {"mkdir", "copy", "move", "write_text", "delete"}:
            raise UsageError("unsupported action at operation %d: %r" % (index, action))
        operation_id = item.get("id", "op-%04d" % index)
        if not isinstance(operation_id, str) or not ID_RE.fullmatch(operation_id):
            raise UsageError("invalid operation id at operation %d" % index)
        if operation_id in identifiers:
            raise UsageError("duplicate operation id: %s" % operation_id)
        identifiers.add(operation_id)
        op = dict(item)
        op["id"] = operation_id
        op["expected_source_sha256"] = validate_hash(item.get("expected_source_sha256"), "%s.expected_source_sha256" % operation_id)
        op["expected_target_sha256"] = validate_hash(
            item.get("expected_target_sha256"),
            "%s.expected_target_sha256" % operation_id,
            required=(action == "delete"),
        )
        target = item.get("target")
        if not target:
            raise UsageError("%s requires target" % operation_id)
        op["target"] = policy.check(target, "target")
        paths_to_check.append(op["target"])
        if action in {"copy", "move"}:
            if not item.get("source"):
                raise UsageError("%s requires source" % operation_id)
            op["source"] = policy.check(item["source"], "move_source" if action == "move" else "read")
            if op["source"] == op["target"]:
                raise UsageError("%s source and target must differ" % operation_id)
            validate_hash(item.get("expected_source_sha256"), "%s.expected_source_sha256" % operation_id, required=True)
        else:
            op["source"] = None
        if action == "write_text":
            if not isinstance(item.get("content"), str):
                raise UsageError("%s write_text content must be a string" % operation_id)
            op["encoding"] = "utf-8"
            op["desired_sha256"] = sha256_bytes(op["content"].encode("utf-8"))
        if action == "delete" and path_kind(op["target"]) == "dir":
            raise UsageError("delete accepts files only, not directories: %s" % op["target"])
        normalized.append(op)
    postconditions = raw.get("postconditions")
    if not isinstance(postconditions, list) or not postconditions:
        raise UsageError("plan postconditions must be a nonempty list")
    normalized_posts = []
    for index, item in enumerate(postconditions, 1):
        if not isinstance(item, dict) or not item.get("path"):
            raise UsageError("postcondition %d requires path" % index)
        post = dict(item)
        post["id"] = item.get("id", "post-%04d" % index)
        post["path"] = policy.check(item["path"], "read")
        exists = item.get("exists", True)
        if not isinstance(exists, bool):
            raise UsageError("%s exists must be boolean" % post["id"])
        post["exists"] = exists
        kind = item.get("type", "file" if exists else None)
        if kind not in {None, "file", "dir"}:
            raise UsageError("%s type must be file, dir, or null" % post["id"])
        post["type"] = kind
        post["sha256"] = validate_hash(item.get("sha256"), "%s.sha256" % post["id"])
        if not exists and (kind is not None or post["sha256"] is not None):
            raise UsageError("%s absent path cannot specify type/hash" % post["id"])
        if exists and kind == "dir" and post["sha256"] is not None:
            raise UsageError("directory postcondition cannot specify sha256: %s" % post["id"])
        normalized_posts.append(post)
    return {"schema_version": 1, "operations": normalized, "postconditions": normalized_posts}


def operation_skeleton(op):
    return {
        "id": op["id"],
        "action": op["action"],
        "source": op.get("source"),
        "target": op["target"],
        "expected_source_sha256": op.get("expected_source_sha256"),
        "expected_target_sha256": op.get("expected_target_sha256"),
        "source_sha256_before": None,
        "source_sha256_after": None,
        "target_sha256_before": None,
        "target_sha256_after": None,
        "source_kind_before": None,
        "target_kind_before": None,
        "backup_path": None,
        "target_backup_path": None,
        "target_created": False,
        "rollback_required": False,
        "status": "skipped",
        "errors": [],
        "started_at": None,
        "ended_at": None,
    }


def evaluate_operation(op):
    """Read current state and decide without changing it."""
    record = operation_skeleton(op)
    source = op.get("source")
    target = op["target"]
    source_kind = path_kind(source) if source else None
    target_kind = path_kind(target)
    record["source_kind_before"] = source_kind
    record["target_kind_before"] = target_kind
    record["source_sha256_before"] = optional_hash(source) if source else None
    record["target_sha256_before"] = optional_hash(target)
    errors = record["errors"]
    decision = "apply"
    action = op["action"]

    if "symlink" in {source_kind, target_kind} or "other" in {source_kind, target_kind}:
        errors.append("source/target must be regular file, directory for mkdir, or missing")
    elif action == "mkdir":
        if target_kind == "dir":
            decision = "noop"
        elif target_kind != "missing":
            errors.append("mkdir target exists and is not a directory")
    elif action == "write_text":
        if target_kind == "file":
            if record["target_sha256_before"] == op["desired_sha256"]:
                decision = "already_applied"
            elif op.get("expected_target_sha256") is None:
                errors.append("unsafe overwrite: expected_target_sha256 is required")
            elif record["target_sha256_before"] != op["expected_target_sha256"]:
                errors.append("target expected-hash mismatch")
        elif target_kind != "missing":
            errors.append("write_text target is not a regular file")
        elif op.get("expected_target_sha256") is not None:
            errors.append("target is absent but expected_target_sha256 is non-null")
    elif action == "copy":
        if source_kind != "file":
            errors.append("copy source is not a regular file")
        elif record["source_sha256_before"] != op["expected_source_sha256"]:
            errors.append("source expected-hash mismatch")
        if target_kind == "file":
            if source_kind == "file" and record["target_sha256_before"] == record["source_sha256_before"]:
                decision = "already_applied"
            elif op.get("expected_target_sha256") is None:
                errors.append("unsafe overwrite: expected_target_sha256 is required")
            elif record["target_sha256_before"] != op["expected_target_sha256"]:
                errors.append("target expected-hash mismatch")
        elif target_kind != "missing":
            errors.append("copy target is not a regular file")
        elif op.get("expected_target_sha256") is not None:
            errors.append("target is absent but expected_target_sha256 is non-null")
    elif action == "move":
        if source_kind == "missing" and target_kind == "file" and record["target_sha256_before"] == op["expected_source_sha256"]:
            decision = "already_applied"
        else:
            if source_kind != "file":
                errors.append("move source is not a regular file")
            elif record["source_sha256_before"] != op["expected_source_sha256"]:
                errors.append("source expected-hash mismatch")
            if target_kind == "file":
                if op.get("expected_target_sha256") is None:
                    errors.append("ambiguous/unsafe move target: expected_target_sha256 is required when both paths exist")
                elif record["target_sha256_before"] != op["expected_target_sha256"]:
                    errors.append("target expected-hash mismatch")
            elif target_kind != "missing":
                errors.append("move target is not a regular file")
            elif op.get("expected_target_sha256") is not None:
                errors.append("target is absent but expected_target_sha256 is non-null")
    elif action == "delete":
        if target_kind == "missing":
            decision = "already_applied"
        elif target_kind != "file":
            errors.append("delete target is not a regular file")
        elif record["target_sha256_before"] != op["expected_target_sha256"]:
            errors.append("target expected-hash mismatch")

    if errors:
        record["status"] = "failed"
    record["decision"] = decision
    return record


def verify_postconditions(plan, policy):
    checks = []
    for post in plan["postconditions"]:
        path = policy.check(post["path"], "read")
        actual_kind = path_kind(path)
        actual_hash = optional_hash(path)
        errors = []
        if not post["exists"]:
            if actual_kind != "missing":
                errors.append("expected missing, found %s" % actual_kind)
        else:
            if actual_kind == "symlink":
                errors.append("symlink is forbidden")
            elif post["type"] and actual_kind != post["type"]:
                errors.append("expected %s, found %s" % (post["type"], actual_kind))
            if post["sha256"] and actual_hash != post["sha256"]:
                errors.append("postcondition hash mismatch")
        checks.append({
            "id": post["id"], "path": path, "exists": post["exists"], "type": post["type"],
            "expected_sha256": post["sha256"], "actual_kind": actual_kind,
            "actual_sha256": actual_hash, "passed": not errors, "errors": errors,
        })
    return {
        "status": "passed" if all(item["passed"] for item in checks) else "failed",
        "checked_at": utc_now(), "postconditions": checks,
    }


def backup_file(source, destination, expected_hash):
    if path_kind(destination) != "missing":
        raise UsageError("refusing to overwrite existing backup: %s" % destination)
    if path_kind(source) != "file" or sha256_file(source) != expected_hash:
        raise UsageError("backup source changed or missing: %s" % source)
    atomic_copy(source, destination)
    if sha256_file(destination) != expected_hash:
        raise UsageError("backup hash verification failed: %s" % destination)


def execute_operation(op, record, backup_directory):
    action = op["action"]
    source = op.get("source")
    target = op["target"]
    source_before = record["source_sha256_before"]
    target_before = record["target_sha256_before"]
    target_kind = record["target_kind_before"]
    record["rollback_required"] = True
    if action == "mkdir":
        os.mkdir(target)
        record["target_created"] = True
    elif action in {"copy", "write_text"}:
        if target_kind == "file":
            backup = os.path.join(backup_directory, op["id"] + "-target.before")
            backup_file(target, backup, target_before)
            record["backup_path"] = backup
        atomic_copy(source, target) if action == "copy" else atomic_write_bytes(target, op["content"].encode("utf-8"))
        record["target_created"] = target_kind == "missing"
    elif action == "delete":
        backup = os.path.join(backup_directory, op["id"] + "-target.before")
        backup_file(target, backup, target_before)
        record["backup_path"] = backup
        os.unlink(target)
    elif action == "move":
        source_backup = os.path.join(backup_directory, op["id"] + "-source.before")
        backup_file(source, source_backup, source_before)
        record["backup_path"] = source_backup
        if target_kind == "file":
            target_backup = os.path.join(backup_directory, op["id"] + "-target.before")
            backup_file(target, target_backup, target_before)
            record["target_backup_path"] = target_backup
        atomic_copy(source, target)
        record["target_created"] = target_kind == "missing"
        if sha256_file(target) != source_before:
            raise UsageError("move target hash mismatch before source removal")
        os.unlink(source)
    record["source_sha256_after"] = optional_hash(source) if source else None
    record["target_sha256_after"] = optional_hash(target)

    expected_errors = []
    if action == "mkdir" and path_kind(target) != "dir":
        expected_errors.append("mkdir result is not a directory")
    elif action == "copy":
        if record["target_sha256_after"] != source_before or record["source_sha256_after"] != source_before:
            expected_errors.append("copy result/source hash mismatch")
    elif action == "write_text":
        if record["target_sha256_after"] != op["desired_sha256"]:
            expected_errors.append("write_text result hash mismatch")
    elif action == "delete":
        if path_kind(target) != "missing":
            expected_errors.append("delete target still exists")
    elif action == "move":
        if path_kind(source) != "missing" or record["target_sha256_after"] != source_before:
            expected_errors.append("move result does not match source-before state")
    if expected_errors:
        raise UsageError("; ".join(expected_errors))


def new_journal(plan_path, plan_hash, policy):
    now = utc_now()
    return {
        "schema_version": 1,
        "executor_version": VERSION,
        "journal_id": "txn-" + plan_hash[:16],
        "plan_path": os.path.abspath(plan_path),
        "plan_sha256": plan_hash,
        "roots": policy.public(),
        "created_at": now,
        "updated_at": now,
        "status": "initialized",
        "attempts": [],
        "operations": [],
        "active_operations": [],
        "active": False,
        "verification": None,
        "rollback": None,
    }


def save_journal(path, journal):
    journal["updated_at"] = utc_now()
    atomic_write_json(path, journal)


def load_journal(path, plan_hash=None):
    journal = read_json(path)
    if journal.get("schema_version") != 1 or not isinstance(journal.get("attempts"), list):
        raise UsageError("invalid or unsupported journal: %s" % path)
    if plan_hash and journal.get("plan_sha256") != plan_hash:
        raise UsageError("journal belongs to a different plan")
    if journal.get("status") in {"applying", "rolling_back"}:
        raise UsageError("journal has an interrupted transaction; inspect it before retrying: %s" % path)
    return journal


def command_plan(args, evaluate=False):
    policy = PathPolicy(args.source_root, args.work_root, args.target_root)
    policy.require_roots_exist()
    raw = read_json(args.plan)
    plan = validate_plan(raw, policy)
    records = [evaluate_operation(op) for op in plan["operations"]] if evaluate else []
    failed = any(record["status"] == "failed" for record in records)
    report = {
        "command": "preflight" if evaluate else "plan",
        "status": "failed" if failed else "ready",
        "plan_sha256": sha256_bytes(canonical_json(raw).encode("utf-8")),
        "mutated": False,
        "roots": policy.public(),
        "operations": records if evaluate else [
            {"id": op["id"], "action": op["action"], "source": op.get("source"), "target": op["target"], "status": "skipped"}
            for op in plan["operations"]
        ],
        "postcondition_count": len(plan["postconditions"]),
        "note": "read-only current-state check; apply rechecks every operation immediately before execution",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 3 if failed else 0


def command_apply(args):
    if args.confirm != "APPLY":
        raise UsageError("apply requires --confirm APPLY")
    policy = PathPolicy(args.source_root, args.work_root, args.target_root)
    policy.require_roots_exist()
    raw = read_json(args.plan)
    plan = validate_plan(raw, policy)
    plan_hash = sha256_bytes(canonical_json(raw).encode("utf-8"))
    journal_path = policy.check(args.journal, "target")
    backup_root = policy.check(args.backup_root, "target")
    managed_paths = {op["target"] for op in plan["operations"]} | {op["source"] for op in plan["operations"] if op.get("source")}
    if journal_path in managed_paths:
        raise UsageError("journal path cannot also be a managed operation path")
    if path_kind(journal_path) not in {"missing", "file"}:
        raise UsageError("journal path is not a regular file")
    journal = load_journal(journal_path, plan_hash) if path_kind(journal_path) == "file" else new_journal(args.plan, plan_hash, policy)
    if journal.get("roots") != policy.public():
        raise UsageError("declared roots differ from journal roots")
    if not journal.get("active", False):
        journal["active_operations"] = []
    if journal.get("active") and not journal.get("active_operations") and journal.get("status") not in {"verified", "applied", "noop", "already_applied"}:
        journal["active_operations"] = []

    attempt_number = 1 + sum(1 for item in journal["attempts"] if item.get("kind") == "apply")
    attempt_id = "apply-%04d" % attempt_number
    backup_directory = os.path.join(backup_root, attempt_id)
    if path_kind(backup_root) == "missing":
        os.mkdir(backup_root)
    elif path_kind(backup_root) != "dir":
        raise UsageError("backup root is not a directory")
    if path_kind(backup_directory) != "missing":
        raise UsageError("backup attempt directory already exists: %s" % backup_directory)
    os.mkdir(backup_directory)
    attempt = {"id": attempt_id, "kind": "apply", "started_at": utc_now(), "ended_at": None, "status": "running", "operations": []}
    journal["attempts"].append(attempt)
    journal["status"] = "applying"
    journal["operations"] = []
    journal["active"] = True
    journal["rollback"] = None
    save_journal(journal_path, journal)

    active_by_id = {item["id"]: item for item in journal.get("active_operations", [])}
    failed = False
    for op in plan["operations"]:
        record = evaluate_operation(op)
        record["started_at"] = utc_now()
        if not failed and record["status"] != "failed" and record["decision"] == "apply" and op["id"] in active_by_id:
            record["status"] = "failed"
            record["errors"].append("active transaction drifted; rollback before changing this operation again")
        if failed:
            record["status"] = "skipped"
            record["errors"] = ["skipped because an earlier operation failed"]
            record["decision"] = "skipped"
        elif record["status"] == "failed":
            # Precondition failure means no mutation was attempted; make that visible.
            record["source_sha256_after"] = record["source_sha256_before"]
            record["target_sha256_after"] = record["target_sha256_before"]
            failed = True
        elif record["decision"] in {"noop", "already_applied"}:
            record["status"] = record["decision"]
            record["source_sha256_after"] = record["source_sha256_before"]
            record["target_sha256_after"] = record["target_sha256_before"]
        else:
            try:
                # Recheck sandbox components immediately before mutation.
                policy.check(op["target"], "target")
                if op.get("source"):
                    policy.check(op["source"], "move_source" if op["action"] == "move" else "read")
                execute_operation(op, record, backup_directory)
                record["status"] = "applied"
            except (OSError, UsageError) as exc:
                record["status"] = "failed"
                record["errors"].append(str(exc))
                record["source_sha256_after"] = optional_hash(op["source"]) if op.get("source") else None
                record["target_sha256_after"] = optional_hash(op["target"])
                failed = True
        record["ended_at"] = utc_now()
        attempt["operations"].append(record)
        journal["operations"].append(record)
        if record["status"] == "applied" or (record["status"] == "failed" and record.get("rollback_required")):
            active_by_id[op["id"]] = record
        journal["active_operations"] = [active_by_id[item["id"]] for item in plan["operations"] if item["id"] in active_by_id]
        save_journal(journal_path, journal)

    attempt["ended_at"] = utc_now()
    attempt["status"] = "failed" if failed else "completed"
    verification = verify_postconditions(plan, policy)
    journal["verification"] = verification
    if failed:
        journal["status"] = "failed"
    elif verification["status"] != "passed":
        journal["status"] = "unverified"
    else:
        statuses = {item["status"] for item in journal["operations"]}
        journal["status"] = "verified"
        journal["apply_result"] = "applied" if "applied" in statuses else ("noop" if statuses == {"noop"} else "already_applied")
    save_journal(journal_path, journal)
    report = {"command": "apply", "status": journal["status"], "journal": journal_path, "operations": journal["operations"], "verification": verification}
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    if failed:
        return 3
    return 0 if verification["status"] == "passed" else 4


def command_verify(args):
    policy = PathPolicy(args.source_root, args.work_root, args.target_root)
    policy.require_roots_exist()
    raw = read_json(args.plan)
    plan = validate_plan(raw, policy)
    plan_hash = sha256_bytes(canonical_json(raw).encode("utf-8"))
    journal_path = policy.check(args.journal, "target")
    journal = load_journal(journal_path, plan_hash)
    verification = verify_postconditions(plan, policy)
    bad_operations = [item["id"] for item in journal.get("operations", []) if item.get("status") in {"failed", "skipped"}]
    verification["operation_failures"] = bad_operations
    verification["transaction_active"] = bool(journal.get("active"))
    verification["rolled_back"] = journal.get("status") in {"rolled_back", "rollback_failed"}
    if bad_operations or verification["rolled_back"]:
        verification["status"] = "failed"
    if args.update_journal:
        journal["verification"] = verification
        journal["status"] = "verified" if verification["status"] == "passed" else ("rollback_failed" if journal.get("status") == "rollback_failed" else "unverified")
        attempt = {"id": "verify-%04d" % (1 + sum(1 for item in journal["attempts"] if item.get("kind") == "verify")), "kind": "verify", "started_at": verification["checked_at"], "ended_at": utc_now(), "status": verification["status"], "verification": verification}
        journal["attempts"].append(attempt)
        save_journal(journal_path, journal)
    report = {"command": "verify", "status": verification["status"], "mutated": bool(args.update_journal), "journal": journal_path, "verification": verification}
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if verification["status"] == "passed" else 4


def restore_record(record, policy):
    action = record["action"]
    source = policy.check(record["source"], "move_source" if action == "move" else "read") if record.get("source") else None
    target = policy.check(record["target"], "target")
    source_before = record.get("source_sha256_before")
    target_before = record.get("target_sha256_before")
    target_after = record.get("target_sha256_after")
    source_kind_before = record.get("source_kind_before")
    target_kind_before = record.get("target_kind_before")
    errors = []

    def require_backup(raw, expected):
        backup = policy.check(raw, "read")
        if path_kind(backup) != "file" or sha256_file(backup) != expected:
            raise UsageError("backup missing or hash mismatch: %s" % backup)
        return backup

    if action == "mkdir":
        if record.get("target_created") and path_kind(target) == "dir":
            if os.listdir(target):
                errors.append("refusing to remove nonempty directory created by transaction")
            else:
                os.rmdir(target)
        elif path_kind(target) not in {"missing", "dir"}:
            errors.append("mkdir rollback target has unexpected type")
    elif action in {"copy", "write_text"}:
        current = optional_hash(target)
        if target_kind_before == "missing":
            if path_kind(target) == "file":
                if current != target_after:
                    errors.append("target changed after transaction; refusing removal")
                else:
                    os.unlink(target)
            elif path_kind(target) != "missing":
                errors.append("created target is not a regular file")
        elif target_kind_before == "file":
            if path_kind(target) == "file" and current == target_before:
                pass  # Already restored; safe for rollback retry.
            elif path_kind(target) != "file" or current != target_after:
                errors.append("target changed after transaction; refusing overwrite")
            else:
                backup = require_backup(record.get("backup_path"), target_before)
                atomic_copy(backup, target)
        else:
            errors.append("unsupported target-before state")
    elif action == "delete":
        if path_kind(target) == "missing":
            backup = require_backup(record.get("backup_path"), target_before)
            atomic_copy(backup, target)
        elif path_kind(target) != "file" or optional_hash(target) != target_before:
            errors.append("deleted path was recreated or changed; refusing overwrite")
    elif action == "move":
        source_current = optional_hash(source)
        target_current = optional_hash(target)
        source_restored = path_kind(source) == "file" and source_current == source_before
        target_restored = (path_kind(target) == "missing" if target_kind_before == "missing" else path_kind(target) == "file" and target_current == target_before)
        if not source_restored:
            if path_kind(source) != "missing":
                errors.append("move source was recreated or changed; refusing overwrite")
            else:
                backup = require_backup(record.get("backup_path"), source_before)
                atomic_copy(backup, source)
        if not target_restored:
            if path_kind(target) != "file" or target_current != target_after:
                errors.append("move target changed after transaction; refusing reversal")
            elif target_kind_before == "missing":
                os.unlink(target)
            elif target_kind_before == "file":
                backup = require_backup(record.get("target_backup_path"), target_before)
                atomic_copy(backup, target)
            else:
                errors.append("unsupported move target-before state")

    actual_source = optional_hash(source) if source else None
    actual_target = optional_hash(target)
    actual_source_kind = path_kind(source) if source else None
    actual_target_kind = path_kind(target)
    if action == "move":
        if actual_source != source_before or actual_source_kind != source_kind_before or actual_target != target_before or actual_target_kind != target_kind_before:
            errors.append("move rollback verification failed")
    elif action == "mkdir":
        if record.get("target_created") and actual_target_kind != "missing":
            errors.append("created directory still exists")
    else:
        if actual_target != target_before or actual_target_kind != target_kind_before:
            errors.append("rollback post-state differs from target-before state")
    return errors, actual_source, actual_target


def command_rollback(args):
    if args.confirm != "ROLLBACK":
        raise UsageError("rollback requires --confirm ROLLBACK")
    policy = PathPolicy(args.source_root, args.work_root, args.target_root)
    policy.require_roots_exist()
    raw = read_json(args.plan)
    plan = validate_plan(raw, policy)
    plan_hash = sha256_bytes(canonical_json(raw).encode("utf-8"))
    journal_path = policy.check(args.journal, "target")
    journal = load_journal(journal_path, plan_hash)
    records = list(reversed(journal.get("active_operations", [])))
    attempt = {"id": "rollback-%04d" % (1 + sum(1 for item in journal["attempts"] if item.get("kind") == "rollback")), "kind": "rollback", "started_at": utc_now(), "ended_at": None, "status": "running", "operations": []}
    journal["attempts"].append(attempt)
    journal["status"] = "rolling_back"
    save_journal(journal_path, journal)
    failed = False
    for record in records:
        result = {"id": record["id"], "action": record["action"], "source": record.get("source"), "target": record["target"], "status": "skipped", "errors": [], "started_at": utc_now(), "ended_at": None}
        if failed:
            result["errors"] = ["skipped because an earlier rollback operation failed"]
        else:
            try:
                errors, source_after, target_after = restore_record(record, policy)
                result["source_sha256_after"] = source_after
                result["target_sha256_after"] = target_after
                result["errors"] = errors
                result["status"] = "failed" if errors else "applied"
                failed = bool(errors)
            except (OSError, UsageError) as exc:
                result["status"] = "failed"
                result["errors"] = [str(exc)]
                failed = True
        result["ended_at"] = utc_now()
        attempt["operations"].append(result)
        save_journal(journal_path, journal)
    attempt["ended_at"] = utc_now()
    attempt["status"] = "failed" if failed else "completed"
    rollback_verification = {"status": "failed" if failed else "passed", "checked_at": utc_now(), "restored_operation_count": 0 if failed else len(records)}
    journal["rollback"] = {"attempt_id": attempt["id"], "status": rollback_verification["status"], "operations": attempt["operations"], "verification": rollback_verification}
    journal["status"] = "rollback_failed" if failed else "rolled_back"
    if not failed:
        journal["active"] = False
        journal["active_operations"] = []
    save_journal(journal_path, journal)
    print(json.dumps({"command": "rollback", "status": journal["status"], "journal": journal_path, "rollback": journal["rollback"]}, ensure_ascii=False, indent=2, sort_keys=True))
    return 5 if failed else 0


def contract_fields(case):
    contract = case.get("output_contract", {})
    value = contract
    if isinstance(contract, dict) and "fields" in contract:
        value = contract["fields"]
    fields = []
    if isinstance(value, dict):
        candidates = list(value.keys())
    elif isinstance(value, list):
        candidates = value
    else:
        candidates = []
    for item in candidates:
        if isinstance(item, str):
            name = item
        elif isinstance(item, dict):
            name = item.get("name", item.get("key", item.get("field", item.get("id"))))
            if name is None and len(item) == 1:
                name = next(iter(item))
        else:
            name = None
        if isinstance(name, str) and name and name not in fields:
            fields.append(name)
    return fields


def case_identifier(case):
    value = case.get("case_id", case.get("id"))
    return value if isinstance(value, str) and value else None


def command_bootstrap(args):
    policy = PathPolicy(args.source_root, [], args.target_root)
    policy.require_roots_exist()
    case_path = policy.check(args.case, "read")
    result_path = policy.check(args.result, "target")
    case = read_json(case_path)
    identifier = case_identifier(case)
    if identifier is None:
        raise UsageError("case.json requires nonempty case_id (or id)")
    result = read_json(result_path) if path_kind(result_path) == "file" else {}
    for field in contract_fields(case):
        result.setdefault(field, None)
    result["case_id"] = identifier
    result["status"] = "partial"
    if result.get("sources") is None:
        result["sources"] = []
    if result.get("uncertainty") is None:
        result["uncertainty"] = []
    if isinstance(result["uncertainty"], list) and not result["uncertainty"]:
        result["uncertainty"] = ["bootstrap only: transaction and case work not finalized"]
    if result.get("change_records") is None:
        result["change_records"] = []
    atomic_write_json(result_path, result)
    print(json.dumps({"command": "bootstrap", "status": "partial", "result": result_path, "contract_fields": contract_fields(case)}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def flatten_changes(journal):
    changes = []
    for attempt in journal.get("attempts", []):
        if attempt.get("kind") not in {"apply", "rollback"}:
            continue
        for operation in attempt.get("operations", []):
            changes.append({"attempt_id": attempt.get("id"), "kind": attempt.get("kind"), **operation})
    return changes


def command_finalize(args):
    policy = PathPolicy(args.source_root, args.work_root, args.target_root)
    policy.require_roots_exist()
    case = read_json(policy.check(args.case, "read"))
    draft = read_json(policy.check(args.draft, "read"))
    journal_path = policy.check(args.journal, "read")
    journal = load_journal(journal_path)
    result_path = policy.check(args.result, "target")
    fields = contract_fields(case)
    result = {field: None for field in fields}
    result.update(draft)
    result["case_id"] = case_identifier(case)
    changes = flatten_changes(journal)
    verification = journal.get("verification")
    if args.verification_report:
        external = read_json(policy.check(args.verification_report, "read"))
        verification = external.get("verification", external)
    result["change_records"] = changes
    result["verification"] = verification
    result["transaction"] = {
        "journal_id": journal.get("journal_id"),
        "journal_path": journal_path,
        "journal_sha256": sha256_file(journal_path),
        "plan_sha256": journal.get("plan_sha256"),
        "journal_status": journal.get("status"),
        "operations": journal.get("operations", []),
        "rollback": journal.get("rollback"),
    }
    issues = []
    # Executor-supplied evidence fields count as filled; remaining nulls are incomplete.
    missing = [field for field in fields if result.get(field) is None]
    if missing:
        issues.append("missing contract fields: " + ", ".join(missing))
    if not changes:
        issues.append("no journaled apply/rollback changes")
    if any(item.get("status") in {"failed", "skipped"} for item in changes):
        issues.append("one or more operations failed or were skipped")
    if not isinstance(verification, dict) or verification.get("status") != "passed":
        issues.append("postconditions missing or unverified")
    if journal.get("status") not in {"verified"}:
        issues.append("journal is not in verified applied state: %s" % journal.get("status"))
    if draft.get("status") == "partial":
        issues.append("draft explicitly requests partial status")
    result["status"] = "partial" if issues else "complete"
    result["completion_issues"] = issues
    atomic_write_json(result_path, result)
    print(json.dumps({"command": "finalize", "status": result["status"], "result": result_path, "missing_contract_fields": missing, "issues": issues}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def add_roots(parser, work=True):
    parser.add_argument("--source-root", action="append", default=[], help="declared read root; repeatable")
    if work:
        parser.add_argument("--work-root", action="append", default=[], help="declared work/read root; repeatable")
    parser.add_argument("--target-root", action="append", default=[], required=True, help="declared mutation root; repeatable")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "preflight"):
        sub = subparsers.add_parser(name, help="validate read-only" if name == "plan" else "evaluate without mutation")
        sub.add_argument("--plan", required=True)
        add_roots(sub)
    apply_parser = subparsers.add_parser("apply", help="execute with explicit confirmation")
    apply_parser.add_argument("--plan", required=True)
    apply_parser.add_argument("--journal", required=True)
    apply_parser.add_argument("--backup-root", required=True)
    apply_parser.add_argument("--confirm", required=True)
    add_roots(apply_parser)
    verify_parser = subparsers.add_parser("verify", help="verify postconditions; journal update is opt-in")
    verify_parser.add_argument("--plan", required=True)
    verify_parser.add_argument("--journal", required=True)
    verify_parser.add_argument("--update-journal", action="store_true")
    add_roots(verify_parser)
    rollback_parser = subparsers.add_parser("rollback", help="reverse active changes in reverse order")
    rollback_parser.add_argument("--plan", required=True)
    rollback_parser.add_argument("--journal", required=True)
    rollback_parser.add_argument("--confirm", required=True)
    add_roots(rollback_parser)
    bootstrap_parser = subparsers.add_parser("bootstrap", help="write early partial result.json")
    bootstrap_parser.add_argument("--case", required=True)
    bootstrap_parser.add_argument("--result", required=True)
    add_roots(bootstrap_parser, work=False)
    finalize_parser = subparsers.add_parser("finalize", help="merge draft with actual transaction evidence")
    finalize_parser.add_argument("--case", required=True)
    finalize_parser.add_argument("--draft", required=True)
    finalize_parser.add_argument("--journal", required=True)
    finalize_parser.add_argument("--result", required=True)
    finalize_parser.add_argument("--verification-report")
    add_roots(finalize_parser)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command in {"plan", "preflight"}:
            return command_plan(args, evaluate=args.command == "preflight")
        if args.command == "apply":
            return command_apply(args)
        if args.command == "verify":
            return command_verify(args)
        if args.command == "rollback":
            return command_rollback(args)
        if args.command == "bootstrap":
            return command_bootstrap(args)
        if args.command == "finalize":
            return command_finalize(args)
        raise UsageError("unknown command")
    except UsageError as exc:
        print(json.dumps({"status": "usage_error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except OSError as exc:
        print(json.dumps({"status": "fatal_io_error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
