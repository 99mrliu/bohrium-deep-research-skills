#!/usr/bin/env python3
"""Validate and compile an agent-authored scientific DAG runbook into schedules and previews."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import decimal
import hashlib
import json
from pathlib import Path
from typing import Any

from common import (audit_candidates, build_result, case_identifier, dec, dstr, exact_ratio, extract_resource_contract,
                    parameter_domains, read_json, rel_artifact, required_fields, resource_limits, write_blocked_result, write_json)
from optimize import analyze_optimizations
from quality import validate_quality
from render import render_comparison
from scheduler import compare_schedules, run_schedule


def error(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"code": code, "message": message, **extra}


def require_keys(items: Any, section: str, keys: list[str], errors: list[dict[str, Any]]) -> None:
    if not isinstance(items, list) or not items:
        errors.append(error("INCOMPLETE_SCIENTIFIC_SECTION", f"{section} must be a nonempty array.", section=section))
        return
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(error("INVALID_SCIENTIFIC_ITEM", f"{section}[{index}] must be an object.", section=section))
            continue
        for key in keys:
            if key not in item or item[key] is None or item[key] == "" or item[key] == []:
                errors.append(error("INCOMPLETE_SCIENTIFIC_ITEM", f"{section}[{index}] lacks required {key}.",
                                    section=section, index=index, field=key))


def validate_parameter_value(raw: Any, name: str, domain: dict[str, Any], location: str) -> list[dict[str, Any]]:
    """Validate one authored value against canonical enum/range/step semantics."""
    allowed = domain.get("values") if domain.get("type") == "enum" else domain.get("allowed_values", domain.get("enum"))
    if isinstance(allowed, list):
        return [] if raw in allowed else [error("PARAMETER_ENUM_INVALID", f"{location} is not in the declared enum.",
                                                parameter=name, value=raw, allowed_values=allowed)]
    try:
        value = dec(raw, f"{location}.{name}")
        lower_raw = domain.get("min", domain.get("minimum"))
        upper_raw = domain.get("max", domain.get("maximum"))
        lower = dec(lower_raw, f"domain.{name}.min") if lower_raw is not None else None
        upper = dec(upper_raw, f"domain.{name}.max") if upper_raw is not None else None
        problems: list[dict[str, Any]] = []
        if lower is not None and value < lower or upper is not None and value > upper:
            problems.append(error("PARAMETER_OUT_OF_RANGE", f"{location} is outside the closed canonical range.",
                                  parameter=name, value=raw, min=lower_raw, max=upper_raw, unit=domain.get("unit")))
        if domain.get("step") is not None:
            step = dec(domain["step"], f"domain.{name}.step")
            if step <= 0:
                raise ValueError(f"domain.{name}.step must be > 0")
            origin = lower if lower is not None else dec(0)
            if exact_ratio(value, origin, step).denominator != 1:
                problems.append(error("PARAMETER_OFF_GRID", f"{location} is not exactly min + n*step.",
                                      parameter=name, value=raw, min=dstr(origin), step=dstr(step), unit=domain.get("unit")))
        return problems
    except ValueError as exc:
        return [error("PARAMETER_NOT_DECIMAL", str(exc), parameter=name, value=raw)]


def validate_authored_parameters(spec: dict[str, Any], case: dict[str, Any]) -> list[dict[str, Any]]:
    domains = parameter_domains(case)
    selected = spec.get("selected_parameters")
    errors: list[dict[str, Any]] = []
    if domains and not isinstance(selected, dict):
        return [error("SELECTED_PARAMETERS_REQUIRED", "selected_parameters must explicitly cover every canonical parameter domain.")]
    selected = selected if isinstance(selected, dict) else {}
    for name, domain in sorted(domains.items()):
        if name not in selected:
            errors.append(error("SELECTED_PARAMETER_MISSING", f"selected_parameters lacks canonical parameter {name}.", parameter=name))
        else:
            errors.extend(validate_parameter_value(selected[name], name, domain, "selected_parameters"))
    for name in selected:
        if name not in domains:
            errors.append(error("UNKNOWN_SELECTED_PARAMETER", f"selected_parameters contains {name}, which has no canonical domain.", parameter=name))
    for index, task in enumerate(spec.get("tasks", []) if isinstance(spec.get("tasks"), list) else []):
        if not isinstance(task, dict) or not isinstance(task.get("parameters"), dict):
            continue
        for name, raw in task["parameters"].items():
            if name in domains:
                errors.extend(validate_parameter_value(raw, name, domains[name], f"tasks[{index}].parameters"))
    return errors


def validate_scientific(spec: dict[str, Any], case: dict[str, Any]) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    if str(spec.get("case_id")) != case_identifier(case):
        errors.append(error("CASE_ID_MISMATCH", f"Spec case_id {spec.get('case_id')!r} does not match {case_identifier(case)!r}."))
    require_keys(spec.get("hypotheses"), "hypotheses", ["id", "statement", "falsification_criterion"], errors)
    require_keys(spec.get("variables"), "variables", ["id", "name", "role", "operational_definition", "measurement", "unit", "range_or_enum"], errors)
    require_keys(spec.get("controls"), "controls", ["id", "type", "purpose", "confounders"], errors)
    require_keys(spec.get("acceptance_criteria"), "acceptance_criteria", ["id", "observable", "comparator", "threshold", "unit"], errors)
    require_keys(spec.get("risks"), "risks", ["id", "observable_trigger", "stop_rule", "contingency"], errors)
    for section in ("uncertainty", "change_log", "confirmation_items"):
        if not isinstance(spec.get(section), list) or not spec[section]:
            errors.append(error("INCOMPLETE_SCIENTIFIC_SECTION", f"{section} must be a nonempty array; use an explicit open item rather than inventing certainty.", section=section))
    variables = spec.get("variables") if isinstance(spec.get("variables"), list) else []
    variable_ids = {str(v.get("id")) for v in variables if isinstance(v, dict)}
    variable_names = {str(v.get("name")) for v in variables if isinstance(v, dict)}
    for index, control in enumerate(spec.get("controls", []) if isinstance(spec.get("controls"), list) else []):
        if not isinstance(control, dict) or not isinstance(control.get("confounders"), list):
            continue
        for confounder in control["confounders"]:
            if str(confounder) not in variable_ids | variable_names:
                errors.append(error("CONTROL_CONFOUNDER_MISMATCH",
                                    f"Control {control.get('id', index)} cites {confounder!r}, which is not a declared variable id/name.",
                                    control_index=index))
    tasks = spec.get("tasks")
    if not isinstance(tasks, list) or len(tasks) < 1:
        errors.append(error("INCOMPLETE_SCIENTIFIC_SECTION", "tasks must contain the executable DAG.", section="tasks"))
        tasks = []
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            continue
        for key in ("id", "dependencies", "duration_minutes", "incremental_cost", "parameters", "records", "handoff_minutes", "handoff"):
            if key not in task:
                errors.append(error("INCOMPLETE_TASK", f"tasks[{index}] lacks {key}.", task_index=index, field=key))
        if not isinstance(task.get("parameters"), dict):
            errors.append(error("INCOMPLETE_TASK", f"Task {task.get('id', index)} parameters must be an object with units/source notes.", task_index=index))
        if not isinstance(task.get("records"), list) or not task.get("records"):
            errors.append(error("INCOMPLETE_TASK", f"Task {task.get('id', index)} must declare at least one observable output record.", task_index=index))
    actual_resources = {r["id"]: r for r in extract_resource_contract(case)}
    for index, resource in enumerate(spec.get("resources", []) if isinstance(spec.get("resources"), list) else []):
        if not isinstance(resource, dict):
            continue
        provenance = resource.get("provenance")
        origin = provenance.get("origin") if isinstance(provenance, dict) else None
        if origin not in ("resource_contract", "proposed", "unknown"):
            errors.append(error("RESOURCE_PROVENANCE_REQUIRED",
                                f"Resource {resource.get('id', index)} must have provenance.origin=resource_contract, proposed, or unknown."))
        elif origin == "resource_contract":
            rid = str(resource.get("id"))
            if rid not in actual_resources:
                errors.append(error("RESOURCE_NOT_IN_CONTRACT", f"Resource {rid} claims resource_contract provenance but is absent from the actual case resource_contract."))
            else:
                if not isinstance(provenance, dict) or not provenance.get("source_ref"):
                    errors.append(error("RESOURCE_SOURCE_REF_REQUIRED", f"Resource {rid} needs its resource_contract source_ref."))
                elif provenance.get("source_ref") != actual_resources[rid]["provenance"]["source_ref"]:
                    errors.append(error("RESOURCE_SOURCE_REF_MISMATCH", f"Resource {rid} source_ref does not match the canonical contract entry.",
                                        expected=actual_resources[rid]["provenance"]["source_ref"], observed=provenance.get("source_ref")))
                for field in ("kind", "name", "model", "availability_windows", "booking_slots"): 
                    if resource.get(field) != actual_resources[rid].get(field):
                        errors.append(error("RESOURCE_CONTRACT_VALUE_MISMATCH",
                                            f"Resource {rid} field {field} differs from the actual resource_contract; preserve it or label the resource proposed/unknown with an open confirmation.",
                                            resource_id=rid, field=field,
                                            contract_value=actual_resources[rid].get(field), authored_value=resource.get(field)))
    errors.extend(validate_authored_parameters(spec, case))
    if not isinstance(spec.get("sources"), list) or not spec.get("sources"):
        errors.append(error("SOURCES_REQUIRED", "Spec sources must identify actual case/task/material inputs."))
    return errors


def md(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(headers: list[str], rows: list[list[Any]]) -> str:
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|",
                      *["| " + " | ".join(md(v) for v in row) + " |" for row in rows]])


def runbook_markdown(spec: dict[str, Any], baseline: dict[str, Any], scenarios: list[dict[str, Any]]) -> str:
    out = ["# Executable relative-time runbook", "", f"- Case: `{spec.get('case_id')}`",
           "- **Planning artifact only:** no real reservation, safety/ethics approval, scientific validation, or measured performance.",
           "- Time origin: relative minute 0. `est_days` is never substituted for task durations.", ""]
    out += ["## Falsifiable hypotheses", ""]
    for item in spec.get("hypotheses", []):
        out += [f"- **{md(item.get('id'))}** — {md(item.get('statement'))}", f"  - Falsification: {md(item.get('falsification_criterion'))}"]
    out += ["", "## Operational variables", "", table(["ID", "Role", "Operational definition", "Measurement", "Unit", "Range/enum"],
            [[v.get("id"), v.get("role"), v.get("operational_definition"), v.get("measurement"), v.get("unit"), v.get("range_or_enum")] for v in spec.get("variables", [])])]
    out += ["", "## Controls tied to confounders", "", table(["ID", "Type", "Purpose", "Confounders"],
            [[c.get("id"), c.get("type"), c.get("purpose"), c.get("confounders")] for c in spec.get("controls", [])])]
    out += ["", "## Parameter decisions and rationale", "", table(["Parameter", "Selected", "Unit", "Basis", "Rationale", "Alternatives", "Tradeoff", "Failure mode", "Evidence"], [
            [row.get("parameter"), row.get("selected_value"), row.get("unit"), row.get("basis_type"), row.get("rationale"),
             row.get("alternatives_considered"), row.get("tradeoff"), row.get("failure_mode"), row.get("evidence_refs")]
            for row in spec.get("parameter_decisions", []) if isinstance(row, dict)])]
    out += ["", "## Evidence ledger", "", table(["Evidence", "Source", "Locator", "Exact quote", "Claims", "Limitations"], [
            [row.get("id"), row.get("source_path"), row.get("locator"), row.get("quote"), row.get("claim_refs"), row.get("limitations")]
            for row in spec.get("evidence", []) if isinstance(row, dict)])]
    out += ["", "## Consumable inventory", "", table(["Resource", "Available", "Unit", "Reorder point", "Lead time", "Confirmation", "Evidence"], [
            [row.get("resource_id"), row.get("available_quantity"), row.get("unit"), row.get("reorder_point"),
             row.get("lead_time_minutes"), row.get("confirmation_status"), row.get("evidence_refs")]
            for row in spec.get("inventory", []) if isinstance(row, dict)])]
    out += ["", "## Resources and provenance", "", table(["ID", "Kind", "Name/model", "Origin", "Availability (relative min)", "Booking slots"],
            [[r.get("id"), r.get("kind"), {"name": r.get("name"), "model": r.get("model")}, r.get("provenance"), r.get("availability_windows"), r.get("booking_slots")] for r in spec.get("resources", [])])]
    out += ["", "## DAG tasks: parameters, records, cost and handoffs", ""]
    for task in spec.get("tasks", []):
        out += [f"### {md(task.get('id'))}: {md(task.get('name', task.get('id')))}",
                 f"- Dependencies: {md(task.get('dependencies'))}; duration: **{md(task.get('duration_minutes'))} min**; mode: {md(task.get('time_mode', 'working'))}",
                 f"- Equipment/operator: {md(task.get('equipment_id'))} / {md(task.get('operator_id'))}",
                 f"- Incremental cost: **{md(task.get('incremental_cost'))}**; parameters: {md(task.get('parameters'))}",
                 f"- Owner role: {md(task.get('owner_role'))}; duration basis: {md(task.get('duration_basis'))}; evidence: {md(task.get('evidence_refs', []))}",
                 f"- Preconditions: {md(task.get('preconditions', []))}",
                 f"- Ordered procedure: {md(task.get('procedure', []))}",
                 f"- Safety controls: {md(task.get('safety_controls', []))}; postconditions: {md(task.get('postconditions', []))}",
                 f"- Consumables: {md(task.get('consumptions', []))}",
                 f"- Records: {md(task.get('records'))}",
                f"- Handoff after task: {md(task.get('handoff_minutes'))} min; metadata: {md(task.get('handoff'))}", ""]
    out += ["## Acceptance criteria", "", table(["ID", "Observable", "Comparator", "Threshold", "Unit"],
            [[a.get("id"), a.get("observable"), a.get("comparator"), a.get("threshold"), a.get("unit")] for a in spec.get("acceptance_criteria", [])])]
    out += ["", "## Observable risks, stops and contingencies", ""]
    for risk in spec.get("risks", []):
        out += [f"- **{md(risk.get('id'))}** — trigger: {md(risk.get('observable_trigger'))}; **stop:** {md(risk.get('stop_rule'))}; contingency: {md(risk.get('contingency'))}"]
    out += ["", "## Baseline schedule", "",
            f"Makespan **{baseline.get('makespan_minutes')} min**; deadline **{baseline.get('deadline_minutes')} min**; exact incremental cost **{baseline.get('total_incremental_cost')}**; budget **{baseline.get('budget_cap')}**.", "",
            table(["Task", "Start", "End", "Equipment", "Operator", "Dependencies", "Handoff after", "Exact cost"],
                  [[r.get("task_id"), r.get("start_minute"), r.get("end_minute"), r.get("equipment_id"), r.get("operator_id"), r.get("dependencies"), r.get("handoff_minutes"), r.get("incremental_cost_exact", r.get("incremental_cost"))] for r in baseline.get("tasks", [])])]
    out += ["", f"Dependency-only critical path: `{md(baseline.get('dependency_critical_path'))}`",
            f"Resource-aware chain approximation: `{md(baseline.get('schedule_chain'))}`", "", "## What-if scenarios", ""]
    for scenario in scenarios:
        out += [f"### {md(scenario.get('scenario_id'))}", md(scenario.get("description")),
                f"Makespan {scenario.get('makespan_minutes')} min; cost {scenario.get('total_incremental_cost')}; status {scenario.get('status')}. This is not measured performance.", ""]
    out += ["## Uncertainty and confirmations", ""]
    out += [f"- Uncertainty: {md(x)}" for x in spec.get("uncertainty", [])]
    out += [f"- Confirmation: {md(x)}" for x in spec.get("confirmation_items", [])]
    out += ["", "## Change log", "", table(["Version/time", "Change"],
            [[c.get("version", c.get("time")) if isinstance(c, dict) else None, c.get("change", c.get("detail")) if isinstance(c, dict) else c] for c in spec.get("change_log", [])]),
            "", "## Sources", "", table(["Path", "Kind/status", "SHA-256"],
            [[s.get("path"), f"{s.get('kind', '')}/{s.get('status', '')}", s.get("sha256")] for s in spec.get("sources", []) if isinstance(s, dict)]), ""]
    return "\n".join(out)


def booking_markdown(spec: dict[str, Any], baseline: dict[str, Any], scenarios: list[dict[str, Any]]) -> str:
    out = ["# Booking sheet — relative planning minutes only", "",
           "**Not a reservation.** Times are minute offsets from a chosen planning origin. Confirm actual calendars and safety/resource ownership separately.", "",
           "## Resource calendars", "", table(["Resource", "Kind", "Origin", "Availability", "Bookable slots"],
            [[r.get("id"), r.get("kind"), (r.get("provenance") or {}).get("origin") if isinstance(r.get("provenance"), dict) else None,
              r.get("availability_windows"), r.get("booking_slots")] for r in spec.get("resources", [])])]
    for schedule in [baseline, *scenarios]:
        out += ["", f"## {md(schedule.get('scenario_id'))}", "",
                f"Status: {schedule.get('status')}; makespan: {schedule.get('makespan_minutes')} min.", ""]
        resource_ids = sorted({rid for row in schedule.get("tasks", []) for rid in row.get("resource_ids", [])})
        for rid in resource_ids:
            out += [f"### {md(rid)}", "", table(["Start", "End", "Task", "Equipment", "Operator", "Handoff after"],
                    [[r.get("start_minute"), r.get("end_minute"), r.get("task_id"), r.get("equipment_id"), r.get("operator_id"), r.get("handoff_minutes")]
                     for r in sorted([x for x in schedule.get("tasks", []) if rid in x.get("resource_ids", [])],
                                     key=lambda x: (dec(x["start_minute"]), x["task_id"]))]), ""]
        out += ["### Dependency handoffs", "", table(["Predecessor", "Successor", "Predecessor end", "Handoff", "Earliest release", "Successor start", "Metadata"],
                [[r.get("task_id"), child.get("task_id"), r.get("end_minute"), r.get("handoff_minutes"),
                  str(dec(r.get("end_minute")) + dec(r.get("handoff_minutes"))), child.get("start_minute"), r.get("handoff")]
                 for r in schedule.get("tasks", []) for child in schedule.get("tasks", []) if r.get("task_id") in child.get("dependencies", [])])]
        if schedule.get("unscheduled_tasks"):
            out += ["", "### Unscheduled tasks — action required", "", table(["Task", "Reason"],
                    [[u.get("task_id"), u.get("reason")] for u in schedule["unscheduled_tasks"]])]
        out += [""]
    return "\n".join(out)


def execution_checklist_markdown(spec: dict[str, Any]) -> str:
    out = ["# Execution checklist", "", "Planning checklist only; it is not authorization to execute. Confirm safety, ethics, resource ownership and source-backed assumptions first.", ""]
    for task in spec.get("tasks", []):
        if not isinstance(task, dict):
            continue
        out += [f"## {md(task.get('id'))}: {md(task.get('name', task.get('id')))}",
                f"- Owner role: {md(task.get('owner_role'))}; duration basis: {md(task.get('duration_basis'))}",
                f"- Evidence: {md(task.get('evidence_refs', []))}", "", "### Preconditions"]
        out += [f"- [ ] {md(item)}" for item in task.get("preconditions", [])]
        out += ["", "### Ordered procedure"]
        out += [f"- [ ] Step {index}: {md(item)}" for index, item in enumerate(task.get("procedure", []), start=1)]
        out += ["", "### Safety controls"]
        out += [f"- [ ] {md(item)}" for item in task.get("safety_controls", [])]
        out += ["", "### Postconditions and records"]
        out += [f"- [ ] {md(item)}" for item in task.get("postconditions", [])]
        out += [f"- [ ] Record captured: {md(item)}" for item in task.get("records", [])]
        out += ["", f"Handoff: {md(task.get('handoff_minutes'))} min; {md(task.get('handoff'))}", ""]
    return "\n".join(out)


def optimization_markdown(report: dict[str, Any]) -> str:
    out = ["# Optimization review", "", report.get("scope", ""), "",
           "## Constraint headroom", "", table(["Metric", "Value"], [
               ["Deadline slack (relative minutes)", report.get("constraint_headroom", {}).get("deadline_slack_minutes")],
               ["Budget headroom (exact)", report.get("constraint_headroom", {}).get("budget_headroom_exact")],
           ]), "", "## Bottlenecks", "", table(["Resource", "Busy minutes", "Utilization", "Tasks"], [
               [row.get("resource_id"), row.get("busy_minutes"), row.get("utilization_ratio"), row.get("task_ids")]
               for row in report.get("bottlenecks", [])]), "", "## Hypothetical probes", ""]
    for row in report.get("probes", []):
        out += [f"- **{md(row.get('probe_id'))}** — {md(row.get('action'))}",
                f"  - Probe makespan {md(row.get('probe_makespan_minutes'))} min; saved {md(row.get('makespan_saved_minutes'))} min; cost delta {md(row.get('cost_delta_exact'))}.",
                f"  - Risk: {md(row.get('risk'))}", f"  - Verification: {md(row.get('verification'))}"]
    if not report.get("probes"):
        out += ["No improving deterministic probe was found under the authored task/resource definitions. This is not proof that the plan is optimal."]
    out += ["", "## Ranked recommendations", ""]
    for row in report.get("recommendations", []):
        out += [f"{row.get('priority')}. {md(row.get('action'))}", f"   - Benefit: {md(row.get('expected_benefit'))}",
                f"   - Evidence: {md(row.get('evidence_refs', []))}; verification: {md(row.get('verification'))}"]
    out += ["", "## Parameter tradeoffs", "", table(["Parameter", "Selected", "Basis", "Alternatives", "Tradeoff", "Failure mode"], [
        [row.get("parameter"), row.get("selected_value"), row.get("basis_type"), row.get("alternatives_considered"), row.get("tradeoff"), row.get("failure_mode")]
        for row in report.get("parameter_tradeoffs", [])]), "", "## Risk actions", ""]
    for row in report.get("risk_actions", []):
        out += [f"- **{md(row.get('risk_id'))}** — owner {md(row.get('owner'))}; trigger {md(row.get('trigger'))}; stop {md(row.get('stop_rule'))}; contingency {md(row.get('contingency'))}; escalation {md(row.get('escalation'))}."]
    return "\n".join(out) + "\n"


def simple_source(path: Path, kind: str) -> dict[str, Any]:
    data = path.read_bytes()
    return {"path": str(path), "kind": kind, "status": "read", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def validate_source_records(spec: dict[str, Any], case_path: Path, task_path: Path, work: Path) -> list[dict[str, Any]]:
    """Bind every claimed source to bootstrap identity and current file bytes."""
    errors: list[dict[str, Any]] = []
    catalog_path = work / "material_sources.json"
    if not catalog_path.exists():
        return [error("SOURCE_CATALOG_MISSING", "Run bootstrap first so material_sources.json binds source paths and hashes.")]
    try:
        catalog = read_json(catalog_path)
        if not isinstance(catalog, list):
            raise ValueError("material_sources.json must be an array")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return [error("SOURCE_CATALOG_INVALID", str(exc))]
    by_path = {str(Path(record.get("path", "")).resolve()): record for record in catalog
               if isinstance(record, dict) and record.get("path")}
    actual_special = {str(case_path.resolve()): simple_source(case_path, "case_json"),
                      str(task_path.resolve()): simple_source(task_path, "task_markdown")}
    for index, source in enumerate(spec.get("sources", []) if isinstance(spec.get("sources"), list) else []):
        if not isinstance(source, dict) or not source.get("path"):
            errors.append(error("SOURCE_RECORD_INVALID", f"sources[{index}] must contain an actual path and SHA-256."))
            continue
        key = str(Path(str(source["path"])).resolve())
        expected = actual_special.get(key) or by_path.get(key)
        if expected is None:
            errors.append(error("SOURCE_NOT_IN_BOOTSTRAP", f"Source {source.get('path')} is absent from the current case/task/bootstrap catalog.", source_index=index))
            continue
        if source.get("sha256") != expected.get("sha256"):
            errors.append(error("SOURCE_HASH_MISMATCH", f"Declared source hash differs from bootstrap/current input for {source.get('path')}.", source_index=index))
        if key in by_path and key not in actual_special and expected.get("status") not in ("text_read", "text_extracted"):
            errors.append(error("SOURCE_NOT_TEXT_READ", f"Material {source.get('path')} has status {expected.get('status')}; do not cite its unread contents as evidence.", source_index=index))
        try:
            current_hash = hashlib.sha256(Path(key).read_bytes()).hexdigest()
            if current_hash != expected.get("sha256") or source.get("sha256") != current_hash:
                errors.append(error("SOURCE_CURRENT_BYTES_CHANGED", f"Source bytes changed after bootstrap: {source.get('path')}.", source_index=index))
        except OSError as exc:
            errors.append(error("SOURCE_UNREADABLE", str(exc), source_index=index))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--spec", default="/app/work/schedule_spec.json")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    args = parser.parse_args(argv)
    case_path, task_path, spec_path = Path(args.case), Path(args.task), Path(args.spec)
    work, output = Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    try:
        return execute(case_path, task_path, spec_path, work, output)
    except (OSError, ValueError, TypeError, decimal.InvalidOperation) as exc:
        try:
            failed_case = read_json(case_path)
            if not isinstance(failed_case, dict):
                failed_case = {"case_id": "unknown_case"}
        except Exception:
            failed_case = {"case_id": "unknown_case"}
        result = write_blocked_result(output, failed_case, "compile", exc)
        print(json.dumps({"status": "blocked", "case_id": result["case_id"], "error": str(exc)}, ensure_ascii=False))
        return 2


def execute(case_path: Path, task_path: Path, spec_path: Path, work: Path, output: Path) -> int:
    case, spec = read_json(case_path), read_json(spec_path)
    if not isinstance(case, dict) or not isinstance(spec, dict):
        raise ValueError("case and spec must be JSON objects")
    task_path.read_text(encoding="utf-8")  # fail honestly if original task is unavailable
    assessment = audit_candidates(case)
    write_json(output / "candidate_assessment.json", assessment)
    scientific_errors = validate_scientific(spec, case)
    scientific_errors.extend(validate_source_records(spec, case_path, task_path, work))
    quality_errors, quality_report = validate_quality(spec, case, case_path, task_path, work)
    scientific_errors.extend(quality_errors)
    write_json(output / "quality_report.json", quality_report)
    write_json(output / "parameter_decisions.json", {"case_id": case_identifier(case), "decisions": spec.get("parameter_decisions", [])})
    write_json(output / "evidence_ledger.json", {"case_id": case_identifier(case), "evidence": spec.get("evidence", [])})
    limits = resource_limits(case)
    baseline = run_schedule(spec, contract_limits=limits)
    raw_disruptions = spec.get("disruptions", [])
    if not isinstance(raw_disruptions, list):
        scientific_errors.append(error("INVALID_DISRUPTIONS", "disruptions must be an array."))
        raw_disruptions = []
    scenarios = [run_schedule(spec, disruption=d, scenario_id=str(d.get("id", f"scenario_{i+1}")) if isinstance(d, dict) else f"scenario_{i+1}", contract_limits=limits)
                 for i, d in enumerate(raw_disruptions)]
    if not scenarios:
        no_disruption = {"id": "no_disruption_supplied", "description": "No what-if supplied; baseline calendar reapplied unchanged.",
                         "resource_unavailable": [], "task_delays": []}
        scenarios = [run_schedule(spec, disruption=no_disruption, scenario_id="no_disruption_supplied", contract_limits=limits)]
    comparisons = [compare_schedules(baseline, scenario) for scenario in scenarios]
    optimization_report = analyze_optimizations(spec, baseline, scenarios, limits)
    write_json(output / "optimization_report.json", optimization_report)
    (output / "optimization.md").write_text(optimization_markdown(optimization_report), encoding="utf-8")
    (output / "execution_checklist.md").write_text(execution_checklist_markdown(spec), encoding="utf-8")
    schedule_doc = {
        "case_id": case_identifier(case), "time_unit": "relative_planning_minute",
        "baseline": baseline, "scenarios": scenarios, "comparisons": comparisons,
        "est_days_policy": "Candidate est_days is audited only against deadline_days and is never converted into DAG task minutes.",
        "reservation_status": "not_reserved_planning_only",
    }
    plan_doc = {"case_id": case_identifier(case), "scientific_runbook": spec,
                "artifact_scope": "planning_only_not_scientific_safety_or_reservation_approval"}
    write_json(output / "plan.json", plan_doc)
    write_json(output / "schedule.json", schedule_doc)
    (output / "runbook.md").write_text(runbook_markdown(spec, baseline, scenarios), encoding="utf-8")
    (output / "booking_sheet.md").write_text(booking_markdown(spec, baseline, scenarios), encoding="utf-8")
    context_label = "SYNTHETIC EXAMPLE / WHAT-IF" if case.get("synthetic") is True or "SYNTHETIC" in str(spec.get("plan_label", "")).upper() else "RELATIVE-TIME PLAN / WHAT-IF"
    render_info = render_comparison(baseline, scenarios[0], output / "comparison.svg", output / "comparison.png", context_label)
    all_schedule_errors = [{"scenario_id": baseline["scenario_id"], **e} for e in baseline.get("errors", [])]
    all_schedule_errors += [{"scenario_id": s["scenario_id"], **e} for s in scenarios for e in s.get("errors", [])]
    statuses = [baseline.get("status"), *(s.get("status") for s in scenarios)]
    if scientific_errors or "blocked" in statuses:
        status = "blocked"
    elif "partial" in statuses:
        status = "partial"
    else:
        status = "complete"
    proposed = [r for r in spec.get("resources", []) if isinstance(r, dict) and isinstance(r.get("provenance"), dict)
                and r["provenance"].get("origin") in ("proposed", "unknown")]
    uncertainty = list(spec.get("uncertainty", []))
    uncertainty += [{"item": f"Resource {r.get('id')} is {r['provenance'].get('origin')}; its calendar is an explicit assumption, not a supplied fact.",
                     "resource_id": r.get("id")} for r in proposed]
    uncertainty += [{"item": "PNG renderer is ASCII-only for bitmap text; SVG/JSON preserve Unicode.",
                     "affected_artifact": "comparison.png"}]
    confirmations = list(spec.get("confirmation_items", []))
    confirmations += [{"item": f"Confirm proposed/unknown resource {r.get('id')} and its availability before execution.", "status": "open"} for r in proposed]
    changes = list(spec.get("change_log", []))
    changes.append({"event": "compile",
                    "detail": "Validated scientific sections and DAG; computed baseline and independent what-if schedules using exact Decimal arithmetic; rendered SVG/PNG."})
    sources = list(spec.get("sources", []))
    for source in (simple_source(case_path, "case_json"), simple_source(task_path, "task_markdown")):
        if not any(isinstance(s, dict) and s.get("path") == source["path"] for s in sources):
            sources.append(source)
    validation = {
        "case_id": case_identifier(case), "status": status,
        "scientific_errors": scientific_errors, "schedule_errors": all_schedule_errors,
        "quality_report": quality_report,
        "scientific_sections": {key: len(spec.get(key, [])) if isinstance(spec.get(key), list) else 0
                                for key in ("hypotheses", "variables", "controls", "tasks", "acceptance_criteria", "risks", "uncertainty", "change_log", "confirmation_items")},
        "resource_exclusivity": "Checked for every equipment/operator/extra resource in every scenario; overlap is an error.",
        "cost_semantics": "Sum of exact Decimal per-task incremental_cost values; candidate quote arithmetic is separately audited, not silently substituted.",
        "criticality": "Dependency critical path is identified. Resource schedule-chain is explicitly an approximation; no global optimality claim.",
        "scenario_claim": "What-if deterministic rescheduling, not measured performance.",
        "render": render_info,
        "unscheduled_task_counts": {s["scenario_id"]: len(s.get("unscheduled_tasks", [])) for s in [baseline, *scenarios]},
        "inventory_audits": {s["scenario_id"]: s.get("inventory_audit", {}) for s in [baseline, *scenarios]},
        "optimization_probe_count": len(optimization_report.get("probes", [])),
    }
    write_json(output / "validation.json", validation)
    artifacts = {
        "plan": rel_artifact("plan.json"), "runbook": rel_artifact("runbook.md"),
        "schedule": rel_artifact("schedule.json"), "booking_sheet": rel_artifact("booking_sheet.md"),
        "validation": rel_artifact("validation.json"),
        "comparison": {"svg": "comparison.svg", "png": "comparison.png", "scenarios": comparisons,
                       "claim": "what-if planning comparison only"},
        "candidate_assessment": assessment,
        "quality_report": rel_artifact("quality_report.json"),
        "parameter_decisions": rel_artifact("parameter_decisions.json"),
        "evidence_ledger": rel_artifact("evidence_ledger.json"),
        "optimization_report": rel_artifact("optimization_report.json"),
        "optimization": rel_artifact("optimization.md"),
        "execution_checklist": rel_artifact("execution_checklist.md"),
    }
    result = build_result(case, status=status, artifacts=artifacts, candidate_assessment=assessment,
                          sources=sources, uncertainty=uncertainty, change_log=changes,
                          confirmation_items=confirmations, spec=spec)
    result["schedule_summary"] = {"baseline_makespan_minutes": baseline.get("makespan_minutes"),
                                  "baseline_total_incremental_cost": baseline.get("total_incremental_cost"),
                                  "scenario_ids": [s.get("scenario_id") for s in scenarios],
                                  "reservation_status": "not_reserved_planning_only"}
    result["output_contract_check"] = {"required_fields": len(required_fields(case)),
                                       "unmapped_fields": result["unmapped_required_fields"]}
    write_json(output / "result.json", result)
    validation["output_contract_check"] = result["output_contract_check"]
    write_json(output / "validation.json", validation)
    marker = output / "BOOTSTRAP_PARTIAL.md"
    if marker.exists():
        marker.write_text("# Bootstrap checkpoint superseded\n\nCompile has now run. The authoritative current status is in `result.json` and `validation.json`; the early partial checkpoint is no longer current.\n", encoding="utf-8")
    print(json.dumps({"status": status, "case_id": case_identifier(case),
                      "baseline_makespan": baseline.get("makespan_minutes"),
                      "scenario_makespans": [s.get("makespan_minutes") for s in scenarios],
                      "cost": baseline.get("total_incremental_cost"),
                      "scientific_errors": len(scientific_errors), "schedule_errors": len(all_schedule_errors)}, ensure_ascii=False))
    return 2 if status == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
