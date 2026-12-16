#!/usr/bin/env python3
"""Run preregistered single-factor interventions for two numerical candidates.

Only Python's standard library is used by the experiment controller. Candidate
outputs are observed data; the controller does not manufacture an independent oracle.
"""
from __future__ import annotations

import argparse
import datetime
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

TOOL_VERSION = "1.0.0"
NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")
TEMPLATE_PATTERN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
VALID_TEMPLATES = {"plan_dir", "run_dir", "output_dir", "json_out", "input_file"}
BASE_RESULT_FIELDS = {"case_id", "status", "sources", "uncertainty", "change_records"}


class ExperimentError(ValueError):
    pass


def timestamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def normalized_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ExperimentError(f"cannot read JSON {path}: {exc}") from exc


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ExperimentError(f"{label} must be a finite JSON number")
    return float(value)


def resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw)
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def substitute(text: str, replacements: dict[str, str]) -> str:
    def replacement(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in replacements:
            raise ExperimentError(f"missing value for placeholder {{{name}}}")
        return replacements[name]
    return TEMPLATE_PATTERN.sub(replacement, text)


def tolerance_object(value: Any, label: str) -> dict[str, float]:
    if not isinstance(value, dict):
        raise ExperimentError(f"{label} must contain abs and rel")
    result = {key: number(value.get(key), f"{label}.{key}") for key in ("abs", "rel")}
    if result["abs"] < 0 or result["rel"] < 0:
        raise ExperimentError(f"{label} cannot be negative")
    return result


def validate(plan: dict[str, Any]) -> None:
    if plan.get("schema_version") != "1.0":
        raise ExperimentError("schema_version must be '1.0'")
    if plan.get("evaluation_mode", "formal") not in {"formal", "synthetic"}:
        raise ExperimentError("evaluation_mode must be formal or synthetic")
    metrics = plan.get("metrics")
    if not isinstance(metrics, list) or not metrics or not all(isinstance(item, str) and item for item in metrics):
        raise ExperimentError("metrics must be a nonempty string array")
    if len(set(metrics)) != len(metrics):
        raise ExperimentError("metrics must be unique")
    effect_tolerances = plan.get("effect_tolerances")
    if not isinstance(effect_tolerances, dict):
        raise ExperimentError("effect_tolerances must be declared for every metric")
    for metric in metrics:
        tolerance_object(effect_tolerances.get(metric), f"effect_tolerances.{metric}")
    targets = plan.get("paper_targets", {})
    if not isinstance(targets, dict):
        raise ExperimentError("paper_targets must be an object")
    for metric, target in targets.items():
        if metric not in metrics:
            raise ExperimentError(f"paper target {metric} is absent from metrics")
        if not isinstance(target, dict):
            raise ExperimentError(f"paper_targets.{metric} must be an object")
        number(target.get("value"), f"paper_targets.{metric}.value")
        tolerance_object(target.get("tolerance"), f"paper_targets.{metric}.tolerance")
        if not isinstance(target.get("source"), str) or not isinstance(target.get("locator"), str):
            raise ExperimentError(f"paper_targets.{metric} requires source and locator")
    candidates = plan.get("candidates")
    if not isinstance(candidates, list) or len(candidates) < 2:
        raise ExperimentError("at least two candidates are required")
    identifiers: set[str] = set()
    for index, candidate in enumerate(candidates):
        label = f"candidates[{index}]"
        if not isinstance(candidate, dict):
            raise ExperimentError(f"{label} must be an object")
        identifier = candidate.get("id")
        if not isinstance(identifier, str) or not NAME_PATTERN.fullmatch(identifier) or identifier in identifiers:
            raise ExperimentError(f"{label}.id is invalid or duplicated")
        identifiers.add(identifier)
        argv = candidate.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(part, str) and part for part in argv):
            raise ExperimentError(f"{label}.argv must be an explicit string array")
        for part in argv:
            if set(TEMPLATE_PATTERN.findall(part)) - VALID_TEMPLATES:
                raise ExperimentError(f"{label}.argv contains an unsupported placeholder")
        number(candidate.get("timeout_seconds"), f"{label}.timeout_seconds")
        if float(candidate["timeout_seconds"]) <= 0:
            raise ExperimentError(f"{label}.timeout_seconds must be positive")
        output = candidate.get("output")
        if not isinstance(output, dict) or output.get("mode") not in {"stdout_json", "file_json"}:
            raise ExperimentError(f"{label}.output.mode must be stdout_json or file_json")
        if output["mode"] == "file_json" and not isinstance(output.get("path"), str):
            raise ExperimentError(f"{label}.output.path is required")
    baseline = plan.get("baseline")
    if not isinstance(baseline, dict):
        raise ExperimentError("baseline must be an object")
    baseline_environment = baseline.get("environment", {})
    if not isinstance(baseline_environment, dict) or not all(isinstance(key, str) and isinstance(value, str) for key, value in baseline_environment.items()):
        raise ExperimentError("baseline.environment must map names to strings")
    interventions = plan.get("interventions")
    if not isinstance(interventions, list) or not interventions:
        raise ExperimentError("at least one preregistered intervention is required")
    intervention_ids: set[str] = set()
    for index, intervention in enumerate(interventions):
        label = f"interventions[{index}]"
        if not isinstance(intervention, dict):
            raise ExperimentError(f"{label} must be an object")
        identifier = intervention.get("id")
        if not isinstance(identifier, str) or not NAME_PATTERN.fullmatch(identifier) or identifier in intervention_ids:
            raise ExperimentError(f"{label}.id is invalid or duplicated")
        intervention_ids.add(identifier)
        if not isinstance(intervention.get("hypothesis"), str) or not intervention["hypothesis"]:
            raise ExperimentError(f"{label}.hypothesis must be preregistered")
        targeted = intervention.get("candidate_ids", list(identifiers))
        if not isinstance(targeted, list) or not targeted or not set(targeted).issubset(identifiers):
            raise ExperimentError(f"{label}.candidate_ids must select declared candidates")
        categories = [key for key in ("argv_overrides", "environment", "input_file") if key in intervention]
        if len(categories) != 1:
            raise ExperimentError(f"{label} must change exactly one factor category")
        category = categories[0]
        if category == "argv_overrides":
            overrides = intervention[category]
            if not isinstance(overrides, dict) or len(overrides) != 1:
                raise ExperimentError(f"{label} must override exactly one CLI flag")
            flag, value = next(iter(overrides.items()))
            if not isinstance(flag, str) or not flag.startswith("--") or not isinstance(value, str):
                raise ExperimentError(f"{label} CLI override requires a --flag and string value")
            for candidate in candidates:
                if candidate["id"] in targeted and not argument_positions(candidate["argv"], flag):
                    raise ExperimentError(f"{flag} is absent from baseline argv for {candidate['id']}")
        elif category == "environment":
            environment = intervention[category]
            if not isinstance(environment, dict) or len(environment) != 1:
                raise ExperimentError(f"{label} must change exactly one environment variable")
            key, value = next(iter(environment.items()))
            if not isinstance(key, str) or not isinstance(value, str):
                raise ExperimentError(f"{label} environment names and values must be strings")
        elif not isinstance(intervention[category], str) or not intervention[category]:
            raise ExperimentError(f"{label}.input_file must be a path string")
    environment_names = set(baseline_environment)
    for intervention in interventions:
        environment_names.update(intervention.get("environment", {}))
    for name in environment_names:
        if any(token in name.upper() for token in ("TOKEN", "PASSWORD", "SECRET", "CREDENTIAL", "API_KEY")):
            raise ExperimentError(f"refusing to record potentially sensitive environment variable {name}")
    if not isinstance(plan.get("materials", []), list) or not isinstance(plan.get("contract_values", {}), dict):
        raise ExperimentError("materials must be an array and contract_values an object")


def argument_positions(argv: list[str], flag: str) -> list[int]:
    return [index for index, part in enumerate(argv) if part == flag or part.startswith(flag + "=")]


def apply_argument_override(argv: list[str], overrides: dict[str, str]) -> list[str]:
    rendered = list(argv)
    for flag, value in overrides.items():
        positions = argument_positions(rendered, flag)
        if len(positions) != 1:
            raise ExperimentError(f"expected exactly one occurrence of {flag}")
        index = positions[0]
        if rendered[index] == flag:
            if index + 1 >= len(rendered):
                raise ExperimentError(f"{flag} lacks a baseline value")
            rendered[index + 1] = value
        else:
            rendered[index] = flag + "=" + value
    return rendered


def source_record(path: Path, role: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"path": str(path), "role": role, "loaded": False}
    if metadata:
        result.update(metadata)
    try:
        content = path.read_bytes()
        result.update({"loaded": True, "sha256": sha256(content), "bytes": len(content)})
    except OSError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def launch(argv: list[str], cwd: Path, timeout: float, deadline: float, environment: dict[str, str], observed_names: set[str]) -> dict[str, Any]:
    start = time.monotonic()
    record: dict[str, Any] = {
        "argv": argv,
        "cwd": str(cwd),
        "started_at": timestamp(),
        "timeout_seconds": timeout,
        "timed_out": False,
        "observed_environment": {name: environment.get(name) for name in sorted(observed_names)},
    }
    remaining = deadline - start
    if remaining <= 0:
        record.update({"exit_code": None, "stdout": "", "stderr": "", "error": "experiment budget exhausted"})
        return record
    child: subprocess.Popen[bytes] | None = None
    try:
        child = subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=(os.name == "posix"),
        )
        stdout, stderr = child.communicate(timeout=min(timeout, max(0.001, remaining - 0.02)))
        record.update({"exit_code": child.returncode, "stdout": stdout.decode("utf-8", errors="replace"), "stderr": stderr.decode("utf-8", errors="replace")})
    except subprocess.TimeoutExpired:
        record["timed_out"] = True
        record["error"] = "timeout; process group terminated"
        if child is not None:
            try:
                if os.name == "posix":
                    os.killpg(child.pid, signal.SIGKILL)
                else:
                    child.kill()
            except ProcessLookupError:
                pass
            stdout, stderr = child.communicate()
            record.update({"exit_code": child.returncode, "stdout": stdout.decode("utf-8", errors="replace"), "stderr": stderr.decode("utf-8", errors="replace")})
    except (OSError, ValueError) as exc:
        record.update({"exit_code": None, "stdout": "", "stderr": "", "error": f"{type(exc).__name__}: {exc}"})
    record["duration_seconds"] = time.monotonic() - start
    record["finished_at"] = timestamp()
    return record


def decode_output(candidate: dict[str, Any], process: dict[str, Any], replacements: dict[str, str], cwd: Path) -> tuple[Any, dict[str, Any]]:
    output = candidate["output"]
    if output["mode"] == "stdout_json":
        nonempty = [line for line in process["stdout"].splitlines() if line.strip()]
        location = "last nonempty stdout line"
        if not nonempty:
            return None, {"status": "failed", "location": location, "error": "no JSON output line"}
        text = nonempty[-1]
    else:
        path = Path(substitute(output["path"], replacements))
        if not path.is_absolute():
            path = cwd / path
        path = path.resolve()
        location = str(path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return None, {"status": "failed", "location": location, "error": str(exc)}
    try:
        value = json.loads(text)
        if not isinstance(value, dict):
            raise ValueError("candidate JSON output must be an object")
        return value, {"status": "parsed", "location": location, "error": None}
    except (json.JSONDecodeError, ValueError) as exc:
        return None, {"status": "failed", "location": location, "error": str(exc)}


def metric_values(payload: Any, metrics: list[str]) -> tuple[dict[str, float], list[str]]:
    values: dict[str, float] = {}
    errors: list[str] = []
    for metric in metrics:
        try:
            values[metric] = number(payload.get(metric) if isinstance(payload, dict) else None, f"output.{metric}")
        except ExperimentError as exc:
            errors.append(str(exc))
    return values, errors


def target_comparisons(values: dict[str, float], targets: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for metric, target in targets.items():
        row: dict[str, Any] = {"metric": metric, "paper_value": target["value"], "source": target["source"], "locator": target["locator"], "tolerance": target["tolerance"]}
        if metric not in values:
            row.update({"status": "not_available", "reason": "metric absent or nonfinite"})
        else:
            actual = values[metric]
            expected = float(target["value"])
            error = abs(actual - expected)
            bound = float(target["tolerance"]["abs"]) + float(target["tolerance"]["rel"]) * max(abs(actual), abs(expected))
            row.update({"status": "matched" if error <= bound else "mismatched", "actual_value": actual, "absolute_error": error, "bound": bound})
        rows.append(row)
    return rows


def intervention_effects(baseline_values: dict[str, float], run_values: dict[str, float], metrics: list[str], tolerances: dict[str, Any], factor_type: str) -> list[dict[str, Any]]:
    effects: list[dict[str, Any]] = []
    for metric in metrics:
        effect: dict[str, Any] = {"metric": metric, "factor_type": factor_type}
        if metric not in baseline_values or metric not in run_values:
            effect.update({"status": "not_available", "reason": "baseline or intervention metric unavailable"})
        else:
            before = baseline_values[metric]
            after = run_values[metric]
            delta = after - before
            tolerance = tolerances[metric]
            bound = float(tolerance["abs"]) + float(tolerance["rel"]) * max(abs(before), abs(after))
            detected = abs(delta) > bound
            effect.update({
                "status": "effect_detected" if detected else "no_effect_detected",
                "baseline_value": before,
                "intervention_value": after,
                "delta": delta,
                "absolute_delta": abs(delta),
                "effect_bound": bound,
                "interpretation": f"Observed contrast under one {factor_type} change in this run; neither detection nor nondetection is a general causal identification.",
            })
        effects.append(effect)
    return effects


def fields_from_contract(case: dict[str, Any]) -> list[str]:
    contract = case.get("output_contract", {})
    found: list[str] = []

    def collect(item: Any) -> None:
        if isinstance(item, str):
            if item:
                found.append(item)
        elif isinstance(item, list):
            for entry in item:
                if isinstance(entry, str):
                    if entry:
                        found.append(entry)
                elif isinstance(entry, dict):
                    field = entry.get("name", entry.get("key"))
                    if isinstance(field, str) and field:
                        found.append(field)
        elif isinstance(item, dict):
            found.extend(key for key in item if isinstance(key, str) and key)

    if isinstance(contract, dict) and any(key in contract for key in ("fields", "required_fields", "properties", "required")):
        for key in ("fields", "required_fields", "properties", "required"):
            if key in contract:
                collect(contract[key])
    else:
        collect(contract)
    return list(dict.fromkeys(found))


def get_case_id(case: dict[str, Any], plan: dict[str, Any]) -> str | int | None:
    value = case.get("case_id", plan.get("case_id"))
    return value if (isinstance(value, int) and not isinstance(value, bool)) or (isinstance(value, str) and value.strip()) else None


def has_completion_witness(plan: dict[str, Any]) -> bool:
    required = ("baseline_and_interventions_reviewed", "single_factor_design_reviewed", "paper_comparisons_reviewed", "difference_attribution", "raw_data_repository_status")
    witness = plan.get("completion_witness")
    return isinstance(witness, dict) and all(isinstance(witness.get(key), (list, dict)) and bool(witness[key]) for key in required)


def result_document(report: dict[str, Any], plan: dict[str, Any], case: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    effects = [
        {"candidate_id": candidate["id"], "intervention_id": run["intervention_id"], "effects": run.get("effects", [])}
        for candidate in report["candidates"] for run in candidate.get("interventions", [])
    ]
    defaults: dict[str, Any] = {
        "reproduction_summary": {"statement": "Controlled-intervention experiment finished to the extent recorded; no independent oracle is implied.", "completion_status": report["completion_status"]},
        "baseline_comparison": report.get("baseline_cross_candidate", []),
        "intervention_effects": effects,
        "execution_evidence": [
            {"candidate_id": candidate["id"], "baseline": candidate.get("baseline", {}).get("process", {}), "interventions": [run.get("process", {}) for run in candidate.get("interventions", [])]}
            for candidate in report["candidates"]
        ],
        "metric_comparison": [
            {"candidate_id": candidate["id"], "baseline": candidate.get("baseline", {}).get("paper_comparisons", []), "interventions": [{"id": run["intervention_id"], "comparisons": run.get("paper_comparisons", [])} for run in candidate.get("interventions", [])]}
            for candidate in report["candidates"]
        ],
        "difference_attribution": {"status": "case_review_required", "note": "Single-factor associations are reported per run; uncontrolled implementation differences and stochastic uncertainty may remain."},
    }
    for field, value in plan.get("contract_values", {}).items():
        if isinstance(defaults.get(field), dict) and isinstance(value, dict):
            defaults[field] = {**defaults[field], **value}
        else:
            defaults[field] = value
    fields = fields_from_contract(case)
    runtime_fields = {"intervention_report_path", "experiment_plan_sha256", "experiment_scope"}
    missing = [field for field in fields if field not in set(defaults) | BASE_RESULT_FIELDS | runtime_fields]
    all_runs = []
    for candidate in report["candidates"]:
        if candidate.get("baseline"):
            all_runs.append(candidate["baseline"])
        all_runs.extend(candidate.get("interventions", []))
    expected_run_count = sum(1 + sum(1 for intervention in plan["interventions"] if candidate["id"] in intervention.get("candidate_ids", [item["id"] for item in plan["candidates"]])) for candidate in plan["candidates"])
    runs_ok = len(all_runs) == expected_run_count and all(run.get("process", {}).get("exit_code") == 0 and run.get("parse", {}).get("status") == "parsed" and not run.get("metric_errors") for run in all_runs)
    identifier = get_case_id(case, plan)
    if identifier is None or report.get("fatal_error"):
        status = "unable"
    elif (
        report["completion_status"] != "complete"
        or plan.get("evaluation_mode", "formal") == "synthetic"
        or not runs_ok
        or not all(source.get("loaded") for source in report["sources"])
        or missing
        or not has_completion_witness(plan)
    ):
        status = "partial"
    else:
        status = "success"
    report["status"] = status
    result = {field: defaults.get(field, {"status": "not_populated_by_intervention_runner", "reason": "Case-specific evidence is required; no placeholder was converted into a scientific claim."}) for field in fields}
    uncertainties = list(report["uncertainties"])
    if missing:
        uncertainties.append("Declared contract fields await case-specific evidence: " + ", ".join(missing))
    result.update({
        "case_id": identifier,
        "status": status,
        "sources": report["sources"],
        "uncertainty": list(dict.fromkeys(uncertainties)),
        "change_records": [
            {"action": "baseline_and_preregistered_intervention_attempts_completed", "value": report["completion_status"] == "complete"},
            {"action": "controller_modified_candidate_or_input_sources", "value": False},
            {"action": "generated", "paths": [str(output_dir / "intervention_report.json"), str(output_dir / "intervention_report.md"), str(output_dir / "result.json")]},
        ],
        "intervention_report_path": str(output_dir / "intervention_report.json"),
        "experiment_plan_sha256": report["plan_sha256"],
        "experiment_scope": "candidate-specific baseline contrasts under explicit one-factor argv/environment/input interventions; no universal causal or mathematical correctness claim",
    })
    if missing:
        result["missing_required_evidence"] = missing
    return result


def render_report(report: dict[str, Any]) -> str:
    lines = ["# Controlled intervention report", "", f"- Result status: **{report['status']}**", f"- Completion: **{report['completion_status']}**", f"- Plan SHA-256: `{report['plan_sha256']}`", "", "> Effects are contrasts against each candidate's own baseline. They are not independent mathematical truth or unrestricted causal proof.", ""]
    for candidate in report["candidates"]:
        lines.extend([f"## {candidate['id']}", ""])
        runs = ([candidate["baseline"]] if candidate.get("baseline") else []) + candidate.get("interventions", [])
        for run in runs:
            process = run.get("process", {})
            lines.extend([f"### {run['run_id']}", "", f"- argv: `{json.dumps(process.get('argv', []), ensure_ascii=False)}`", f"- observed environment: `{json.dumps(process.get('observed_environment', {}), ensure_ascii=False)}`", f"- exit code: `{process.get('exit_code')}`; parse: **{run.get('parse', {}).get('status', 'not_run')}**", ""])
            for comparison in run.get("paper_comparisons", []):
                lines.append(f"- Paper metric {comparison['metric']}: **{comparison['status']}**; actual={comparison.get('actual_value')}; target={comparison['paper_value']}; error={comparison.get('absolute_error')}; bound={comparison.get('bound')}.")
            for effect in run.get("effects", []):
                lines.append(f"- Effect on {effect['metric']}: **{effect['status']}**; delta={effect.get('delta')}; bound={effect.get('effect_bound')}.")
            lines.extend(["", "stdout:", "", "```text", process.get("stdout", ""), "```", "", "stderr:", "", "```text", process.get("stderr", ""), "```", ""])
    lines.extend(["## Uncertainty", ""])
    lines.extend(f"- {item}" for item in report["uncertainties"])
    lines.append("")
    return "\n".join(lines)


def persist(output_dir: Path, report: dict[str, Any], plan: dict[str, Any], case: dict[str, Any]) -> None:
    result = result_document(report, plan, case, output_dir)
    save_json(output_dir / "intervention_report.json", report)
    (output_dir / "intervention_report.md").write_text(render_report(report), encoding="utf-8", newline="\n")
    save_json(output_dir / "result.json", result)


def run_experiment(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan).resolve()
    plan = read_json(plan_path)
    if not isinstance(plan, dict):
        raise ExperimentError("plan must be an object")
    validate(plan)
    plan_dir = plan_path.parent
    work_dir = Path(args.work_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    budget = number(args.budget_seconds, "budget_seconds")
    if budget <= 0:
        raise ExperimentError("budget_seconds must be positive")
    budget = min(900.0, budget)
    deadline = time.monotonic() + budget
    case_path = Path(args.case).resolve() if args.case else resolve_path(plan_dir, plan.get("case_file", "case.json"))
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise ExperimentError("case must be an object")
    sources = [source_record(case_path, "case.json")]
    if plan.get("task_file"):
        sources.append(source_record(resolve_path(plan_dir, plan["task_file"]), "task.md"))
    for material in plan.get("materials", []):
        if not isinstance(material, dict) or not isinstance(material.get("path"), str):
            raise ExperimentError("each material requires a path")
        sources.append(source_record(resolve_path(plan_dir, material["path"]), str(material.get("role", "experiment material")), {key: value for key, value in material.items() if key != "path"}))
    for candidate in plan["candidates"]:
        if candidate.get("source_path"):
            sources.append(source_record(resolve_path(plan_dir, candidate["source_path"]), "candidate source", {"candidate_id": candidate["id"], "author_code": candidate.get("author_code")}))
    baseline_environment = plan["baseline"].get("environment", {})
    observed_environment_names = set(baseline_environment)
    for intervention in plan["interventions"]:
        observed_environment_names.update(intervention.get("environment", {}))
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "tool": {"name": "controlled-intervention-lab", "version": TOOL_VERSION},
        "status": "partial",
        "completion_status": "partial",
        "plan_sha256": sha256(normalized_json(plan)),
        "plan_path": str(plan_path),
        "started_at": timestamp(),
        "budget_seconds": budget,
        "evaluation_mode": plan.get("evaluation_mode", "formal"),
        "metrics": plan["metrics"],
        "effect_tolerances": plan["effect_tolerances"],
        "paper_targets": plan.get("paper_targets", {}),
        "intervention_design": plan["interventions"],
        "sources": sources,
        "environment": {"python_version": sys.version, "python_executable": sys.executable, "platform": platform.platform(), "machine": platform.machine(), "note": "Only explicitly manipulated/observed variables are recorded per child process."},
        "candidates": [],
        "uncertainties": ["Controlled associations are limited to the executed candidates, inputs and interventions; implementation and stochastic alternatives may remain.", "The controller compares candidate outputs and declared paper targets but supplies no independent mathematical oracle."],
    }
    if report["evaluation_mode"] == "synthetic":
        report["uncertainties"].append("Synthetic organizer-written candidates and target only; no original author code, raw dataset, physical experiment, or full benchmark reproduction is claimed.")
    persist(output_dir, report, plan, case)
    for candidate in plan["candidates"]:
        candidate_record: dict[str, Any] = {"id": candidate["id"], "author_code": candidate.get("author_code"), "interventions": []}
        report["candidates"].append(candidate_record)
        selected_interventions = [item for item in plan["interventions"] if candidate["id"] in item.get("candidate_ids", [entry["id"] for entry in plan["candidates"]])]
        run_specs: list[tuple[str, str, dict[str, Any] | None]] = [("baseline", "baseline", None)] + [(f"intervention:{item['id']}", item["id"], item) for item in selected_interventions]
        for run_id, intervention_id, intervention in run_specs:
            safe_run_id = run_id.replace(":", "_")
            run_dir = work_dir / candidate["id"] / safe_run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            json_out = run_dir / "output.json"
            json_out.unlink(missing_ok=True)
            raw_input = plan["baseline"].get("input_file", "")
            if intervention and "input_file" in intervention:
                raw_input = intervention["input_file"]
            input_path = str(resolve_path(plan_dir, raw_input)) if raw_input else ""
            replacements = {"plan_dir": str(plan_dir), "run_dir": str(run_dir), "output_dir": str(output_dir), "json_out": str(json_out), "input_file": input_path}
            base_argv = [substitute(part, replacements) for part in candidate["argv"]]
            argv = apply_argument_override(base_argv, intervention["argv_overrides"]) if intervention and "argv_overrides" in intervention else base_argv
            cwd = Path(substitute(candidate.get("cwd", "{plan_dir}"), replacements)).resolve()
            child_environment = {**os.environ, **baseline_environment, "PYTHONHASHSEED": "0"}
            if intervention:
                child_environment.update(intervention.get("environment", {}))
            if cwd.is_dir():
                process = launch(argv, cwd, float(candidate["timeout_seconds"]), deadline, child_environment, observed_environment_names)
            else:
                process = {"argv": argv, "cwd": str(cwd), "exit_code": None, "stdout": "", "stderr": "", "timed_out": False, "error": "cwd is not a directory", "observed_environment": {name: child_environment.get(name) for name in sorted(observed_environment_names)}}
            payload, parse = decode_output(candidate, process, replacements, cwd)
            values, metric_errors = metric_values(payload, plan["metrics"])
            run_record: dict[str, Any] = {
                "run_id": run_id,
                "intervention_id": intervention_id,
                "factor_type": next((key for key in ("argv_overrides", "environment", "input_file") if intervention and key in intervention), "baseline"),
                "hypothesis": intervention.get("hypothesis") if intervention else "Baseline before any intervention.",
                "process": process,
                "parse": parse,
                "parsed_output": payload,
                "metric_values": values,
                "metric_errors": metric_errors,
                "paper_comparisons": target_comparisons(values, plan.get("paper_targets", {})),
            }
            if intervention_id == "baseline":
                candidate_record["baseline"] = run_record
            else:
                baseline_values = candidate_record.get("baseline", {}).get("metric_values", {})
                run_record["effects"] = intervention_effects(baseline_values, values, plan["metrics"], plan["effect_tolerances"], run_record["factor_type"])
                candidate_record["interventions"].append(run_record)
            for error in [parse.get("error"), process.get("error"), *metric_errors]:
                if error:
                    report["uncertainties"].append(f"{candidate['id']} {run_id}: {error}")
            report["uncertainties"] = list(dict.fromkeys(report["uncertainties"]))
            persist(output_dir, report, plan, case)
    cross: list[dict[str, Any]] = []
    for metric in plan["metrics"]:
        row: dict[str, Any] = {"metric": metric, "candidates": {}}
        for candidate in report["candidates"]:
            values = candidate.get("baseline", {}).get("metric_values", {})
            if metric in values:
                row["candidates"][candidate["id"]] = values[metric]
        if len(row["candidates"]) >= 2:
            values = list(row["candidates"].values())
            row["range"] = max(values) - min(values)
            tolerance = plan["effect_tolerances"][metric]
            row["range_bound_using_extreme_pair"] = float(tolerance["abs"]) + float(tolerance["rel"]) * max(abs(max(values)), abs(min(values)))
            row["all_within_pairwise_tolerance"] = all(abs(a - b) <= float(tolerance["abs"]) + float(tolerance["rel"]) * max(abs(a), abs(b)) for a in values for b in values)
        else:
            row["status"] = "not_available"
        cross.append(row)
    report["baseline_cross_candidate"] = cross
    report["completion_status"] = "complete"
    report["finished_at"] = timestamp()
    persist(output_dir, report, plan, case)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run")
    run_parser.add_argument("--plan", required=True)
    run_parser.add_argument("--case")
    run_parser.add_argument("--work-dir", required=True)
    run_parser.add_argument("--output-dir", required=True)
    run_parser.add_argument("--budget-seconds", type=float, default=900.0)
    args = parser.parse_args()
    try:
        if args.command == "run":
            return run_experiment(args)
        raise ExperimentError("unknown command")
    except ExperimentError as exc:
        print(f"experiment error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"controller error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
