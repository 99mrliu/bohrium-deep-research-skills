#!/usr/bin/env python3
"""Source-grounded evidence, parameter-rationale and executability audits."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from common import case_identifier, dec, parameter_domains, read_json


def _error(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"code": code, "message": message, **extra}


def _nonempty(value: Any) -> bool:
    return value not in (None, "", [], {})


def json_pointer(document: Any, pointer: str) -> Any:
    """Resolve an RFC 6901 JSON pointer without evaluating paths."""
    if pointer == "":
        return document
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("json_pointer must be '' or start with '/'")
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            current = current[token]
        elif isinstance(current, list):
            if not token.isdigit():
                raise ValueError(f"list index {token!r} is not numeric")
            current = current[int(token)]
        else:
            raise ValueError(f"pointer segment {token!r} traverses a scalar")
    return current


def _catalog_by_path(work: Path) -> dict[str, dict[str, Any]]:
    path = work / "material_sources.json"
    if not path.exists():
        return {}
    try:
        rows = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return {str(Path(row.get("path", "")).resolve()): row for row in rows
            if isinstance(row, dict) and row.get("path")}


def _source_payload(source_path: Path, locator: dict[str, Any], catalog: dict[str, dict[str, Any]],
                    case_path: Path, task_path: Path) -> tuple[str, str]:
    """Return the exact source slice and a human-readable locator label."""
    resolved = str(source_path.resolve())
    if "json_pointer" in locator:
        pointer = locator["json_pointer"]
        document = read_json(source_path)
        value = json_pointer(document, pointer)
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
        return payload, f"json_pointer={pointer}"
    line_start = locator.get("line_start")
    line_end = locator.get("line_end", line_start)
    if isinstance(line_start, bool) or not isinstance(line_start, int) or line_start < 1:
        raise ValueError("line_start must be a positive 1-based integer")
    if isinstance(line_end, bool) or not isinstance(line_end, int) or line_end < line_start:
        raise ValueError("line_end must be an integer >= line_start")
    record = catalog.get(resolved)
    if resolved in (str(case_path.resolve()), str(task_path.resolve())):
        text_path = source_path
        extractor = "utf-8 source text"
    elif record and record.get("text_extract"):
        text_path = Path(str(record["text_extract"]))
        extractor = str(record.get("extractor", "text extraction"))
    else:
        raise ValueError("source has no readable text extract; do not cite unread contents")
    lines = text_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if line_start > len(lines):
        raise ValueError(f"line_start {line_start} exceeds source line count {len(lines)}")
    selected = lines[line_start - 1:min(line_end, len(lines))]
    return "\n".join(selected), f"lines={line_start}-{line_end}; extractor={extractor}"


def _claim_index(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    claims: dict[str, dict[str, Any]] = {}
    for section in ("hypotheses", "variables", "controls", "acceptance_criteria", "risks", "tasks"):
        rows = spec.get(section, [])
        if not isinstance(rows, list):
            continue
        for index, row in enumerate(rows):
            if isinstance(row, dict) and _nonempty(row.get("id")):
                claims[str(row["id"])] = {"section": section, "index": index, "item": row}
    decisions = spec.get("parameter_decisions", [])
    if isinstance(decisions, list):
        for index, row in enumerate(decisions):
            if isinstance(row, dict) and _nonempty(row.get("parameter")):
                claims[f"PD:{row['parameter']}"] = {"section": "parameter_decisions", "index": index, "item": row}
    return claims


def validate_parameter_decisions(spec: dict[str, Any], case: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    domains = parameter_domains(case)
    rows = spec.get("parameter_decisions")
    if domains and not isinstance(rows, list):
        return [_error("PARAMETER_DECISIONS_REQUIRED", "parameter_decisions must explicitly cover every canonical parameter domain.")], {
            "status": "fail", "domain_count": len(domains), "decision_count": 0, "decisions": []}
    rows = rows if isinstance(rows, list) else []
    by_name: dict[str, dict[str, Any]] = {}
    required = ("parameter", "selected_value", "unit", "rationale", "basis_type",
                "evidence_refs", "alternatives_considered", "tradeoff", "failure_mode", "confirmation_status")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(_error("INVALID_PARAMETER_DECISION", f"parameter_decisions[{index}] must be an object.", index=index))
            continue
        name = str(row.get("parameter", ""))
        if not name:
            errors.append(_error("INVALID_PARAMETER_DECISION", f"parameter_decisions[{index}] lacks parameter.", index=index))
            continue
        if name in by_name:
            errors.append(_error("DUPLICATE_PARAMETER_DECISION", f"Duplicate decision for {name}.", parameter=name))
        by_name[name] = row
        for field in required:
            if field not in row or not _nonempty(row[field]):
                errors.append(_error("INCOMPLETE_PARAMETER_DECISION", f"Decision {name} lacks {field}.", parameter=name, field=field))
        if name in domains:
            if row.get("unit") != domains[name].get("unit"):
                errors.append(_error("PARAMETER_UNIT_MISMATCH", f"Decision {name} unit must match canonical domain unit {domains[name].get('unit')!r}.",
                                     parameter=name, expected=domains[name].get("unit"), observed=row.get("unit")))
            selected = spec.get("selected_parameters", {})
            if not isinstance(selected, dict) or name not in selected or row.get("selected_value") != selected.get(name):
                errors.append(_error("PARAMETER_DECISION_VALUE_MISMATCH", f"Decision {name} selected_value must equal selected_parameters.{name}.",
                                     parameter=name))
        else:
            errors.append(_error("UNKNOWN_PARAMETER_DECISION", f"Decision {name} has no canonical domain.", parameter=name))
        if row.get("basis_type") not in ("source_backed", "pre_experiment", "expert_assumption", "contract_constraint"):
            errors.append(_error("PARAMETER_BASIS_INVALID", f"Decision {name} basis_type is not recognized.", parameter=name))
        if not isinstance(row.get("alternatives_considered"), list) or not row.get("alternatives_considered"):
            errors.append(_error("PARAMETER_ALTERNATIVES_REQUIRED", f"Decision {name} alternatives_considered must be a nonempty array.", parameter=name))
        refs = row.get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            errors.append(_error("PARAMETER_EVIDENCE_REQUIRED", f"Decision {name} needs at least one evidence_refs entry; assumptions must link to the source that exposes the gap.",
                                 parameter=name))
    for name in sorted(set(domains) - set(by_name)):
        errors.append(_error("PARAMETER_DECISION_MISSING", f"No decision recorded for canonical parameter {name}.", parameter=name))
    report = {
        "status": "pass" if not errors else "fail",
        "domain_count": len(domains),
        "decision_count": len(rows),
        "source_backed_count": sum(1 for row in rows if isinstance(row, dict) and row.get("basis_type") == "source_backed"),
        "assumption_count": sum(1 for row in rows if isinstance(row, dict) and row.get("basis_type") in ("pre_experiment", "expert_assumption")),
        "decisions": rows,
        "rule": "Every selected parameter needs units, alternatives, tradeoff, failure mode, confirmation status and a source-grounded rationale or an explicit linked assumption.",
    }
    return errors, report


def validate_executability(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    rows = spec.get("tasks", []) if isinstance(spec.get("tasks"), list) else []
    required_lists = ("preconditions", "procedure", "postconditions", "safety_controls")
    for index, task in enumerate(rows):
        if not isinstance(task, dict):
            continue
        tid = str(task.get("id", index))
        for field in required_lists:
            if not isinstance(task.get(field), list) or not task.get(field):
                errors.append(_error("EXECUTABLE_TASK_FIELD_MISSING", f"Task {tid} needs a nonempty {field} array.", task_id=tid, field=field))
        for field in ("duration_basis", "owner_role"):
            if not _nonempty(task.get(field)):
                errors.append(_error("EXECUTABLE_TASK_FIELD_MISSING", f"Task {tid} needs {field}.", task_id=tid, field=field))
        procedure = task.get("procedure")
        if isinstance(procedure, list) and any(not isinstance(step, (str, dict)) or not _nonempty(step) for step in procedure):
            errors.append(_error("INVALID_TASK_PROCEDURE", f"Task {tid} procedure entries must be nonempty strings or objects.", task_id=tid))
    for index, risk in enumerate(spec.get("risks", []) if isinstance(spec.get("risks"), list) else []):
        if not isinstance(risk, dict):
            continue
        for field in ("owner", "detection_stage", "severity", "recovery_time_minutes", "escalation"):
            if field not in risk or not _nonempty(risk[field]):
                errors.append(_error("INCOMPLETE_RISK_CONTROL", f"Risk {risk.get('id', index)} lacks {field}.",
                                     risk_id=risk.get("id", index), field=field))
        if "recovery_time_minutes" in risk:
            try:
                if dec(risk["recovery_time_minutes"], f"risk {risk.get('id', index)}.recovery_time_minutes", minimum=dec(0)) < 0:
                    raise ValueError("negative")
            except ValueError as exc:
                errors.append(_error("INVALID_RISK_RECOVERY_TIME", f"Risk {risk.get('id', index)} recovery_time_minutes must be a nonnegative Decimal: {exc}",
                                     risk_id=risk.get("id", index)))
    resources = spec.get("resources", []) if isinstance(spec.get("resources"), list) else []
    resource_ids = {str(resource.get("id")) for resource in resources if isinstance(resource, dict) and resource.get("id")}
    for index, resource in enumerate(resources):
        if not isinstance(resource, dict):
            continue
        rid = str(resource.get("id", index))
        if "criticality" not in resource or not _nonempty(resource.get("criticality")):
            errors.append(_error("RESOURCE_CONTROL_REQUIRED", f"Resource {rid} needs criticality.", resource_id=rid, field="criticality"))
        if "substitute_ids" not in resource or not isinstance(resource.get("substitute_ids"), list):
            errors.append(_error("RESOURCE_CONTROL_REQUIRED", f"Resource {rid} needs substitute_ids (empty is allowed).", resource_id=rid, field="substitute_ids"))
        else:
            for substitute in resource.get("substitute_ids", []):
                if str(substitute) not in resource_ids:
                    errors.append(_error("RESOURCE_SUBSTITUTE_UNKNOWN", f"Resource {rid} cites undeclared substitute {substitute}.", resource_id=rid, substitute_id=str(substitute)))
        if resource.get("kind") in ("equipment", "operator") and "qualification_required" not in resource:
            errors.append(_error("RESOURCE_CONTROL_REQUIRED", f"Resource {rid} needs qualification_required.", resource_id=rid, field="qualification_required"))
    report = {
        "status": "pass" if not errors else "fail",
        "task_count": len(rows),
        "required_task_fields": [*required_lists, "duration_basis", "owner_role"],
        "risk_count": len(spec.get("risks", [])) if isinstance(spec.get("risks"), list) else 0,
        "resource_count": len(resources),
        "rule": "A task is executable only when preconditions, ordered procedure, postconditions, safety controls, duration basis and accountable owner are explicit.",
    }
    return errors, report


def validate_evidence(spec: dict[str, Any], case_path: Path, task_path: Path, work: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    rows = spec.get("evidence")
    if not isinstance(rows, list) or not rows:
        return [_error("EVIDENCE_LEDGER_REQUIRED", "evidence must be a nonempty ledger of exact source slices linked to claims.")], {
            "status": "fail", "evidence_count": 0, "claim_count": 0, "claims_with_evidence": 0, "claims_without_evidence": [], "entries": []}
    catalog = _catalog_by_path(work)
    by_id: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(_error("INVALID_EVIDENCE", f"evidence[{index}] must be an object.", index=index))
            continue
        eid = str(row.get("id", ""))
        if not eid:
            errors.append(_error("INVALID_EVIDENCE", f"evidence[{index}] lacks id.", index=index))
            continue
        if eid in by_id:
            errors.append(_error("DUPLICATE_EVIDENCE_ID", f"Duplicate evidence id {eid}.", evidence_id=eid))
        by_id[eid] = row
        for field in ("source_path", "sha256", "locator", "quote", "claim_refs", "evidence_type", "limitations"):
            if field not in row or not _nonempty(row[field]):
                errors.append(_error("INCOMPLETE_EVIDENCE", f"Evidence {eid} lacks {field}.", evidence_id=eid, field=field))
        source_path = Path(str(row.get("source_path", "")))
        try:
            current_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        except OSError as exc:
            errors.append(_error("EVIDENCE_SOURCE_UNREADABLE", f"Evidence {eid} source is unreadable: {exc}", evidence_id=eid))
            continue
        if row.get("sha256") != current_hash:
            errors.append(_error("EVIDENCE_HASH_MISMATCH", f"Evidence {eid} sha256 does not match current source bytes.", evidence_id=eid))
        locator = row.get("locator")
        if not isinstance(locator, dict):
            errors.append(_error("INVALID_EVIDENCE_LOCATOR", f"Evidence {eid} locator must be an object.", evidence_id=eid))
            continue
        try:
            payload, label = _source_payload(source_path, locator, catalog, case_path, task_path)
            quote = row.get("quote")
            if not isinstance(quote, str) or not quote or quote not in payload:
                errors.append(_error("EVIDENCE_QUOTE_MISMATCH", f"Evidence {eid} quote is not an exact substring of {label}.", evidence_id=eid, locator=label))
        except (OSError, ValueError, KeyError, IndexError, json.JSONDecodeError) as exc:
            errors.append(_error("EVIDENCE_LOCATOR_INVALID", f"Evidence {eid} locator cannot be resolved: {exc}", evidence_id=eid))
    claims = _claim_index(spec)
    evidence_claims: dict[str, set[str]] = {eid: set() for eid in by_id}
    for eid, row in by_id.items():
        refs = row.get("claim_refs")
        if not isinstance(refs, list):
            errors.append(_error("INVALID_EVIDENCE_CLAIM_REFS", f"Evidence {eid} claim_refs must be an array.", evidence_id=eid))
            continue
        if len(set(map(str, refs))) != len(refs):
            errors.append(_error("DUPLICATE_EVIDENCE_CLAIM_REF", f"Evidence {eid} contains duplicate claim_refs.", evidence_id=eid))
        for claim_ref in refs:
            cid = str(claim_ref)
            if cid not in claims:
                errors.append(_error("EVIDENCE_UNKNOWN_CLAIM", f"Evidence {eid} cites unknown claim {cid}.", evidence_id=eid, claim_id=cid))
            else:
                evidence_claims[eid].add(cid)
    for cid, claim in claims.items():
        refs = claim["item"].get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            errors.append(_error("CLAIM_EVIDENCE_REQUIRED", f"{claim['section']} claim {cid} needs evidence_refs.", claim_id=cid, section=claim["section"]))
            continue
        for eid in refs:
            if str(eid) not in by_id:
                errors.append(_error("CLAIM_EVIDENCE_UNKNOWN", f"Claim {cid} cites unknown evidence {eid}.", claim_id=cid, evidence_id=eid))
            elif cid not in evidence_claims[str(eid)]:
                errors.append(_error("EVIDENCE_CLAIM_BACKLINK_MISSING", f"Evidence {eid} must list {cid} in claim_refs for bidirectional backlink.", evidence_id=eid, claim_id=cid))
    without = sorted(cid for cid, claim in claims.items()
                     if not isinstance(claim["item"].get("evidence_refs"), list) or not claim["item"].get("evidence_refs"))
    report = {
        "status": "pass" if not errors else "fail",
        "evidence_count": len(rows),
        "claim_count": len(claims),
        "claims_with_evidence": len(claims) - len(without),
        "claims_without_evidence": without,
        "source_paths": sorted({str(row.get("source_path")) for row in rows if isinstance(row, dict)}),
        "entries": rows,
        "rule": "Every evidence quote must exactly match a resolved JSON pointer or line range in current source bytes; every claim/evidence pair must be bidirectionally linked.",
    }
    return errors, report


def validate_quality(spec: dict[str, Any], case: dict[str, Any], case_path: Path, task_path: Path,
                     work: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if str(spec.get("case_id")) != case_identifier(case):
        # compile_runbook already reports this with its canonical code.
        pass
    parameter_errors, parameter_report = validate_parameter_decisions(spec, case)
    executable_errors, executable_report = validate_executability(spec)
    evidence_errors, evidence_report = validate_evidence(spec, case_path, task_path, work)
    errors = [*parameter_errors, *executable_errors, *evidence_errors]
    report = {
        "status": "pass" if not errors else "fail",
        "parameter_decisions": parameter_report,
        "executability": executable_report,
        "evidence": evidence_report,
        "error_count": len(errors),
    }
    return errors, report
