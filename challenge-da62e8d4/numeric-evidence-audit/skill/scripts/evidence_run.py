#!/usr/bin/env python3
"""Execute an explicit two-candidate plan and preserve its provenance evidence.

Standard library only. This tool audits what ran; it is not a mathematical oracle.
"""
from __future__ import annotations

import argparse
import datetime as datetime_module
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import sys
import time
from typing import Any

VERSION = "1.0.0"
ALLOWED_PLACEHOLDERS = {"plan_dir", "work_dir", "output_dir", "json_out"}
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
IDENTIFIER = re.compile(r"^[A-Za-z0-9_.-]+$")
STANDARD_FIELDS = {"case_id", "status", "sources", "uncertainty", "change_records"}


class PlanError(ValueError):
    """The execution plan is unsafe or incomplete."""


def now_utc() -> str:
    return datetime_module.datetime.now(datetime_module.timezone.utc).isoformat()


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PlanError(f"cannot load UTF-8 JSON {path}: {exc}") from exc


def finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlanError(f"{label} must be a finite JSON number")
    result = float(value)
    if not math.isfinite(result):
        raise PlanError(f"{label} must be finite")
    return result


def path_from(plan_dir: Path, raw: str) -> Path:
    candidate = Path(raw)
    return candidate.resolve() if candidate.is_absolute() else (plan_dir / candidate).resolve()


def file_record(path: Path, role: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {"path": str(path), "role": role, "loaded": False}
    if extra:
        record.update(extra)
    try:
        data = path.read_bytes()
        record.update({"loaded": True, "bytes": len(data), "sha256": digest_bytes(data)})
    except OSError as exc:
        record["error"] = f"{type(exc).__name__}: {exc}"
    return record


def render(text: str, values: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise PlanError(f"unresolved placeholder {{{key}}}")
        return values[key]
    return PLACEHOLDER.sub(replace, text)


def validate_plan(plan: dict[str, Any]) -> None:
    if plan.get("schema_version") != "1.0":
        raise PlanError("schema_version must be '1.0'")
    if plan.get("evaluation_mode", "formal") not in {"formal", "synthetic"}:
        raise PlanError("evaluation_mode must be formal or synthetic")
    candidates = plan.get("candidates")
    if not isinstance(candidates, list) or len(candidates) < 2:
        raise PlanError("at least two explicit candidates are required")
    seen: set[str] = set()
    for index, candidate in enumerate(candidates):
        label = f"candidates[{index}]"
        if not isinstance(candidate, dict):
            raise PlanError(f"{label} must be an object")
        identifier = candidate.get("id")
        if not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier):
            raise PlanError(f"{label}.id is invalid")
        if identifier in seen:
            raise PlanError(f"duplicate candidate id {identifier}")
        seen.add(identifier)
        argv = candidate.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(item, str) and item for item in argv):
            raise PlanError(f"{label}.argv must be an explicit nonempty string array")
        for argument in argv:
            unknown = set(PLACEHOLDER.findall(argument)) - ALLOWED_PLACEHOLDERS
            if unknown:
                raise PlanError(f"{label}.argv has unsupported placeholders: {sorted(unknown)}")
        timeout = candidate.get("timeout_seconds")
        finite_number(timeout, f"{label}.timeout_seconds")
        if float(timeout) <= 0:
            raise PlanError(f"{label}.timeout_seconds must be positive")
        output = candidate.get("output")
        if not isinstance(output, dict) or output.get("mode") not in {"last_json_line", "json_file"}:
            raise PlanError(f"{label}.output.mode must be last_json_line or json_file")
        if output["mode"] == "json_file" and not isinstance(output.get("path"), str):
            raise PlanError(f"{label}.output.path is required for json_file")
        if candidate.get("cwd", "{plan_dir}") is not None and not isinstance(candidate.get("cwd", "{plan_dir}"), str):
            raise PlanError(f"{label}.cwd must be a string")
    decisions = plan.get("parameter_decisions")
    if not isinstance(decisions, list) or not decisions:
        raise PlanError("parameter_decisions must record every consequential run parameter")
    for index, decision in enumerate(decisions):
        if not isinstance(decision, dict):
            raise PlanError(f"parameter_decisions[{index}] must be an object")
        for key in ("name", "value", "basis", "source_id", "locator"):
            if key not in decision:
                raise PlanError(f"parameter_decisions[{index}] lacks {key}")
        if decision["basis"] not in {"paper_explicit", "supplement_explicit", "repository_explicit", "inferred_from_code", "operator_choice"}:
            raise PlanError(f"parameter_decisions[{index}].basis is not an allowed provenance class")
    targets = plan.get("paper_targets", {})
    if not isinstance(targets, dict):
        raise PlanError("paper_targets must be a metric mapping")
    for metric, target in targets.items():
        if not isinstance(target, dict):
            raise PlanError(f"paper_targets.{metric} must be an object")
        finite_number(target.get("value"), f"paper_targets.{metric}.value")
        tolerance = target.get("tolerance")
        if not isinstance(tolerance, dict):
            raise PlanError(f"paper_targets.{metric}.tolerance must be declared before execution")
        for key in ("abs", "rel"):
            finite_number(tolerance.get(key), f"paper_targets.{metric}.tolerance.{key}")
            if float(tolerance[key]) < 0:
                raise PlanError("tolerances cannot be negative")
        for key in ("source_id", "locator"):
            if not isinstance(target.get(key), str) or not target[key]:
                raise PlanError(f"paper_targets.{metric} lacks {key}")
    if not isinstance(plan.get("materials", []), list):
        raise PlanError("materials must be an array")
    if not isinstance(plan.get("contract_values", {}), dict):
        raise PlanError("contract_values must be an object")
    if not isinstance(plan.get("environment_keys", []), list) or not all(isinstance(key, str) for key in plan.get("environment_keys", [])):
        raise PlanError("environment_keys must be an explicit string array; secrets must not be included")
    for key in plan.get("environment_keys", []):
        if any(token in key.upper() for token in ("TOKEN", "PASSWORD", "SECRET", "CREDENTIAL", "API_KEY")):
            raise PlanError(f"refusing to record potentially sensitive environment variable {key}")


def contract_fields(case: dict[str, Any]) -> list[str]:
    """Accept common field mappings/lists without treating schema containers as outputs."""
    contract = case.get("output_contract", {})
    names: list[str] = []

    def add_items(value: Any) -> None:
        if isinstance(value, str):
            if value:
                names.append(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    if item:
                        names.append(item)
                elif isinstance(item, dict):
                    name = item.get("name", item.get("key"))
                    if isinstance(name, str) and name:
                        names.append(name)
        elif isinstance(value, dict):
            names.extend(str(key) for key in value if key)

    if isinstance(contract, dict):
        containers = [key for key in ("fields", "required_fields", "properties", "required") if key in contract]
        if containers:
            for key in containers:
                add_items(contract[key])
        else:
            add_items(contract)
    else:
        add_items(contract)
    return list(dict.fromkeys(names))


def case_identifier(case: dict[str, Any], plan: dict[str, Any]) -> str | int | None:
    value = case.get("case_id", plan.get("case_id"))
    if isinstance(value, str) and value.strip():
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def run_process(argv: list[str], cwd: Path, timeout: float, deadline: float, environment_keys: list[str]) -> dict[str, Any]:
    started = time.monotonic()
    record: dict[str, Any] = {
        "argv": argv,
        "cwd": str(cwd),
        "started_at": now_utc(),
        "requested_timeout_seconds": timeout,
        "timed_out": False,
        "selected_environment": {key: os.environ.get(key) for key in environment_keys},
    }
    remaining = deadline - started
    if remaining <= 0:
        record.update({"exit_code": None, "stdout": "", "stderr": "", "launch_error": "global run budget exhausted"})
        return record
    effective = min(timeout, max(0.001, remaining - 0.02))
    record["effective_timeout_seconds"] = effective
    process: subprocess.Popen[bytes] | None = None
    try:
        process = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=(os.name == "posix"),
            env={**os.environ, "PYTHONHASHSEED": "0"},
        )
        stdout, stderr = process.communicate(timeout=effective)
        record.update({
            "exit_code": process.returncode,
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"),
        })
    except subprocess.TimeoutExpired:
        record["timed_out"] = True
        if process is not None:
            try:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            stdout, stderr = process.communicate()
            record.update({
                "exit_code": process.returncode,
                "stdout": stdout.decode("utf-8", errors="replace"),
                "stderr": stderr.decode("utf-8", errors="replace"),
            })
        record["launch_error"] = "timeout; candidate process group terminated"
    except (OSError, ValueError) as exc:
        record.update({"exit_code": None, "stdout": "", "stderr": "", "launch_error": f"{type(exc).__name__}: {exc}"})
    record["duration_seconds"] = time.monotonic() - started
    record["finished_at"] = now_utc()
    return record


def parse_output(candidate: dict[str, Any], execution: dict[str, Any], values: dict[str, str], cwd: Path) -> tuple[Any, dict[str, Any]]:
    output = candidate["output"]
    if output["mode"] == "last_json_line":
        lines = [line for line in execution["stdout"].splitlines() if line.strip()]
        location = "last nonempty stdout line"
        if not lines:
            return None, {"status": "failed", "location": location, "error": "no nonempty stdout line"}
        text = lines[-1]
    else:
        output_path = Path(render(output["path"], values))
        if not output_path.is_absolute():
            output_path = cwd / output_path
        output_path = output_path.resolve()
        location = str(output_path)
        try:
            text = output_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return None, {"status": "failed", "location": location, "error": str(exc)}
    try:
        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise ValueError("top-level candidate output must be an object")
        return payload, {"status": "parsed", "location": location, "error": None}
    except (json.JSONDecodeError, ValueError) as exc:
        return None, {"status": "failed", "location": location, "error": str(exc)}


def compare_targets(payload: Any, targets: dict[str, Any]) -> list[dict[str, Any]]:
    comparisons: list[dict[str, Any]] = []
    for metric, target in targets.items():
        item: dict[str, Any] = {
            "metric": metric,
            "paper_value": target["value"],
            "paper_source_id": target["source_id"],
            "paper_locator": target["locator"],
            "frozen_tolerance": target["tolerance"],
        }
        if not isinstance(payload, dict) or metric not in payload:
            item.update({"status": "not_available", "reason": "candidate did not report this metric"})
        else:
            try:
                actual = finite_number(payload[metric], f"candidate metric {metric}")
                expected = float(target["value"])
                absolute_error = abs(actual - expected)
                bound = float(target["tolerance"]["abs"]) + float(target["tolerance"]["rel"]) * max(abs(actual), abs(expected))
                item.update({
                    "status": "matched" if absolute_error <= bound else "mismatched",
                    "actual_value": actual,
                    "absolute_error": absolute_error,
                    "tolerance_bound": bound,
                })
            except PlanError as exc:
                item.update({"status": "not_available", "reason": str(exc)})
        comparisons.append(item)
    return comparisons


def witness_complete(plan: dict[str, Any]) -> bool:
    witness = plan.get("completion_witness")
    required = {
        "materials_reviewed",
        "parameter_provenance_complete",
        "paper_comparisons_reviewed",
        "difference_attribution",
        "raw_data_repository_status",
    }
    return isinstance(witness, dict) and all(isinstance(witness.get(key), (dict, list)) and bool(witness[key]) for key in required)


def build_result(report: dict[str, Any], plan: dict[str, Any], case: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    candidates = report["candidates"]
    defaults: dict[str, Any] = {
        "reproduction_summary": {
            "statement": "Provenance-bound execution audit; not an independent mathematical proof.",
            "completion_status": report["completion_status"],
        },
        "parameter_provenance": plan["parameter_decisions"],
        "execution_evidence": [
            {"candidate_id": item["id"], "exit_code": item.get("process", {}).get("exit_code"),
             "parse_status": item.get("parse", {}).get("status"), "argv": item.get("process", {}).get("argv")}
            for item in candidates
        ],
        "metric_comparison": [dict(candidate_id=item["id"], comparisons=item.get("paper_comparisons", [])) for item in candidates],
        "difference_attribution": {
            "status": "requires_case_specific_review",
            "note": "Observed differences do not by themselves identify implementation, data, parameter, or environment causes.",
        },
    }
    for key, value in plan.get("contract_values", {}).items():
        if isinstance(defaults.get(key), dict) and isinstance(value, dict):
            defaults[key] = {**defaults[key], **value}
        else:
            defaults[key] = value
    fields = contract_fields(case)
    known = set(defaults) | STANDARD_FIELDS | {"evidence_ledger_path", "plan_sha256", "audit_scope"}
    missing = [field for field in fields if field not in known]
    execution_ok = len(candidates) >= 2 and all(
        item.get("process", {}).get("exit_code") == 0 and item.get("parse", {}).get("status") == "parsed"
        for item in candidates
    )
    sources_ok = all(source.get("loaded") for source in report["sources"])
    identifier = case_identifier(case, plan)
    if identifier is None or report.get("fatal_error"):
        status = "unable"
    elif (
        plan.get("evaluation_mode", "formal") == "synthetic"
        or not execution_ok
        or not sources_ok
        or missing
        or not witness_complete(plan)
        or report["completion_status"] != "complete"
    ):
        status = "partial"
    else:
        status = "success"
    report["status"] = status
    result: dict[str, Any] = {}
    for field in fields:
        result[field] = defaults.get(field, {
            "status": "not_populated_by_evidence_runner",
            "reason": "The Agent must supply case-specific evidence for this declared field; it was not invented.",
        })
    uncertainties = list(report["uncertainties"])
    if missing:
        uncertainties.append("Output contract fields still require evidence: " + ", ".join(missing))
    result.update({
        "case_id": identifier,
        "status": status,
        "sources": report["sources"],
        "uncertainty": list(dict.fromkeys(uncertainties)),
        "change_records": [
            {"action": "explicit_argv_execution_mode", "detail": "No shell command strings or candidate discovery are used; per-candidate attempts are recorded in the ledger."},
            {"action": "runner_modified_candidate_or_input_files", "value": False},
            {"action": "generated", "paths": [str(output_dir / "evidence_ledger.json"), str(output_dir / "evidence_report.md"), str(output_dir / "result.json")]},
        ],
        "evidence_ledger_path": str(output_dir / "evidence_ledger.json"),
        "plan_sha256": report["plan_sha256"],
        "audit_scope": "source provenance, parameter decisions, actual environment and execution, candidate-reported metrics versus declared paper targets",
    })
    if missing:
        result["missing_required_evidence"] = missing
    return result


def markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Provenance-bound numerical execution audit",
        "",
        f"- Result status: **{report['status']}**",
        f"- Execution completion: **{report['completion_status']}**",
        f"- Plan SHA-256: `{report['plan_sha256']}`",
        "",
        "> This ledger records what ran. Candidate-reported values and paper targets are not independent mathematical truth.",
        "",
        "## Parameter decisions",
        "",
    ]
    for decision in report["parameter_decisions"]:
        lines.append(f"- `{decision['name']}` = `{decision['value']}`; basis `{decision['basis']}`; source `{decision['source_id']}` at {decision['locator']}.")
    lines.extend(["", "## Actual candidate runs", ""])
    for candidate in report["candidates"]:
        process = candidate.get("process", {})
        lines.extend([
            f"### {candidate['id']}",
            "",
            f"- argv: `{json.dumps(process.get('argv', []), ensure_ascii=False)}`",
            f"- exit code: `{process.get('exit_code')}`; timed out: `{process.get('timed_out')}`",
            f"- parse: **{candidate.get('parse', {}).get('status', 'not_run')}**",
            "",
        ])
        for comparison in candidate.get("paper_comparisons", []):
            lines.append(f"- {comparison['metric']}: **{comparison['status']}**; actual={comparison.get('actual_value')}; paper={comparison['paper_value']}; error={comparison.get('absolute_error')}; bound={comparison.get('tolerance_bound')}.")
        if not candidate.get("paper_comparisons"):
            lines.append("- No declared paper target comparison was available.")
        lines.extend(["", "stdout:", "", "```text", process.get("stdout", ""), "```", "", "stderr:", "", "```text", process.get("stderr", ""), "```", ""])
    lines.extend(["## Sources and hashes", ""])
    for source in report["sources"]:
        lines.append(f"- `{source['role']}`: {source['path']}; loaded={source['loaded']}; sha256={source.get('sha256')}.")
    lines.extend(["", "## Uncertainty", ""])
    lines.extend(f"- {item}" for item in report["uncertainties"])
    lines.append("")
    return "\n".join(lines)


def persist(output_dir: Path, report: dict[str, Any], plan: dict[str, Any], case: dict[str, Any]) -> None:
    result = build_result(report, plan, case, output_dir)
    write_json(output_dir / "evidence_ledger.json", report)
    (output_dir / "evidence_report.md").write_text(markdown(report), encoding="utf-8", newline="\n")
    write_json(output_dir / "result.json", result)


def execute(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan).resolve()
    plan = load_json(plan_path)
    if not isinstance(plan, dict):
        raise PlanError("plan must be a JSON object")
    validate_plan(plan)
    plan_dir = plan_path.parent
    output_dir = Path(args.output_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    budget = finite_number(args.budget_seconds, "budget_seconds")
    if budget <= 0:
        raise PlanError("budget_seconds must be positive")
    budget = min(budget, 900.0)
    deadline = time.monotonic() + budget
    case_path = Path(args.case).resolve() if args.case else path_from(plan_dir, plan.get("case_file", "case.json"))
    case = load_json(case_path)
    if not isinstance(case, dict):
        raise PlanError("case JSON must be an object")
    sources: list[dict[str, Any]] = [file_record(case_path, "case.json")]
    if plan.get("task_file"):
        sources.append(file_record(path_from(plan_dir, plan["task_file"]), "task.md"))
    for material in plan.get("materials", []):
        if not isinstance(material, dict) or not isinstance(material.get("path"), str):
            raise PlanError("each material requires a path")
        extra = {key: value for key, value in material.items() if key != "path"}
        sources.append(file_record(path_from(plan_dir, material["path"]), str(material.get("role", "declared material")), extra))
    for candidate in plan["candidates"]:
        if candidate.get("source_path"):
            sources.append(file_record(path_from(plan_dir, candidate["source_path"]), "candidate source", {"candidate_id": candidate["id"], "author_code": candidate.get("author_code")}))
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "tool": {"name": "numeric-evidence-audit", "version": VERSION},
        "status": "partial",
        "completion_status": "partial",
        "plan_path": str(plan_path),
        "plan_sha256": digest_bytes(canonical(plan)),
        "started_at": now_utc(),
        "budget_seconds": budget,
        "evaluation_mode": plan.get("evaluation_mode", "formal"),
        "parameter_decisions": plan["parameter_decisions"],
        "paper_targets": plan.get("paper_targets", {}),
        "sources": sources,
        "environment": {
            "python_executable": sys.executable,
            "python_version": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "selected_variables_at_runner_start": {key: os.environ.get(key) for key in plan.get("environment_keys", [])},
            "note": "Only explicitly allowlisted environment variables are recorded; this is not a claim about unrecorded hardware or library state.",
        },
        "candidates": [],
        "uncertainties": [
            "This runner does not infer original authorship, recover absent repositories/data, or provide an independent mathematical oracle.",
            "Metric agreement is limited to declared metrics, sources, conditions, and pre-run tolerances.",
        ],
    }
    if report["evaluation_mode"] == "synthetic":
        report["uncertainties"].append("Synthetic organizer-written fixture: not an original paper, author code, physical experiment, raw-data reproduction, or full benchmark reproduction.")
    persist(output_dir, report, plan, case)
    for candidate in plan["candidates"]:
        candidate_work = work_dir / candidate["id"]
        candidate_work.mkdir(parents=True, exist_ok=True)
        json_out = candidate_work / "candidate_output.json"
        json_out.unlink(missing_ok=True)
        values = {"plan_dir": str(plan_dir), "work_dir": str(candidate_work), "output_dir": str(output_dir), "json_out": str(json_out)}
        argv = [render(argument, values) for argument in candidate["argv"]]
        cwd = Path(render(candidate.get("cwd", "{plan_dir}"), values)).resolve()
        if not cwd.is_dir():
            execution = {"argv": argv, "cwd": str(cwd), "exit_code": None, "stdout": "", "stderr": "", "timed_out": False, "launch_error": "cwd does not exist or is not a directory"}
        else:
            execution = run_process(argv, cwd, float(candidate["timeout_seconds"]), deadline, plan.get("environment_keys", []))
        payload, parse = parse_output(candidate, execution, values, cwd) if execution.get("stdout") is not None else (None, {"status": "failed", "error": execution.get("launch_error")})
        comparisons = compare_targets(payload, plan.get("paper_targets", {})) if parse["status"] == "parsed" else []
        item = {
            "id": candidate["id"],
            "declared_source_path": candidate.get("source_path"),
            "author_code": candidate.get("author_code"),
            "process": execution,
            "parse": parse,
            "parsed_output": payload,
            "paper_comparisons": comparisons,
        }
        report["candidates"].append(item)
        report["uncertainties"] = list(dict.fromkeys(report["uncertainties"] + [f"{candidate['id']}: {parse['error']}" for _ in [0] if parse.get("error")]))
        persist(output_dir, report, plan, case)
    report["completion_status"] = "complete"
    report["finished_at"] = now_utc()
    persist(output_dir, report, plan, case)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="validate a plan and run every candidate")
    run_parser.add_argument("--plan", required=True)
    run_parser.add_argument("--case")
    run_parser.add_argument("--work-dir", required=True)
    run_parser.add_argument("--output-dir", required=True)
    run_parser.add_argument("--budget-seconds", type=float, default=900.0)
    args = parser.parse_args()
    try:
        if args.command == "run":
            return execute(args)
        raise PlanError("unsupported command")
    except PlanError as exc:
        print(f"plan error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"runner error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
