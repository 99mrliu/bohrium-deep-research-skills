#!/usr/bin/env python3
"""Deterministic checkpoint/replay controller for file-producing analysis stages.

The controller deliberately uses only the Python standard library.  A stage is
skipped only when its successful checkpoint, complete input/code fingerprint,
and all declared output hashes still match.  Final success is gated by a second
audit and by a non-empty, fully populated output contract.
"""

import argparse
import copy
import datetime as _datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


SCHEMA_VERSION = "1.0"
DEFAULT_BUDGET_SECONDS = 900.0
RESERVED_RESULT_FIELDS = {
    "case_id",
    "status",
    "sources",
    "uncertainty",
    "change_records",
    "exceptions",
    "controller",
    "synthetic",
}
STAGE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class ConfigurationError(Exception):
    """The case, plan, or paths cannot safely be used."""


class StagePreparationError(Exception):
    """A stage cannot be fingerprinted or launched safely."""


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp; timestamps are not fingerprinted."""

    return _datetime.datetime.now(_datetime.timezone.utc).isoformat()


def canonical_json(value: Any) -> str:
    """Serialize JSON deterministically for fingerprints and text artifacts."""

    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def atomic_write_text(path: Path, text: str) -> None:
    """Atomically replace a UTF-8 text file without deleting other files."""

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary), str(path))
    except Exception:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def atomic_write_json(path: Path, value: Any) -> None:
    """Write one complete JSON document using same-directory atomic replace."""

    atomic_write_text(path, canonical_json(value))


def read_json(path: Path) -> Any:
    """Read a UTF-8 JSON document and add its path to parse errors."""

    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigurationError("无法读取 JSON %s: %s" % (path, exc)) from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while True:
                block = handle.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
    except OSError as exc:
        raise StagePreparationError("无法读取文件 %s: %s" % (path, exc)) from exc
    return digest.hexdigest()


def file_record(path: Path, role: str) -> Dict[str, Any]:
    """Return a portable-type file descriptor with a full SHA256 digest."""

    if path.is_symlink():
        raise StagePreparationError("不接受符号链接文件: %s" % path)
    if not path.exists():
        raise StagePreparationError("文件不存在: %s" % path)
    if not path.is_file():
        raise StagePreparationError("不是普通文件: %s" % path)
    return {
        "path": str(path),
        "role": role,
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
    }


def is_within(path: Path, root: Path) -> bool:
    """Check containment after resolving both paths."""

    try:
        return os.path.commonpath([str(path), str(root)]) == str(root)
    except ValueError:
        return False


def nonempty_contract_value(value: Any) -> bool:
    """Reject null/blank/empty containers recursively; keep false and zero."""

    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        if not value:
            return False
        children: Iterable[Any]
        children = value.values() if isinstance(value, dict) else value
        return all(nonempty_contract_value(item) for item in children)
    return True


def as_text(data: Any) -> str:
    """Normalize subprocess output across text/bytes/None timeout behavior."""

    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return str(data)


def contract_field_names(case: Dict[str, Any]) -> List[str]:
    """Extract declared field names from direct, wrapped, or list contracts."""

    contract = case.get("output_contract")
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return [str(key) for key in contract["properties"]]
        if "fields" in contract:
            return contract_field_names({"output_contract": contract["fields"]})
        if isinstance(contract.get("required"), list) and set(contract).issubset(
            {"required", "type", "description", "additionalProperties"}
        ):
            return [str(item) for item in contract["required"]]
        return [str(key) for key in contract]
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "path"):
                    if isinstance(item.get(key), str):
                        names.append(item[key])
                        break
        return names
    if isinstance(contract, str):
        return [contract]
    return []


class CheckpointRunner:
    """Load, execute, resume, audit, and seal one file-based stage plan."""

    def __init__(self, args: argparse.Namespace):
        self.mode = args.mode
        self.case_path = Path(args.case).expanduser().resolve()
        self.plan_path = Path(args.plan).expanduser().resolve()
        self.work = Path(args.work).expanduser().resolve()
        self.output = Path(args.output).expanduser().resolve()
        self.input_dir = Path(args.input).expanduser().resolve()
        self.plan_dir = self.plan_path.parent
        self.budget_seconds = float(args.budget_seconds)
        if self.budget_seconds <= 0:
            raise ConfigurationError("--budget-seconds 必须大于 0")
        if self.work == self.output:
            raise ConfigurationError("--work 与 --output 必须是不同目录")
        self.work.mkdir(parents=True, exist_ok=True)
        self.output.mkdir(parents=True, exist_ok=True)

        self.case = read_json(self.case_path)
        self.plan = read_json(self.plan_path)
        if not isinstance(self.case, dict) or "case_id" not in self.case:
            raise ConfigurationError("case.json 必须是对象且包含 case_id")
        self.case_id = self.case["case_id"]
        self.output_contract = contract_field_names(self.case)
        if not self.output_contract or len(set(self.output_contract)) != len(self.output_contract):
            raise ConfigurationError("case.json 的 output_contract 必须声明非空且不重复的字段名")
        collisions = RESERVED_RESULT_FIELDS.intersection(self.output_contract)
        if collisions:
            raise ConfigurationError(
                "output_contract 字段与控制器保留字段冲突: %s" % sorted(collisions)
            )

        self.state_path = self.work / "checkpoint_state.json"
        self.ledger_path = self.output / "run_ledger.json"
        self.result_path = self.output / "result.json"
        self.failures_dir = self.work / "failures"
        self.stages, self.contract = self._validate_plan()
        self.execution_order = self._topological_order()
        self.state = self._load_state()
        self.ledger = self._load_ledger()
        self.current_run: Optional[Dict[str, Any]] = None
        self.run_started_monotonic = 0.0

    # ---------- plan and path validation ----------

    def _expand(self, text: str) -> str:
        replacements = {
            "{plan_dir}": str(self.plan_dir),
            "{input}": str(self.input_dir),
            "{work}": str(self.work),
            "{output}": str(self.output),
        }
        expanded = text
        for marker, value in replacements.items():
            expanded = expanded.replace(marker, value)
        return expanded

    def _resolve_plan_path(self, raw: str) -> Path:
        expanded = self._expand(raw)
        candidate = Path(expanded)
        if not candidate.is_absolute():
            candidate = self.plan_dir / candidate
        return candidate.resolve()

    def _validate_plan(self) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        if not isinstance(self.plan, dict):
            raise ConfigurationError("plan JSON 顶层必须是对象")
        raw_stages = self.plan.get("stages")
        raw_contract = self.plan.get("contract")
        if not isinstance(raw_stages, list) or not raw_stages:
            raise ConfigurationError("plan.stages 必须是非空数组")
        if not isinstance(raw_contract, dict):
            raise ConfigurationError("plan.contract 必须是对象")
        expected = set(self.output_contract)
        actual = set(raw_contract)
        if expected != actual:
            raise ConfigurationError(
                "plan.contract 必须精确覆盖 output_contract；缺失=%s，额外=%s"
                % (sorted(expected - actual), sorted(actual - expected))
            )

        stages: List[Dict[str, Any]] = []
        names = set()
        output_owners: Dict[str, str] = {}
        reserved_paths = {self.state_path, self.ledger_path, self.result_path}
        for index, raw in enumerate(raw_stages):
            if not isinstance(raw, dict):
                raise ConfigurationError("stages[%d] 必须是对象" % index)
            name = raw.get("name")
            if not isinstance(name, str) or not STAGE_NAME_RE.match(name):
                raise ConfigurationError("阶段 name 只能含字母、数字、点、下划线、连字符")
            if name in names:
                raise ConfigurationError("阶段 name 重复: %s" % name)
            names.add(name)
            argv = raw.get("argv")
            inputs = raw.get("inputs")
            outputs = raw.get("outputs")
            depends_on = raw.get("depends_on", [])
            timeout = raw.get("timeout_seconds")
            if (
                not isinstance(argv, list)
                or not argv
                or not all(isinstance(item, str) and item for item in argv)
            ):
                raise ConfigurationError("%s.argv 必须是非空字符串数组" % name)
            if not isinstance(inputs, list) or not all(
                isinstance(item, str) and item for item in inputs
            ):
                raise ConfigurationError("%s.inputs 必须是字符串数组" % name)
            if (
                not isinstance(outputs, list)
                or not outputs
                or not all(isinstance(item, str) and item for item in outputs)
            ):
                raise ConfigurationError("%s.outputs 必须是非空字符串数组" % name)
            if not isinstance(depends_on, list) or not all(
                isinstance(item, str) for item in depends_on
            ):
                raise ConfigurationError("%s.depends_on 必须是字符串数组" % name)
            if len(set(depends_on)) != len(depends_on) or name in depends_on:
                raise ConfigurationError("%s.depends_on 重复或自依赖" % name)
            if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
                raise ConfigurationError("%s.timeout_seconds 必须是正数" % name)
            if float(timeout) <= 0:
                raise ConfigurationError("%s.timeout_seconds 必须是正数" % name)

            input_paths = [self._resolve_plan_path(item) for item in inputs]
            output_paths = [self._resolve_plan_path(item) for item in outputs]
            if len(set(output_paths)) != len(output_paths):
                raise ConfigurationError("%s.outputs 内部重复" % name)
            for path in output_paths:
                if not (is_within(path, self.work) or is_within(path, self.output)):
                    raise ConfigurationError("阶段输出逃逸 work/output: %s" % path)
                if path in reserved_paths or is_within(path, self.failures_dir):
                    raise ConfigurationError("阶段输出占用控制器保留路径: %s" % path)
                owner = output_owners.get(str(path))
                if owner is not None:
                    raise ConfigurationError(
                        "输出被多个阶段声明: %s (%s, %s)" % (path, owner, name)
                    )
                output_owners[str(path)] = name

            # Preserve the raw definition for the fingerprint, while storing
            # resolved paths separately for execution and auditing.
            definition = {
                "name": name,
                "argv": copy.deepcopy(argv),
                "inputs": copy.deepcopy(inputs),
                "outputs": copy.deepcopy(outputs),
                "timeout_seconds": timeout,
                "depends_on": copy.deepcopy(depends_on),
            }
            stages.append(
                {
                    "definition": definition,
                    "name": name,
                    "argv": [self._expand(item) for item in argv],
                    "inputs": input_paths,
                    "outputs": output_paths,
                    "depends_on": list(depends_on),
                    "timeout_seconds": float(timeout),
                }
            )
        by_name = {stage["name"]: stage for stage in stages}
        for stage in stages:
            for dependency in stage["depends_on"]:
                if dependency not in by_name:
                    raise ConfigurationError(
                        "%s 依赖未定义阶段 %s" % (stage["name"], dependency)
                    )

        contract: Dict[str, Any] = {}
        for field, mapping in raw_contract.items():
            if isinstance(mapping, str):
                mapping = {"path": mapping}
            if not isinstance(mapping, dict) or (
                ("path" in mapping) == ("value" in mapping)
            ):
                raise ConfigurationError(
                    "contract.%s 必须是路径字符串，或仅含 path/value 之一的对象" % field
                )
            if "path" in mapping:
                if not isinstance(mapping["path"], str) or not mapping["path"].strip():
                    raise ConfigurationError("contract.%s.path 必须是非空字符串" % field)
                expanded = self._expand(mapping["path"])
                path = Path(expanded)
                if not path.is_absolute():
                    path = self.output / path
                path = path.resolve()
                if not is_within(path, self.output):
                    raise ConfigurationError("契约输出必须位于 output 内: %s" % path)
                if str(path) not in output_owners:
                    raise ConfigurationError("契约文件必须由某一阶段声明产出: %s" % path)
                contract[field] = {
                    "kind": "path",
                    "path": path,
                    "reference": path.relative_to(self.output).as_posix(),
                }
            else:
                contract[field] = {"kind": "value", "value": copy.deepcopy(mapping["value"])}
        return stages, contract

    def _topological_order(self) -> List[Dict[str, Any]]:
        remaining = list(self.stages)
        completed = set()
        ordered: List[Dict[str, Any]] = []
        while remaining:
            progressed = False
            for stage in list(remaining):
                if all(item in completed for item in stage["depends_on"]):
                    ordered.append(stage)
                    completed.add(stage["name"])
                    remaining.remove(stage)
                    progressed = True
            if not progressed:
                raise ConfigurationError("阶段依赖存在环")
        return ordered

    # ---------- persistent state ----------

    def _load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return {
                "schema_version": SCHEMA_VERSION,
                "case_id": copy.deepcopy(self.case_id),
                "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
                "stages": {},
            }
        state = read_json(self.state_path)
        if not isinstance(state, dict) or not isinstance(state.get("stages"), dict):
            raise ConfigurationError("checkpoint_state.json 格式损坏；未覆盖原文件")
        if state.get("case_id") != self.case_id:
            raise ConfigurationError("checkpoint state 的 case_id 与当前 case 不一致")
        return state

    def _load_ledger(self) -> Dict[str, Any]:
        if not self.ledger_path.exists():
            return {
                "schema_version": SCHEMA_VERSION,
                "case_id": copy.deepcopy(self.case_id),
                "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
                "runs": [],
            }
        ledger = read_json(self.ledger_path)
        if not isinstance(ledger, dict) or not isinstance(ledger.get("runs"), list):
            raise ConfigurationError("run_ledger.json 格式损坏；未覆盖原文件")
        if ledger.get("case_id") != self.case_id:
            raise ConfigurationError("ledger 的 case_id 与当前 case 不一致")
        return ledger

    def _event(self, event: str, stage: Optional[str] = None, **details: Any) -> None:
        if self.current_run is None:
            return
        record = {"at": utc_now(), "event": event}
        if stage is not None:
            record["stage"] = stage
        record.update(details)
        self.current_run["events"].append(record)

    def _persist_state(self) -> None:
        atomic_write_json(self.state_path, self.state)

    def _persist_ledger(self) -> None:
        atomic_write_json(self.ledger_path, self.ledger)

    def _sources(self) -> List[Dict[str, Any]]:
        candidates: List[Tuple[Path, str]] = [
            (self.case_path, "case"),
            (self.plan_path, "plan"),
        ]
        for stage in self.execution_order:
            for path in stage["inputs"]:
                candidates.append((path, "stage_input:%s" % stage["name"]))
        seen = set()
        sources = []
        for path, role in candidates:
            key = (str(path), role)
            if key in seen:
                continue
            seen.add(key)
            try:
                sources.append(file_record(path, role))
            except StagePreparationError:
                sources.append({"path": str(path), "role": role, "missing": True})
        return sources

    def _contract_values(self, require_complete: bool) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        values: Dict[str, Any] = {}
        problems: List[Dict[str, Any]] = []
        for field in sorted(self.contract):
            mapping = self.contract[field]
            if mapping["kind"] == "path":
                path = mapping["path"]
                try:
                    record = file_record(path, "contract:%s" % field)
                    if not is_within(path.resolve(), self.output):
                        raise StagePreparationError("契约路径逃逸 output")
                    values[field] = mapping["reference"]
                except StagePreparationError as exc:
                    values[field] = None
                    problems.append(
                        {"code": "MISSING_CONTRACT_FILE", "field": field, "message": str(exc)}
                    )
            else:
                value = copy.deepcopy(mapping["value"])
                if nonempty_contract_value(value):
                    values[field] = value
                else:
                    values[field] = None
                    problems.append(
                        {
                            "code": "EMPTY_CONTRACT_VALUE",
                            "field": field,
                            "message": "契约结构化值为空或含空叶子",
                        }
                    )
        if require_complete and problems:
            return values, problems
        return values, problems

    def _write_result(
        self,
        status: str,
        exceptions: List[Dict[str, Any]],
        uncertainty: List[str],
    ) -> None:
        values, contract_problems = self._contract_values(require_complete=False)
        if status == "success":
            if contract_problems:
                raise ConfigurationError("内部错误：带契约问题尝试 seal success")
        combined_exceptions: List[Dict[str, Any]] = []
        seen_exceptions = set()
        for item in exceptions + contract_problems:
            key = canonical_json(item)
            if key not in seen_exceptions:
                seen_exceptions.add(key)
                combined_exceptions.append(item)
        result: Dict[str, Any] = {"case_id": copy.deepcopy(self.case_id)}
        result.update(values)
        result.update(
            {
                "status": status,
                "sources": self._sources(),
                "uncertainty": uncertainty,
                "change_records": copy.deepcopy(self.current_run["events"])
                if self.current_run is not None
                else [],
                "exceptions": combined_exceptions,
                "controller": {
                    "schema_version": SCHEMA_VERSION,
                    "mode": self.mode,
                    "ledger": str(self.ledger_path),
                    "checkpoint_state": str(self.state_path),
                    "success_requires": [
                        "all_stages_success_or_validly_skipped",
                        "all_declared_output_hashes_unchanged",
                        "complete_nonempty_output_contract",
                    ],
                },
                "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
            }
        )
        atomic_write_json(self.result_path, result)

    def _begin_run(self) -> None:
        self.run_started_monotonic = time.monotonic()
        self.current_run = {
            "run_index": len(self.ledger["runs"]) + 1,
            "mode": self.mode,
            "started_at": utc_now(),
            "status": "partial",
            "budget_seconds": self.budget_seconds,
            "plan_sha256": sha256_file(self.plan_path),
            "stages": {},
            "events": [],
        }
        self.ledger["runs"].append(self.current_run)
        self._event("run_started")
        self._persist_ledger()
        # This is intentionally the first result write of every run/finalize.
        self._write_result(
            "partial",
            [],
            ["运行尚未完成；声明产物与输出契约尚未全部通过校验。"],
        )

    # ---------- fingerprinting and checkpoints ----------

    def _fingerprint(self, stage: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
        input_records = [
            file_record(path, "stage_input:%s" % stage["name"]) for path in stage["inputs"]
        ]
        payload = {
            "fingerprint_version": SCHEMA_VERSION,
            "stage_definition": stage["definition"],
            "resolved_argv": stage["argv"],
            "code_and_input_files": input_records,
        }
        return sha256_text(canonical_json(payload)), input_records

    def _output_records(self, stage: Dict[str, Any]) -> List[Dict[str, Any]]:
        records = []
        for path in stage["outputs"]:
            resolved = path.resolve()
            if not (is_within(resolved, self.work) or is_within(resolved, self.output)):
                raise StagePreparationError("阶段输出解析后逃逸 work/output: %s" % path)
            records.append(file_record(path, "stage_output:%s" % stage["name"]))
        return records

    def _skip_reason(
        self,
        stage: Dict[str, Any],
        fingerprint: str,
        dependency_rerun: bool,
    ) -> Tuple[bool, str, Optional[List[Dict[str, Any]]]]:
        previous = self.state["stages"].get(stage["name"])
        if dependency_rerun:
            return False, "dependency_rerun", None
        if not previous:
            return False, "no_checkpoint", None
        if previous.get("status") != "success":
            return False, "previous_not_success", None
        if previous.get("fingerprint") != fingerprint:
            return False, "definition_or_input_changed", None
        try:
            current_outputs = self._output_records(stage)
        except StagePreparationError:
            return False, "output_missing_or_unreadable", None
        previous_outputs = previous.get("outputs")
        if not isinstance(previous_outputs, list):
            return False, "checkpoint_outputs_missing", None
        previous_hashes = {
            item.get("path"): item.get("sha256")
            for item in previous_outputs
            if isinstance(item, dict)
        }
        current_hashes = {item["path"]: item["sha256"] for item in current_outputs}
        if set(previous_hashes) != set(current_hashes):
            return False, "output_declaration_changed", None
        if previous_hashes != current_hashes:
            return False, "output_changed", None
        return True, "valid_checkpoint", current_outputs

    def _next_attempt(self, stage_name: str) -> int:
        previous = self.state["stages"].get(stage_name, {})
        attempt = int(previous.get("attempts", 0)) + 1
        while (self.failures_dir / stage_name / ("attempt_%04d" % attempt)).exists():
            attempt += 1
        return attempt

    def _failure_scene(
        self,
        stage: Dict[str, Any],
        attempt: int,
        failure: Dict[str, Any],
        stdout: str,
        stderr: str,
        fingerprint: Optional[str],
        input_records: List[Dict[str, Any]],
    ) -> Path:
        scene = self.failures_dir / stage["name"] / ("attempt_%04d" % attempt)
        scene.mkdir(parents=True, exist_ok=False)
        atomic_write_text(scene / "stdout.txt", stdout)
        atomic_write_text(scene / "stderr.txt", stderr)
        metadata = {
            "schema_version": SCHEMA_VERSION,
            "case_id": copy.deepcopy(self.case_id),
            "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
            "stage": stage["name"],
            "attempt": attempt,
            "captured_at": utc_now(),
            "failure": failure,
            "stage_definition": stage["definition"],
            "resolved_argv": stage["argv"],
            "fingerprint": fingerprint,
            "inputs": input_records,
            "declared_outputs": [str(path) for path in stage["outputs"]],
            "note": "未清理阶段部分产物；可结合日志与 checkpoint 修复后续跑。",
        }
        atomic_write_json(scene / "failure.json", metadata)
        return scene

    def _set_stage_state(self, name: str, value: Dict[str, Any]) -> None:
        self.state["stages"][name] = value
        self._persist_state()

    def _record_failure(
        self,
        stage: Dict[str, Any],
        failure: Dict[str, Any],
        stdout: str = "",
        stderr: str = "",
        fingerprint: Optional[str] = None,
        input_records: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        assert self.current_run is not None
        name = stage["name"]
        attempt = self._next_attempt(name)
        scene = self._failure_scene(
            stage,
            attempt,
            failure,
            stdout,
            stderr,
            fingerprint,
            input_records or [],
        )
        previous = self.state["stages"].get(name, {})
        self._set_stage_state(
            name,
            {
                "status": "failed",
                "fingerprint": fingerprint,
                "attempts": attempt,
                "failure": failure,
                "failure_scene": str(scene),
                "updated_at": utc_now(),
            },
        )
        run_record = {
            "status": "failed",
            "fingerprint": fingerprint,
            "failure": failure,
            "failure_scene": str(scene),
            "attempt": attempt,
        }
        self.current_run["stages"][name] = run_record
        self._event("stage_failed", name, **run_record)
        self._persist_ledger()
        self._write_result(
            "partial",
            [dict(failure, stage=name, failure_scene=str(scene))],
            ["阶段 %s 失败；失败后的依赖阶段不得运行，已有产物仅为部分结果。" % name],
        )

    # ---------- execution ----------

    def _remaining_budget(self) -> float:
        return self.budget_seconds - (time.monotonic() - self.run_started_monotonic)

    def _launch(self, stage: Dict[str, Any]) -> Tuple[int, str, str, float, bool]:
        timeout = min(stage["timeout_seconds"], max(0.001, self._remaining_budget()))
        environment = os.environ.copy()
        environment["PYTHONHASHSEED"] = "0"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        started = time.monotonic()
        process = subprocess.Popen(
            stage["argv"],
            cwd=str(self.work),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            env=environment,
        )
        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            # TimeoutExpired already owns the bytes buffered so far.  A second
            # communicate() both duplicates those bytes and, on some runtimes,
            # can wait on inherited pipe descriptors despite the direct kill.
            stdout = as_text(exc.stdout)
            stderr = as_text(exc.stderr)
            process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()
        duration = time.monotonic() - started
        return process.returncode, stdout, stderr, duration, timed_out

    def _execute_stage(
        self,
        stage: Dict[str, Any],
        reason: str,
        fingerprint: str,
        input_records: List[Dict[str, Any]],
    ) -> None:
        assert self.current_run is not None
        name = stage["name"]
        attempt = self._next_attempt(name)
        self._set_stage_state(
            name,
            {
                "status": "running",
                "fingerprint": fingerprint,
                "inputs": input_records,
                # Commit the attempt number only with its success/failure scene.
                "attempts": int(self.state["stages"].get(name, {}).get("attempts", 0)),
                "started_at": utc_now(),
            },
        )
        self.current_run["stages"][name] = {
            "status": "running",
            "reason": reason,
            "fingerprint": fingerprint,
            "attempt": attempt,
        }
        self._event("stage_started", name, reason=reason, fingerprint=fingerprint)
        self._persist_ledger()
        for path in stage["outputs"]:
            path.parent.mkdir(parents=True, exist_ok=True)
        try:
            exit_code, stdout, stderr, duration, timed_out = self._launch(stage)
        except (OSError, ValueError) as exc:
            self._record_failure(
                stage,
                {
                    "failure_kind": "launch_error",
                    "exit_code": None,
                    "duration_seconds": 0.0,
                    "message": str(exc),
                },
                fingerprint=fingerprint,
                input_records=input_records,
            )
            return
        process_details = {
            "exit_code": exit_code,
            "duration_seconds": round(duration, 6),
            "timed_out": timed_out,
            "stdout_sha256": sha256_text(stdout),
            "stderr_sha256": sha256_text(stderr),
        }
        if timed_out:
            self._record_failure(
                stage,
                dict(
                    process_details,
                    failure_kind="timeout",
                    message="超过阶段超时或本次总预算的剩余额度",
                ),
                stdout,
                stderr,
                fingerprint,
                input_records,
            )
            return
        if exit_code != 0:
            self._record_failure(
                stage,
                dict(process_details, failure_kind="nonzero_exit", message="阶段进程非零退出"),
                stdout,
                stderr,
                fingerprint,
                input_records,
            )
            return
        try:
            output_records = self._output_records(stage)
        except StagePreparationError as exc:
            self._record_failure(
                stage,
                dict(
                    process_details,
                    failure_kind="missing_or_invalid_output",
                    message=str(exc),
                ),
                stdout,
                stderr,
                fingerprint,
                input_records,
            )
            return
        checkpoint = {
            "status": "success",
            "fingerprint": fingerprint,
            "resolved_argv": stage["argv"],
            "inputs": input_records,
            "outputs": output_records,
            "attempts": attempt,
            "process": process_details,
            "completed_at": utc_now(),
        }
        # The success checkpoint is committed only after every output hashes.
        self._set_stage_state(name, checkpoint)
        self.current_run["stages"][name] = {
            "status": "success",
            "reason": reason,
            "fingerprint": fingerprint,
            "attempt": attempt,
            "process": process_details,
            "outputs": output_records,
        }
        self._event("stage_succeeded", name, reason=reason, fingerprint=fingerprint)
        self._persist_ledger()
        self._write_result(
            "partial",
            self._run_exceptions(),
            ["阶段 %s 已成功，但完整链条尚未封口；本轮既有异常仍保留。" % name],
        )

    def _block_stage(self, stage: Dict[str, Any], failed_dependencies: List[str]) -> None:
        assert self.current_run is not None
        name = stage["name"]
        previous = self.state["stages"].get(name, {})
        self._set_stage_state(
            name,
            {
                "status": "blocked",
                "attempts": int(previous.get("attempts", 0)),
                "blocked_by": failed_dependencies,
                "updated_at": utc_now(),
            },
        )
        self.current_run["stages"][name] = {
            "status": "blocked",
            "blocked_by": failed_dependencies,
        }
        self._event("stage_blocked", name, blocked_by=failed_dependencies)
        self._persist_ledger()

    def run(self) -> int:
        """Execute/resume the DAG and seal only after a complete final audit."""

        self._begin_run()
        for stage in self.execution_order:
            assert self.current_run is not None
            name = stage["name"]
            dependency_records = [
                self.current_run["stages"].get(item, {"status": "missing"})
                for item in stage["depends_on"]
            ]
            failed_dependencies = [
                dependency
                for dependency, record in zip(stage["depends_on"], dependency_records)
                if record.get("status") not in {"success", "skipped"}
            ]
            if failed_dependencies:
                self._block_stage(stage, failed_dependencies)
                continue
            dependency_rerun = any(
                record.get("status") == "success" for record in dependency_records
            )
            try:
                fingerprint, input_records = self._fingerprint(stage)
            except StagePreparationError as exc:
                self._record_failure(
                    stage,
                    {
                        "failure_kind": "input_or_fingerprint_error",
                        "exit_code": None,
                        "duration_seconds": 0.0,
                        "message": str(exc),
                    },
                )
                continue
            should_skip, reason, output_records = self._skip_reason(
                stage, fingerprint, dependency_rerun
            )
            if should_skip:
                previous = self.state["stages"][name]
                self.current_run["stages"][name] = {
                    "status": "skipped",
                    "reason": reason,
                    "fingerprint": fingerprint,
                    "outputs": output_records,
                    "checkpoint_completed_at": previous.get("completed_at"),
                }
                self._event("stage_skipped", name, reason=reason, fingerprint=fingerprint)
                self._persist_ledger()
                continue
            self._execute_stage(stage, reason, fingerprint, input_records)
        return self._finish_run()

    # ---------- final audit / verify / finalize ----------

    def _audit_artifacts(self) -> List[Dict[str, Any]]:
        problems: List[Dict[str, Any]] = []
        for stage in self.execution_order:
            name = stage["name"]
            previous = self.state["stages"].get(name)
            if not previous or previous.get("status") != "success":
                problems.append(
                    {
                        "code": "STAGE_NOT_SUCCESSFUL",
                        "stage": name,
                        "message": "无可用 success checkpoint",
                    }
                )
                continue
            try:
                fingerprint, _ = self._fingerprint(stage)
                if fingerprint != previous.get("fingerprint"):
                    problems.append(
                        {
                            "code": "FINGERPRINT_CHANGED",
                            "stage": name,
                            "message": "阶段定义、argv、代码或输入已变化",
                        }
                    )
                output_records = self._output_records(stage)
                expected = {
                    item.get("path"): item.get("sha256")
                    for item in previous.get("outputs", [])
                }
                actual = {item["path"]: item["sha256"] for item in output_records}
                if expected != actual:
                    problems.append(
                        {
                            "code": "OUTPUT_HASH_CHANGED",
                            "stage": name,
                            "message": "声明输出缺失、集合变化或哈希变化",
                        }
                    )
            except StagePreparationError as exc:
                problems.append(
                    {"code": "AUDIT_FILE_ERROR", "stage": name, "message": str(exc)}
                )
        _, contract_problems = self._contract_values(require_complete=True)
        problems.extend(contract_problems)
        return problems

    def _run_exceptions(self) -> List[Dict[str, Any]]:
        if self.current_run is None:
            return []
        exceptions = []
        for name, record in self.current_run["stages"].items():
            if record.get("status") == "failed":
                exceptions.append(
                    dict(
                        record.get("failure", {}),
                        stage=name,
                        failure_scene=record.get("failure_scene"),
                    )
                )
            elif record.get("status") == "blocked":
                exceptions.append(
                    {
                        "code": "DEPENDENCY_BLOCKED",
                        "stage": name,
                        "blocked_by": record.get("blocked_by", []),
                    }
                )
        return exceptions

    def _finish_run(self) -> int:
        assert self.current_run is not None
        run_exceptions = self._run_exceptions()
        audit_problems = self._audit_artifacts()
        success = not run_exceptions and not audit_problems
        self.current_run["finished_at"] = utc_now()
        self.current_run["duration_seconds"] = round(
            time.monotonic() - self.run_started_monotonic, 6
        )
        self.current_run["status"] = "success" if success else "partial"
        self._event("run_finished", status=self.current_run["status"])
        self._persist_ledger()
        if success:
            self._write_result("success", [], [])
        else:
            uncertainty = [
                "当前结果未通过完整阶段与契约审计；不可视为完整科研结论。",
                "已存在的产物被保留，修复后使用相同命令续跑。",
            ]
            self._write_result("partial", run_exceptions + audit_problems, uncertainty)
        summary = {
            "status": "success" if success else "partial",
            "exit_code": 0 if success else 2,
            "case_id": copy.deepcopy(self.case_id),
            "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
            "result": str(self.result_path),
            "ledger": str(self.ledger_path),
            "stages": self.current_run["stages"],
            "audit_problems": audit_problems,
        }
        print(canonical_json(summary), end="")
        return 0 if success else 2

    def finalize(self) -> int:
        """Audit existing artifacts without executing stages, then write result."""

        self._begin_run()
        problems = self._audit_artifacts()
        assert self.current_run is not None
        self.current_run["finished_at"] = utc_now()
        self.current_run["status"] = "success" if not problems else "partial"
        self._event("finalize_audited", status=self.current_run["status"])
        self._persist_ledger()
        if problems:
            self._write_result(
                "partial",
                problems,
                ["finalize 只审计、不执行；请先修复并用 run 续跑。"],
            )
        else:
            self._write_result("success", [], [])
        summary = {
            "status": self.current_run["status"],
            "exit_code": 0 if not problems else 2,
            "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
            "audit_problems": problems,
            "result": str(self.result_path),
        }
        print(canonical_json(summary), end="")
        return 0 if not problems else 2

    def verify(self) -> int:
        """Read-only audit of checkpoints, artifacts, contract, and result.json."""

        problems = self._audit_artifacts()
        result = None
        if not self.result_path.exists():
            problems.append({"code": "RESULT_MISSING", "message": str(self.result_path)})
        else:
            result = read_json(self.result_path)
            if not isinstance(result, dict):
                problems.append({"code": "RESULT_NOT_OBJECT"})
            else:
                if result.get("case_id") != self.case_id:
                    problems.append({"code": "RESULT_CASE_ID_MISMATCH"})
                if result.get("status") != "success":
                    problems.append({"code": "RESULT_NOT_SUCCESS"})
                expected_values, _ = self._contract_values(require_complete=True)
                for field, expected in expected_values.items():
                    if field not in result:
                        problems.append({"code": "RESULT_FIELD_MISSING", "field": field})
                    elif result.get(field) != expected:
                        problems.append({"code": "RESULT_FIELD_MISMATCH", "field": field})
        report = {
            "status": "success" if not problems else "partial",
            "synthetic": bool(self.case.get("synthetic") or self.plan.get("synthetic")),
            "valid": not problems,
            "exit_code": 0 if not problems else 2,
            "case_id": copy.deepcopy(self.case_id),
            "problems": problems,
            "result": str(self.result_path),
        }
        print(canonical_json(report), end="")
        return 0 if not problems else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="多阶段分析 checkpoint、失败现场、断点续跑与契约封口控制器"
    )
    parser.add_argument("--case", required=True, help="包含 case_id/output_contract 的 case.json")
    parser.add_argument("--plan", required=True, help="包含 stages/contract 的 plan JSON")
    parser.add_argument("--work", required=True, help="状态、中间产物和失败现场目录")
    parser.add_argument("--output", required=True, help="最终产物、ledger 与 result.json 目录")
    parser.add_argument("--input", default="/input", help="只读输入根目录，默认 /input")
    parser.add_argument(
        "--mode",
        choices=("run", "verify", "finalize"),
        default="run",
        help="run 执行/续跑；verify 只读核验；finalize 不执行、仅审计并写结果",
    )
    parser.add_argument(
        "--budget-seconds",
        type=float,
        default=DEFAULT_BUDGET_SECONDS,
        help="单次 run 的总进程预算，默认 900 秒",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        runner = CheckpointRunner(args)
        if args.mode == "run":
            return runner.run()
        if args.mode == "verify":
            return runner.verify()
        return runner.finalize()
    except ConfigurationError as exc:
        print(
            canonical_json(
                {"status": "configuration_error", "exit_code": 3, "error": str(exc)}
            ),
            end="",
            file=sys.stderr,
        )
        return 3
    except Exception as exc:  # Keep unexpected failures machine-readable and nonzero.
        print(
            canonical_json(
                {
                    "status": "controller_error",
                    "exit_code": 3,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
            ),
            end="",
            file=sys.stderr,
        )
        return 3


if __name__ == "__main__":
    sys.exit(main())
