#!/usr/bin/env python3
"""Constraint Ledger Plus: provenance, response trade-offs, and bounded planning search.

Python standard library only.  This program audits supplied planning artifacts; it never
executes an experiment, predicts an unmeasured response, or establishes scientific validity.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction

KNOWN_FIELDS = (
    "case_id", "revised_plan", "candidate_assessment", "validation", "status",
    "uncertainty", "sources", "change_log", "confirmation_items", "response_tradeoff",
    "search_trace", "best_supplied_evaluation",
)
TEXT_SUFFIXES = {".txt", ".md", ".json", ".csv", ".tsv", ".yaml", ".yml", ".xml", ".html"}
SECTIONS = (
    "hypotheses", "variables", "controls", "parameter_choices", "response_metrics",
    "steps", "resources", "time_breakdown", "risks", "exceptions",
    "expert_confirmations", "search_strategy", "stop_criteria", "uncertainties", "revised_plan",
)
RESPONSE_BASES = ("source_reported", "prospective_assumption", "unmeasured", "synthetic_example")


def decimal_default(value):
    if isinstance(value, Decimal):
        return decimal_text(value)
    raise TypeError(type(value).__name__)


def dump_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=decimal_default, allow_nan=False) + "\n"


def decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    return format(value, "f")


def precision_for(*values):
    """Enough context precision for exact addition/multiplication of Decimal inputs."""
    digits = 0
    for value in values:
        if isinstance(value, Decimal):
            digits += len(value.as_tuple().digits) + max(0, value.as_tuple().exponent) + 4
    return max(50, 2 * digits + 20)


def exact_decimal_sum(values):
    values = [value for value in values if value is not None]
    with localcontext() as context:
        context.prec = precision_for(*values)
        return sum(values, Decimal(0))


def decode_utf8_prefix(data: bytes, truncated: bool) -> str:
    last_error = None
    for removed in range(4 if truncated else 1):
        try:
            return data[:len(data) - removed].decode("utf-8", "strict") if removed else data.decode("utf-8", "strict")
        except UnicodeError as exc:
            last_error = exc
    raise last_error


def write_json(path: Path, value) -> None:
    write_text(path, dump_text(value))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def reject_constant(token):
    raise ValueError("non-finite JSON number: " + token)


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle, parse_float=Decimal, parse_constant=reject_constant)


def as_decimal(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, (int, str)):
        try:
            result = Decimal(str(value))
        except InvalidOperation:
            return None
    else:
        return None
    if not result.is_finite():
        return None
    if len(result.as_tuple().digits) > 512 or abs(result.as_tuple().exponent) > 512:
        return None
    return result


def as_fraction(value):
    number = as_decimal(value)
    return Fraction(number) if number is not None else None


def fraction_text(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else str(value.numerator) + "/" + str(value.denominator)


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def required_fields(case) -> list[str]:
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    raw = contract.get("required_fields", []) if isinstance(contract, dict) else []
    fields = []
    if isinstance(raw, dict):
        fields.extend(str(key) for key in raw)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                key = item.get("name", item.get("field", item.get("key")))
                if isinstance(key, str):
                    fields.append(key)
    for field in KNOWN_FIELDS:
        if field not in fields:
            fields.append(field)
    return list(dict.fromkeys(fields))


def placeholder(field: str, reason: str):
    return {"status": "partial", "field": field, "value": None, "reason": reason}


def is_synthetic(case=None, spec=None):
    return bool((isinstance(case, dict) and case.get("synthetic") is True)
                or (isinstance(spec, dict) and spec.get("synthetic") is True))


def early_tradeoff(synthetic=False):
    result = {
        "status": "pending", "ranking_status": "unranked", "all_evaluations": [],
        "pareto": {"layers": [], "dominators": {}}, "utility": {"status": "not_computed"},
        "best_supplied_evaluation": {"status": "unavailable", "reason": "verify 尚未完成"},
        "scope": "planning_and_supplied_values_only",
    }
    if synthetic:
        result.update(synthetic=True, warning="SYNTHETIC；仅占位，不是响应实测。")
    return result


def early_search(synthetic=False):
    result = {
        "status": "pending", "candidate_production_process": {"status": "awaiting_evidence_spec"},
        "evaluations": [], "next_points": [],
        "stop": {"code": "awaiting_evidence_spec", "reason": "verify 尚未完成", "basis": "early_partial"},
        "physical_execution": "not_performed",
    }
    if synthetic:
        result.update(synthetic=True, warning="SYNTHETIC；未执行搜索或实验。")
    return result


def early_result(case, fields, reason="等待 agent 编写 evidence_spec.json"):
    synthetic = is_synthetic(case)
    result = {
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "revised_plan": {},
        "candidate_assessment": [],
        "validation": {"status": "pending", "scope": "planning_and_arithmetic_only"},
        "status": "partial",
        "decision_stage": "initialized",
        "uncertainty": [reason, "机器算术审计不构成科学验证、实测结果或安全批准。"],
        "sources": [],
        "change_log": [{"event": "bootstrap", "detail": "已保存早期诚实部分结果。"}],
        "confirmation_items": [],
        "response_tradeoff": early_tradeoff(synthetic),
        "search_trace": early_search(synthetic),
        "best_supplied_evaluation": {"status": "unavailable", "reason": "verify 尚未完成"},
        "_ledger": {"failure_category": "missing_material", "missing": ["evidence_spec.json"]},
    }
    if synthetic:
        result.update(synthetic=True, warning="SYNTHETIC；早期部分结果。")
    for field in fields:
        if field not in result:
            result[field] = placeholder(field, "动态 required_field 尚未由 evidence_spec.output_fields 填充")
    return result


def bounded_text(data: bytes, limit: int):
    truncated = len(data) > limit
    return data[:limit], truncated


def inventory_sources(input_dir: Path, work: Path, max_chars: int, pdf_timeout: int, synthetic=False):
    records = []
    material_dir = work / "materials"
    pdf_tool = shutil.which("pdftotext")
    paths = sorted((p for p in input_dir.rglob("*") if p.is_file()), key=lambda p: p.as_posix())
    for source in paths:
        rel = source.relative_to(input_dir).as_posix()
        record = {"source_path": rel, "size_bytes": source.stat().st_size}
        if synthetic:
            record["synthetic"] = True
        try:
            record["sha256"] = hash_file(source)
        except OSError as exc:
            record.update(kind="unknown", status="execution_failure", error=str(exc))
            records.append(record)
            continue
        if source.is_symlink():
            record.update(kind="symlink", status="skipped", error="不跟随输入符号链接")
            records.append(record)
            continue
        suffix = source.suffix.lower()
        extracted_name = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:16] + ".txt"
        extracted = material_dir / extracted_name
        if suffix == ".pdf":
            record["kind"] = "pdf"
            if not pdf_tool:
                record.update(status="inability", error="缺少 pdftotext；未读取该 PDF，不能声称已审计")
            else:
                try:
                    proc = subprocess.run(
                        [pdf_tool, "-layout", str(source), str(extracted)],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=pdf_timeout, check=False,
                    )
                    if proc.returncode != 0:
                        record.update(status="execution_failure", error=proc.stderr.decode("utf-8", "replace")[:2000])
                    else:
                        data, truncated = bounded_text(extracted.read_bytes(), max_chars)
                        text = decode_utf8_prefix(data, truncated)
                        write_text(extracted, text)
                        record.update(status="extracted", extraction_path="materials/" + extracted_name,
                                      truncated=truncated, extraction_command="pdftotext -layout")
                except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
                    record.update(status="execution_failure", error=str(exc))
        else:
            try:
                raw, truncated = bounded_text(source.read_bytes(), max_chars)
                text = decode_utf8_prefix(raw, truncated)
                write_text(extracted, text)
                record.update(kind="utf8_text", status="extracted", extraction_path="materials/" + extracted_name,
                              truncated=truncated)
            except UnicodeError:
                record.update(kind="non_utf8", status="skipped", error="非 PDF 且非 UTF-8 文本")
            except OSError as exc:
                record.update(kind="unknown", status="execution_failure", error=str(exc))
        record["extraction_limit_chars"] = max_chars
        records.append(record)
    write_json(work / "source_inventory.json", records)
    return records


def candidate_identity(candidate, index=None):
    if isinstance(candidate, dict):
        for key in ("candidate_id", "id", "plan_id", "version"):
            value = candidate.get(key)
            if value is not None:
                return str(value)
    return "candidate-" + str(index + 1) if index is not None else None


def candidate_aliases(candidate, index=None):
    aliases = []
    if isinstance(candidate, dict):
        for key in ("candidate_id", "id", "plan_id", "version"):
            value = candidate.get(key)
            if value is not None:
                aliases.append(str(value))
    resolved = candidate_identity(candidate, index)
    if resolved:
        aliases.append(resolved)
    return list(dict.fromkeys(aliases))


def make_template(case):
    candidates = case.get("candidate_plans", []) if isinstance(case, dict) else []
    ids = [candidate_identity(item, index) for index, item in enumerate(candidates)] if isinstance(candidates, list) else []
    cross = case.get("cross_constraints", []) if isinstance(case, dict) else []
    template = {
        "schema_note": "由 agent 根据实际材料填写；steps 只写实际实验操作，不写审计/Pareto/搜索。所有科学事实给出逐条证据；未知显式写 unknown/待确认。首次 verify 后阅读三份审计产物，再填写 final_decision 并 verify --final。",
        "protocol_quality_requirements": {
            "hypotheses": "statement + falsification", "variables": "role + names",
            "controls": "control_type + purpose + procedure + readout",
            "steps": "step_kind=experimental_operation + order + action + purpose + resources + duration + record",
            "response_metrics": "name + unit + method + acceptance + record + qc",
            "resources": "name + specification + availability_status",
            "risks": "risk + observable trigger + mitigation + residual_uncertainty",
            "expert_confirmations": "category/item/owner/status；覆盖 safety/ethics/equipment_availability/expert"
        },
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "planning_only": True,
        "scientific_claims": [{
            "id": "claim-001", "claim": "UNKNOWN：替换为材料实际命题", "status": "unknown",
            "evidence": [{"source_path": "relative/path.pdf", "page": 1, "section": "section title",
                          "line": None, "quote": "EXACT verbatim quote; otherwise mark unknown"}],
        }],
        "hypotheses": [], "variables": [], "controls": [], "parameter_choices": [],
        "response_metrics": [{"metric_id": "UNKNOWN", "name": "UNKNOWN", "unit": "UNKNOWN",
                              "method": "UNKNOWN", "acceptance": "UNKNOWN", "record": "UNKNOWN", "qc": "UNKNOWN",
                              "direction": None, "target": None, "acceptable_tolerance": None, "dominance_tolerance": None}],
        "candidate_responses": {},
        "response_ranking": {"requested": False, "weights": {},
                             "cost_dominance_tolerance": "0", "time_dominance_tolerance": "0"},
        "steps": [], "resources": [], "cross_constraints": cross, "time_breakdown": [],
        "risks": [], "exceptions": [], "expert_confirmations": [], "uncertainties": [],
        "candidate_revisions": [{"base_candidate_id": ids[0] if ids else None, "change": "UNKNOWN", "reason": "UNKNOWN"}],
        "final_decision": {"decision_status": "not_final_until_first_audit", "selected_candidate_id": None,
                           "compared_candidate_ids": [], "evidence_reviewed": [], "rationale": "UNKNOWN"},
        "revised_plan": {"base_candidate_id": ids[0] if ids else None, "version": "agent-revision-1",
                         "parameters": {}, "cost_items": [], "total_cost": None, "est_days": None,
                         "rationale": "UNKNOWN", "basis_claim_ids": []},
        "search_strategy": {"method": "fixed_candidate_audit_plus_bounded_maximin", "selection": "UNKNOWN",
                            "response_prediction": "not_performed", "max_enumeration": 512,
                            "proposal_count": 1, "per_point_cost_model": None, "observations": []},
        "stop_criteria": [], "output_fields": {}, "change_log": [],
    }
    if is_synthetic(case):
        template["synthetic"] = True
    return template


def command_bootstrap(args) -> int:
    input_dir = Path(args.input).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        case = {"case_id": None}
        result = early_result(case, required_fields(case), "缺少 /input/case.json 或显式输入等价文件")
        result["_ledger"] = {"failure_category": "missing_material", "missing": ["case.json"]}
        write_json(output / "result.json", result)
        write_json(output / "response_tradeoff.json", result["response_tradeoff"])
        write_json(output / "search_trace.json", result["search_trace"])
        print("missing material: case.json", file=sys.stderr)
        return 2
    try:
        case = load_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层必须是 object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = early_result({}, [])
        result["_ledger"] = {"failure_category": "malformed_input", "error": str(exc)}
        result["validation"] = {"status": "blocked", "error": str(exc)}
        write_json(output / "result.json", result)
        write_json(output / "response_tradeoff.json", result["response_tradeoff"])
        write_json(output / "search_trace.json", result["search_trace"])
        print("malformed case.json: " + str(exc), file=sys.stderr)
        return 3
    fields = required_fields(case)
    write_json(output / "result.json", early_result(case, fields))
    records = inventory_sources(input_dir, work, args.max_chars, args.pdf_timeout, is_synthetic(case))
    template = make_template(case)
    write_json(work / "evidence_spec.template.json", template)
    write_json(output / "evidence_spec.template.json", template)
    write_json(output / "sources.json", records)
    result = early_result(case, fields)
    result["sources"] = records
    missing = []
    if not (input_dir / "task.md").is_file():
        missing.append("task.md")
    if missing:
        result["_ledger"] = {"failure_category": "missing_material", "missing": missing + ["evidence_spec.json"]}
    write_json(output / "result.json", result)
    write_json(output / "response_tradeoff.json", result["response_tradeoff"])
    write_json(output / "search_trace.json", result["search_trace"])
    print(json.dumps({"event": "bootstrap", "sources": len(records), "template": str(work / "evidence_spec.template.json"),
                      "result": str(output / "result.json")}, ensure_ascii=False))
    return 2 if missing else 0


def add_check(checks, check_id, status, detail, **extra):
    item = {"id": check_id, "status": status, "detail": detail}
    item.update(extra)
    checks.append(item)


def enum_key(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=decimal_default, separators=(",", ":"))


def parse_domains(raw, checks):
    domains = {}
    if not isinstance(raw, dict) or not raw:
        add_check(checks, "domains.present", "fail", "parameter_domains 必须是非空 object")
        return domains
    for name, spec in raw.items():
        if not isinstance(spec, dict):
            add_check(checks, "domain." + name, "fail", "domain 必须是 object")
            continue
        kind = spec.get("type")
        if kind == "enum":
            values = spec.get("values")
            if not isinstance(values, list) or not values:
                add_check(checks, "domain." + name, "fail", "enum.values 必须是非空 list")
                continue
            domains[name] = {"type": "enum", "values": values, "unit": spec.get("unit")}
            add_check(checks, "domain." + name, "pass", "enum 已精确记录", values=values)
        elif kind == "range":
            low, high, step = (as_decimal(spec.get(k)) for k in ("min", "max", "step"))
            if low is None or high is None or step is None or step <= 0 or high < low:
                add_check(checks, "domain." + name, "fail", "range 需要有限数值且 min<=max、step>0")
                continue
            with localcontext() as context:
                context.prec = precision_for(low, high, step)
                span_ok = (high - low) % step == 0
            if not span_ok:
                add_check(checks, "domain." + name, "fail", "max-min 必须能被 step 整除；禁止静默截断网格",
                          min=low, max=high, step=step)
                continue
            domains[name] = {"type": "range", "min": low, "max": high, "step": step, "unit": spec.get("unit")}
            add_check(checks, "domain." + name, "pass", "十进制网格端点及步进精确有效",
                      min=low, max=high, step=step, unit=spec.get("unit"))
        else:
            add_check(checks, "domain." + name, "fail", "type 仅支持 range 或 enum")
    return domains


def collect_resources(contract):
    resources = []
    if not isinstance(contract, dict):
        return resources
    for key in ("reagents", "resources", "equipment"):
        raw = contract.get(key, [])
        if isinstance(raw, dict):
            raw = [dict(value, name=name) if isinstance(value, dict) else {"name": name, "price": value}
                   for name, value in raw.items()]
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    resources.append((key, item))
    return resources


def resource_price(resource):
    descriptors = (
        ("prospective_unit_price", "per_unit"), ("unit_price", "per_unit"),
        ("prospective_price", "per_unit"), ("price", "per_unit"),
        ("price_per_hour", "per_hour"), ("prospective_price_per_hour", "per_hour"),
        ("prospective_hourly_price", "per_hour"),
    )
    for key, basis in descriptors:
        if key in resource:
            value = resource[key]
            if isinstance(value, dict):
                value = value.get("amount", value.get("value"))
            return {"amount": as_decimal(value), "price_field": key, "price_basis": basis}
    return {"amount": None, "price_field": None, "price_basis": None}


def resource_identifiers(resource):
    return [str(resource[key]) for key in
            ("item", "name", "id", "reagent", "resource", "equipment", "equipment_id", "resource_id")
            if resource.get(key) is not None]


def resource_named(resource, item):
    if not isinstance(item, dict):
        return False
    candidate_ids = [str(item[key]) for key in ("item", "name", "id", "equipment_id", "resource_id")
                     if item.get(key) is not None]
    return bool(set(candidate_ids) & set(resource_identifiers(resource)))


def normalized_unit(value):
    if value is None:
        return None
    return str(value).strip().lower().replace(" ", "")


def unit_compatible(resource, item, price):
    """Audit units for one unique direct match, with explicit legacy inheritance.

    Missing candidate units may inherit only from this resource's selected price/unit
    fields.  The caller rejects zero or multiple matches before calling this function.
    """
    basis = price.get("price_basis")
    resource_q_unit = resource.get("billing_unit", resource.get("quantity_unit", resource.get("unit")))
    resource_p_unit = resource.get("price_unit", resource.get("unit_price_unit"))
    candidate_q_unit = item.get("quantity_unit", item.get("unit"))
    candidate_p_unit = item.get("unit_price_unit", item.get("price_unit"))
    context = {"resource_quantity_unit": resource_q_unit, "resource_price_unit": resource_p_unit,
               "candidate_quantity_unit": candidate_q_unit, "candidate_price_unit": candidate_p_unit,
               "price_basis": basis}
    hours = {"h", "hr", "hrs", "hour", "hours", "小时"}

    def inherit(kind, value, source, basis_only=False):
        record = context.setdefault("unit_inheritance", {
            "status": "inherited", "confirmation_required": True,
            "match_scope": "unique_direct_resource_match",
        })
        record[kind] = {"value": value, "source": source, "basis_only": basis_only}

    if basis == "per_hour":
        price_field = price.get("price_field") or "hourly_price_field"
        if item.get("price_basis") not in (None, "per_hour"):
            return "mismatch", "候选 price_basis 与资源 hourly price 冲突", context
        if resource_q_unit is not None and normalized_unit(resource_q_unit) not in hours:
            return "mismatch", "资源 price_per_hour 与资源 billing_unit 不一致", context
        if candidate_q_unit is None:
            inherited_q_unit = resource_q_unit if resource_q_unit is not None else "hour"
            context["effective_quantity_unit"] = inherited_q_unit
            inherit("quantity_unit", inherited_q_unit, "resource." + price_field)
        elif normalized_unit(candidate_q_unit) not in hours:
            return "mismatch", "设备 hourly price 需要候选 quantity_unit=hour；不能按试剂或 run 单价直接通过", context
        if candidate_p_unit is None:
            context["effective_price_unit"] = resource_p_unit
            if resource_p_unit is not None:
                inherit("price_unit", resource_p_unit, "resource.price_unit/unit_price_unit")
            else:
                # The exact hourly field supplies the billing basis, not an invented currency string.
                inherit("price_unit", None, "resource." + price_field, basis_only=True)
        elif resource_p_unit is not None and normalized_unit(resource_p_unit) != normalized_unit(candidate_p_unit):
            return "mismatch", "hourly price_unit 与候选 unit_price_unit 不一致", context
        elif resource_p_unit is None:
            normalized_p_unit = normalized_unit(candidate_p_unit)
            hourly_text = (normalized_p_unit in hours or "hour" in normalized_p_unit or "小时" in normalized_p_unit
                           or "/hr" in normalized_p_unit or "perhr" in normalized_p_unit
                           or normalized_p_unit.endswith("/h") or normalized_p_unit.endswith("perh"))
            if not hourly_text:
                return "mismatch", "候选 unit_price_unit 未表达 hourly 语境，不能与 hourly price 混用", context
        if "unit_inheritance" in context:
            return "pass", "hourly 单位由唯一直接匹配资源的显式字段继承；须人工确认", context
        return "pass", "hourly 设备价格与候选 hour 数量/价格单位兼容", context
    if normalized_unit(candidate_q_unit) in hours or item.get("price_basis") == "per_hour":
        return "mismatch", "标准 unit price 不能与候选 hourly 计费语境混用", context
    if resource_q_unit is not None:
        if candidate_q_unit is None:
            context["effective_quantity_unit"] = resource_q_unit
            inherit("quantity_unit", resource_q_unit, "resource.billing_unit/quantity_unit/unit")
        elif normalized_unit(resource_q_unit) != normalized_unit(candidate_q_unit):
            return "mismatch", "资源计费单位与候选 quantity_unit 不一致", context
    if resource_p_unit is not None:
        if candidate_p_unit is None:
            context["effective_price_unit"] = resource_p_unit
            inherit("price_unit", resource_p_unit, "resource.price_unit/unit_price_unit")
        elif normalized_unit(resource_p_unit) != normalized_unit(candidate_p_unit):
            return "mismatch", "资源 price_unit 与候选 unit_price_unit 不一致", context
    if "unit_inheritance" in context:
        return "pass", "标准 unit price 单位由唯一直接匹配资源字段继承；须人工确认", context
    return "pass", "标准 prospective/unit price 数值及已声明单位兼容", context


def resource_contract_audit(contract):
    output = []
    for category, resource in collect_resources(contract):
        price = resource_price(resource)
        output.append({
            "category": category, "identifiers": resource_identifiers(resource),
            "equipment_id": resource.get("equipment_id"), "resource_id": resource.get("resource_id"),
            "price": price, "quantity_unit": resource.get("billing_unit", resource.get("quantity_unit", resource.get("unit"))),
            "price_unit": resource.get("price_unit", resource.get("unit_price_unit")),
            "booking": resource.get("booking", resource.get("booking_confirmation")),
            "booking_confirmation_retained": "booking" in resource or "booking_confirmation" in resource,
            "interpretation": "prospective contract only; not a supplier quote or confirmed booking",
        })
    return output


def value_atom(atom, parameters):
    if not isinstance(atom, dict) or not isinstance(atom.get("parameter"), str) or atom.get("op") not in ("==", "!=", "<", "<=", ">", ">="):
        return None, "条件需要 parameter、value 和受支持 op"
    name = atom["parameter"]
    if name not in parameters:
        return None, "缺少参数 " + name
    left = parameters[name]
    right = atom.get("value")
    if isinstance(right, dict) and isinstance(right.get("parameter"), str):
        ref = right["parameter"]
        if ref not in parameters:
            return None, "缺少引用参数 " + ref
        right = parameters[ref]
    op = atom["op"]
    if op in ("==", "!="):
        result = enum_key(left) == enum_key(right)
        return (not result if op == "!=" else result), None
    ld, rd = as_decimal(left), as_decimal(right)
    if ld is None or rd is None:
        return None, "有序比较仅支持数值"
    return {"<": ld < rd, "<=": ld <= rd, ">": ld > rd, ">=": ld >= rd}[op], None


def eval_condition(condition, parameters):
    if not isinstance(condition, dict):
        return None, "condition 不是 object"
    if "all" in condition:
        values = [eval_condition(item, parameters) for item in condition.get("all", [])] if isinstance(condition.get("all"), list) else []
        if not values:
            return None, "all 为空或不是 list"
        if any(value is None for value, _ in values):
            return None, "all 子条件未知"
        return all(value for value, _ in values), None
    if "any" in condition:
        values = [eval_condition(item, parameters) for item in condition.get("any", [])] if isinstance(condition.get("any"), list) else []
        if not values:
            return None, "any 为空或不是 list"
        if any(value is None for value, _ in values):
            return None, "any 子条件未知"
        return any(value for value, _ in values), None
    if "not" in condition:
        value, error = eval_condition(condition["not"], parameters)
        return (None if value is None else not value), error
    return value_atom(condition, parameters)


def rule_violation(rule, parameters):
    if not isinstance(rule, dict):
        return None, "cross constraint 不是 object"
    kind = rule.get("type", "implication" if "if" in rule or "when" in rule else "require")
    if kind == "linear":
        raw_terms = rule.get("terms", {})
        if isinstance(raw_terms, list):
            raw_terms = {item.get("parameter"): item.get("coefficient") for item in raw_terms if isinstance(item, dict)}
        if not isinstance(raw_terms, dict) or not raw_terms:
            return None, "linear.terms 为空"
        total = Decimal(0)
        numeric_terms = []
        for name, coefficient in raw_terms.items():
            value, coeff = as_decimal(parameters.get(name)), as_decimal(coefficient)
            if value is None or coeff is None:
                return None, "linear 缺少数值参数或系数: " + str(name)
            numeric_terms.append((value, coeff))
        bound = as_decimal(rule.get("value"))
        with localcontext() as context:
            context.prec = precision_for(*(bound, *(v for pair in numeric_terms for v in pair)))
            for value, coeff in numeric_terms:
                total += value * coeff
            op = rule.get("op")
            if bound is None or op not in ("<", "<=", ">", ">=", "==", "!="):
                return None, "linear 需要数值 value 和合法 op"
            passed = {"<": total < bound, "<=": total <= bound, ">": total > bound,
                      ">=": total >= bound, "==": total == bound, "!=": total != bound}[op]
        return (None if passed else "线性约束冲突: " + decimal_text(total) + " " + op + " " + decimal_text(bound)), None
    if kind == "implication":
        condition = rule.get("if", rule.get("when"))
        consequence = rule.get("then", rule.get("requires"))
        value, error = eval_condition(condition, parameters)
        if error or value is None:
            return None, error or "前提未知"
        if not value:
            return None, None
        value, error = eval_condition(consequence, parameters)
        if error or value is None:
            return None, error or "后件未知"
        return (None if value else (rule.get("message") or "蕴含约束冲突")), None
    if kind in ("forbid", "require"):
        condition = rule.get("when", rule.get("condition", rule.get("if")))
        value, error = eval_condition(condition, parameters)
        if error or value is None:
            return None, error or "约束条件未知"
        violated = value if kind == "forbid" else not value
        return ((rule.get("message") or kind + " 约束冲突") if violated else None), None
    return None, "不支持的 cross constraint type: " + str(kind)


def gather_rules(case, spec):
    raw_rules = []
    contract = case.get("resource_contract", {})
    for container in (case, contract, spec):
        if isinstance(container, dict):
            value = container.get("cross_constraints", [])
            if isinstance(value, list):
                raw_rules.extend(value)
    constraints = case.get("constraints")
    if isinstance(constraints, list):
        raw_rules.extend(constraints)
    elif isinstance(constraints, dict) and isinstance(constraints.get("cross_constraints"), list):
        raw_rules.extend(constraints["cross_constraints"])
    rules, seen = [], set()
    for rule in raw_rules:
        key = enum_key(rule)
        if key not in seen:
            seen.add(key)
            rules.append(rule)
    return rules


def audit_plan(plan, plan_id, domains, contract, rules):
    checks, errors = [], []
    plan = plan if isinstance(plan, dict) else {}
    parameters = plan.get("parameters")
    if not isinstance(parameters, dict):
        parameters = {}
        add_check(checks, plan_id + ".parameters", "fail", "parameters 必须是 object")
    for name in sorted(set(domains) - set(parameters)):
        add_check(checks, plan_id + ".domain." + name, "fail", "缺少参数")
    for name in sorted(set(parameters) - set(domains)):
        add_check(checks, plan_id + ".domain." + name, "fail", "参数不在 parameter_domains 中")
    for name, domain in domains.items():
        if name not in parameters:
            continue
        value = parameters[name]
        if domain["type"] == "enum":
            passed = any(enum_key(value) == enum_key(allowed) for allowed in domain["values"])
            add_check(checks, plan_id + ".domain." + name, "pass" if passed else "fail",
                      "enum 精确匹配" if passed else "enum 越界", value=value)
        else:
            number = as_decimal(value)
            if number is None or number < domain["min"] or number > domain["max"]:
                add_check(checks, plan_id + ".domain." + name, "fail", "非有限数值或超出 range", value=value)
                continue
            with localcontext() as context:
                context.prec = precision_for(number, domain["min"], domain["max"], domain["step"])
                offset = number - domain["min"]
                grid = offset % domain["step"] == 0
                index = offset / domain["step"] if grid else None
            add_check(checks, plan_id + ".domain." + name, "pass" if grid else "fail",
                      "精确落在 Decimal 网格" if grid else "不在 min+k*step 网格", value=number,
                      grid_index=index, unit=domain.get("unit"))
    items = plan.get("cost_items")
    item_sum = Decimal(0)
    items_valid = isinstance(items, list)
    if not items_valid:
        items = []
        add_check(checks, plan_id + ".cost.items", "fail", "cost_items 必须是 list")
    resources = collect_resources(contract)
    currency = contract.get("currency") if isinstance(contract, dict) else None
    for index, item in enumerate(items):
        cid = plan_id + ".cost.item[" + str(index) + "]"
        if not isinstance(item, dict):
            add_check(checks, cid, "fail", "cost item 必须是 object")
            items_valid = False
            continue
        price, quantity, subtotal = (as_decimal(item.get(key)) for key in ("unit_price", "quantity", "subtotal"))
        if price is None or quantity is None or subtotal is None or min(price, quantity, subtotal) < 0:
            add_check(checks, cid, "fail", "unit_price、quantity、subtotal 必须为有限非负数")
            items_valid = False
            continue
        with localcontext() as context:
            context.prec = precision_for(price, quantity, subtotal, item_sum)
            expected = price * quantity
            item_sum += subtotal
        passed = expected == subtotal
        add_check(checks, cid + ".subtotal", "pass" if passed else "fail", "unit_price*quantity 精确相等" if passed else "subtotal 算术不符",
                  expected=expected, actual=subtotal, currency=currency, quantity_unit=item.get("quantity_unit"))
        items_valid = items_valid and passed
        if item.get("currency") is not None and currency is not None and item.get("currency") != currency:
            add_check(checks, cid + ".currency", "fail", "item currency 与 resource_contract 不一致")
            items_valid = False
        matches = [(category, resource) for category, resource in resources if resource_named(resource, item)]
        if not matches:
            add_check(checks, cid + ".prospective_price", "unknown",
                      "item/equipment_id/resource_id/name 均未匹配资源清单；仅审计内部算术")
        elif len(matches) > 1:
            add_check(checks, cid + ".prospective_price", "fail", "资源 ID/name 匹配有歧义，不能任选单价",
                      match_count=len(matches), identifiers=[resource_identifiers(resource) for _, resource in matches])
            items_valid = False
        else:
            category, resource = matches[0]
            descriptor = resource_price(resource)
            contracted = descriptor["amount"]
            context = {"resource_category": category, "resource_identifiers": resource_identifiers(resource),
                       "equipment_id": resource.get("equipment_id"), "resource_id": resource.get("resource_id"),
                       "price_field": descriptor["price_field"], "price_basis": descriptor["price_basis"]}
            if contracted is None:
                add_check(checks, cid + ".prospective_price", "unknown", "匹配资源没有可机读 prospective/unit/hourly price", **context)
            else:
                unit_status, unit_detail, unit_context = unit_compatible(resource, item, descriptor)
                same = contracted == price
                status = "pass" if same and unit_status == "pass" else "fail"
                inherited = "unit_inheritance" in unit_context
                detail = ("单价一致；单位由唯一直接匹配资源继承，须人工确认" if status == "pass" and inherited else
                          "单价与输入 prospective price 一致且单位兼容" if status == "pass" else
                          unit_detail if unit_status != "pass" else "单价偏离 prospective price")
                unit_status_out = unit_status if unit_status != "pass" else "inherited" if inherited else "compatible"
                detail_context = dict(context)
                detail_context.update(unit_context)
                add_check(checks, cid + ".prospective_price", status, detail, expected=contracted, actual=price,
                          unit_check=unit_status_out, **detail_context)
                items_valid = items_valid and status == "pass"
    total = as_decimal(plan.get("total_cost"))
    if total is None or total < 0:
        add_check(checks, plan_id + ".cost.total", "fail", "total_cost 必须为有限非负数")
        items_valid = False
    else:
        passed = items_valid and total == item_sum
        add_check(checks, plan_id + ".cost.total", "pass" if passed else "fail", "total_cost 等于各 subtotal 精确之和且资源核对无失败" if passed else "total_cost/资源单价/单位校验失败",
                  expected=item_sum, actual=total, currency=currency)
        items_valid = passed
    budget = as_decimal(contract.get("budget_cap")) if isinstance(contract, dict) else None
    if budget is None or total is None:
        add_check(checks, plan_id + ".budget", "fail", "budget_cap 或 total_cost 不可审计")
        budget_ok = False
    else:
        budget_ok = items_valid and total <= budget
        with localcontext() as context:
            context.prec = precision_for(budget, total)
            remaining = budget - total
        add_check(checks, plan_id + ".budget", "pass" if budget_ok else "fail", "预算内且成本算术有效" if budget_ok else "超预算或成本无效",
                  budget_cap=budget, remaining=remaining, currency=currency)
    days = as_decimal(plan.get("est_days"))
    deadline = as_decimal(contract.get("deadline_days")) if isinstance(contract, dict) else None
    if days is None or days < 0 or deadline is None:
        add_check(checks, plan_id + ".deadline", "fail", "est_days/deadline_days 必须有效且 est_days 非负")
        time_ok = False
    else:
        time_ok = days <= deadline
        with localcontext() as context:
            context.prec = precision_for(days, deadline)
            remaining_days = deadline - days
        add_check(checks, plan_id + ".deadline", "pass" if time_ok else "fail", "期限内" if time_ok else "超过期限",
                  est_days=days, deadline_days=deadline, remaining_days=remaining_days)
    breakdown = plan.get("time_breakdown", plan.get("time_items"))
    if breakdown is not None:
        breakdown_sum = Decimal(0)
        breakdown_ok = isinstance(breakdown, list)
        if not breakdown_ok:
            add_check(checks, plan_id + ".time_breakdown", "fail", "time_breakdown 必须是 list")
        else:
            for index, item in enumerate(breakdown):
                value = as_decimal(item.get("days")) if isinstance(item, dict) else None
                if value is None or value < 0:
                    breakdown_ok = False
                    add_check(checks, plan_id + ".time_breakdown[" + str(index) + "]", "fail", "days 必须为有限非负数")
                else:
                    with localcontext() as context:
                        context.prec = precision_for(breakdown_sum, value)
                        breakdown_sum += value
            same = breakdown_ok and days is not None and breakdown_sum == days
            add_check(checks, plan_id + ".time_breakdown", "pass" if same else "fail", "days 精确求和" if same else "time_breakdown 与 est_days 不符",
                      expected=breakdown_sum, actual=days)
            time_ok = time_ok and same
    cross_ok = True
    for index, rule in enumerate(rules):
        rule_id = str(rule.get("id", "rule-" + str(index + 1))) if isinstance(rule, dict) else "rule-" + str(index + 1)
        violation, error = rule_violation(rule, parameters)
        if error:
            add_check(checks, plan_id + ".constraint." + rule_id, "fail", error)
            cross_ok = False
        elif violation:
            add_check(checks, plan_id + ".constraint." + rule_id, "fail", violation)
            cross_ok = False
        else:
            add_check(checks, plan_id + ".constraint." + rule_id, "pass", "约束满足或蕴含前提不成立")
    feasible = budget_ok and time_ok and cross_ok and all(item["status"] != "fail" for item in checks)
    if not feasible:
        errors = [item["id"] + ": " + item["detail"] for item in checks if item["status"] == "fail"]
    return {"plan_id": plan_id, "candidate_id": plan.get("candidate_id", plan.get("id")),
            "version": plan.get("version"), "status": "feasible" if feasible else "rejected",
            "feasible": feasible, "parameters": parameters, "total_cost": total, "est_days": days,
            "currency": currency, "errors": errors, "checks": checks}


def unit_inheritance_confirmations(assessments):
    """Turn every inherited-unit pass into an explicit, unresolved confirmation item."""
    confirmations = []
    seen = set()
    for assessment in assessments:
        for check in assessment.get("checks", []):
            inheritance = check.get("unit_inheritance")
            if check.get("status") != "pass" or not isinstance(inheritance, dict) or inheritance.get("status") != "inherited":
                continue
            check_id = check.get("id")
            if check_id in seen:
                continue
            seen.add(check_id)
            confirmations.append({
                "item": "确认唯一直接资源匹配所继承的成本单位: " + str(check_id),
                "confirmation_type": "inherited_cost_units", "check_id": check_id,
                "plan_id": assessment.get("plan_id"), "resource_identifiers": check.get("resource_identifiers", []),
                "equipment_id": check.get("equipment_id"), "resource_id": check.get("resource_id"),
                "price_field": check.get("price_field"), "inherited_units": copy.deepcopy(inheritance),
                "status": "required", "confirmed_by_this_skill": False,
            })
    return confirmations


def provenance_audit(spec, inventory, work):
    claims_out, checks = [], []
    by_path = {record.get("source_path"): record for record in inventory}
    claims = spec.get("scientific_claims", [])
    if not isinstance(claims, list):
        add_check(checks, "claims.type", "fail", "scientific_claims 必须是 list")
        claims = []
    verified = 0
    seen_claim_ids = set()
    synthetic = spec.get("synthetic") is True
    for index, claim in enumerate(claims):
        cid = str(claim.get("id", "claim-" + str(index + 1))) if isinstance(claim, dict) else "claim-" + str(index + 1)
        if cid in seen_claim_ids:
            add_check(checks, "claim." + cid + ".unique", "fail", "claim id 重复，证据引用有歧义")
        seen_claim_ids.add(cid)
        result = {"id": cid, "claim": claim.get("claim") if isinstance(claim, dict) else None,
                  "declared_status": claim.get("status") if isinstance(claim, dict) else None, "evidence": []}
        if synthetic:
            result["synthetic"] = True
        if (not isinstance(claim, dict) or claim.get("status") not in ("supported", "hypothesis", "unknown")
                or not claim.get("claim") or not claim.get("id")):
            add_check(checks, "claim." + cid, "fail", "claim/id/status 无效")
            claims_out.append(result)
            continue
        evidence = claim.get("evidence", [])
        if claim["status"] == "supported" and (not isinstance(evidence, list) or not evidence):
            add_check(checks, "claim." + cid, "fail", "supported claim 必须有 evidence")
        if not isinstance(evidence, list):
            evidence = []
        for eindex, locator in enumerate(evidence):
            eid = cid + ".evidence[" + str(eindex) + "]"
            outcome = {"locator": locator, "verified": False}
            if not isinstance(locator, dict):
                add_check(checks, eid, "fail", "evidence locator 必须是 object")
                result["evidence"].append(outcome)
                continue
            rel = locator.get("source_path")
            record = by_path.get(rel)
            if record is None:
                add_check(checks, eid, "fail", "source_path 不在 bootstrap inventory 中", source_path=rel)
                result["evidence"].append(outcome)
                continue
            outcome["sha256"] = record.get("sha256")
            extraction = record.get("extraction_path")
            if record.get("status") != "extracted" or not extraction:
                add_check(checks, eid, "fail", "来源未成功提取", source_status=record.get("status"))
                result["evidence"].append(outcome)
                continue
            try:
                text = (work / extraction).read_text(encoding="utf-8")
            except OSError as exc:
                add_check(checks, eid, "fail", "提取文本不可读: " + str(exc))
                result["evidence"].append(outcome)
                continue
            quote = locator.get("quote")
            if not isinstance(quote, str) or not quote:
                add_check(checks, eid, "fail", "supported locator 必须含非空 exact quote")
                result["evidence"].append(outcome)
                continue
            page = locator.get("page")
            line = locator.get("line")
            scoped = text
            if page is not None:
                if isinstance(page, int) and not isinstance(page, bool) and page >= 1:
                    pages = text.split("\f")
                    if page <= len(pages):
                        scoped = pages[page - 1]
                    else:
                        add_check(checks, eid, "fail", "页码超过提取文本页数")
                        result["evidence"].append(outcome)
                        continue
                else:
                    add_check(checks, eid, "fail", "page 必须是 >=1 的整数")
                    result["evidence"].append(outcome)
                    continue
            found = quote in scoped
            if found and line is not None:
                if isinstance(line, int) and not isinstance(line, bool) and line >= 1:
                    lines = scoped.splitlines()
                    found = line <= len(lines) and quote in lines[line - 1]
                else:
                    found = False
            outcome["verified"] = found
            outcome["source_path"] = rel
            add_check(checks, eid, "pass" if found else "fail", "exact quote 与页/行定位通过" if found else "exact quote 与页/行定位不符",
                      source_path=rel, page=page, line=line)
            result["evidence"].append(outcome)
        if claim["status"] == "supported" and result["evidence"] and all(e["verified"] for e in result["evidence"]):
            verified += 1
            result["audit_status"] = "verified"
        else:
            result["audit_status"] = claim["status"]
        claims_out.append(result)
    if verified == 0:
        add_check(checks, "claims.verified_minimum", "fail", "至少一条 scientific claim 必须有已核验定位；无证据时应标 unknown")
    else:
        add_check(checks, "claims.verified_minimum", "pass", "已核验 supported claims: " + str(verified))
    return claims_out, checks, verified


def metric_identity(metric, index):
    if isinstance(metric, dict):
        value = metric.get("metric_id", metric.get("name"))
        if value is not None:
            return str(value)
    return "metric-" + str(index + 1)


def completeness_audit(spec):
    checks = []
    object_sections = {"search_strategy", "revised_plan"}
    for section in SECTIONS:
        value = spec.get(section)
        expected = dict if section in object_sections else list
        populated = isinstance(value, expected) and bool(value)
        add_check(checks, "section." + section, "pass" if populated else "fail",
                  "已填写" if populated else "为空、缺失或类型错误（应为 " + expected.__name__ + "）")
    metrics = spec.get("response_metrics", [])
    seen = set()
    if isinstance(metrics, list):
        for index, metric in enumerate(metrics):
            mid = metric_identity(metric, index)
            if not isinstance(metric, dict) or any(not metric.get(key) for key in ("name", "unit", "method", "acceptance")):
                add_check(checks, "response_metrics[" + str(index) + "]", "fail", "unit、method、acceptance、name 均必填")
            if mid in seen:
                add_check(checks, "response_metrics[" + str(index) + "].identity", "fail", "metric_id/name 解析 ID 重复")
            seen.add(mid)
    revised = spec.get("revised_plan", {})
    if isinstance(revised, dict):
        for key in ("base_candidate_id", "version", "rationale"):
            if not revised.get(key):
                add_check(checks, "revised_plan." + key, "fail", "修订版本、来源候选与理由必须显式记录")
        if not isinstance(revised.get("basis_claim_ids"), list) or not revised.get("basis_claim_ids"):
            add_check(checks, "revised_plan.basis_claim_ids", "fail", "修订方案需引用至少一个 claim id；无证据时另述 unknown 并给确认项")
    return checks


def protocol_quality_audit(spec):
    """Require an executable experimental protocol, not merely an audit narrative.

    Explicit unknown/pending values are allowed; empty fields and audit-only step types are not.
    This is a structural readiness audit, never a scientific or safety approval.
    """
    checks = []
    categories = {}

    def mark(category, check_id, status, detail):
        add_check(checks, check_id, status, detail, protocol_category=category)
        record = categories.setdefault(category, {"status": "passed", "check_ids": []})
        record["check_ids"].append(check_id)
        if status == "fail":
            record["status"] = "failed"

    def fields(category, section, required, item_type="object"):
        values = spec.get(section)
        if not isinstance(values, list) or not values:
            mark(category, "protocol." + section, "fail", section + " 必须是非空 list，且填写实验方案内容")
            return
        for index, item in enumerate(values):
            if item_type == "object" and not isinstance(item, dict):
                mark(category, "protocol." + section + "[" + str(index) + "]", "fail", "条目必须是 object")
                continue
            for key in required:
                value = item.get(key)
                missing = value is None or (isinstance(value, str) and not value.strip()) or (isinstance(value, (list, dict)) and not value)
                check_id = "protocol." + section + "[" + str(index) + "]." + key
                if missing:
                    mark(category, check_id, "fail",
                         "实验方案字段 " + key + " 必填；未知时显式写 unknown/待确认，不得留空")
                else:
                    mark(category, check_id, "pass", "字段已显式填写；语义与科学有效性仍由来源和专家复核")

    fields("hypotheses_variables", "hypotheses", ("statement", "falsification"))
    fields("hypotheses_variables", "variables", ("role", "names"))
    fields("controls", "controls", ("control_type", "purpose", "procedure", "readout"))
    fields("execution_steps", "steps", ("step_kind", "order", "action", "purpose", "resources", "duration", "record"))
    steps = spec.get("steps", [])
    if isinstance(steps, list):
        for index, step in enumerate(steps):
            if isinstance(step, dict) and step.get("step_kind") != "experimental_operation":
                mark("execution_steps", "protocol.steps[" + str(index) + "].step_kind", "fail",
                     "steps 只写实际实验操作；审计/Pareto/搜索过程放入 planning，step_kind 必须为 experimental_operation")
            elif isinstance(step, dict):
                mark("execution_steps", "protocol.steps[" + str(index) + "].experimental_operation", "pass",
                     "该步骤声明为实际实验操作；审计与搜索过程不在 steps 中")
    fields("response_metrics", "response_metrics", ("name", "unit", "method", "acceptance", "record", "qc"))
    fields("resources_time", "resources", ("name", "specification", "availability_status"))
    fields("resources_time", "time_breakdown", ("activity", "days"))
    fields("risks_exceptions", "risks", ("risk", "trigger", "mitigation", "residual_uncertainty"))
    fields("risks_exceptions", "exceptions", ("trigger", "action"))
    fields("confirmations", "expert_confirmations", ("category", "item", "owner", "status"))
    required_confirmations = {"safety", "ethics", "equipment_availability", "expert"}
    supplied_confirmations = {item.get("category") for item in spec.get("expert_confirmations", [])
                              if isinstance(item, dict) and isinstance(item.get("category"), str)} if isinstance(spec.get("expert_confirmations"), list) else set()
    missing_confirmations = sorted(required_confirmations - supplied_confirmations)
    if missing_confirmations:
        mark("confirmations", "protocol.expert_confirmations.categories", "fail",
             "缺少确认类别: " + ", ".join(missing_confirmations))
    else:
        mark("confirmations", "protocol.expert_confirmations.categories", "pass",
             "safety/ethics/equipment_availability/expert 四类确认均已登记")
    for category in ("hypotheses_variables", "controls", "execution_steps", "response_metrics",
                     "resources_time", "risks_exceptions", "confirmations"):
        categories.setdefault(category, {"status": "passed", "check_ids": []})
    confirmations = spec.get("expert_confirmations", [])
    open_items = [item for item in confirmations if isinstance(item, dict)
                  and item.get("status") not in ("confirmed", "not_applicable")] if isinstance(confirmations, list) else []
    summary = {
        "status": "passed" if not any(check["status"] == "fail" for check in checks) else "failed",
        "categories": categories,
        "execution_readiness": "conditional_confirmations_open" if open_items else "review_documented_confirmations",
        "open_confirmation_count": len(open_items),
        "scope": "structural experimental-protocol quality only; not scientific validation, safety approval or measured performance",
    }
    return summary, checks


def final_decision_audit(spec, assessments, tradeoff, final_required):
    """Separate candidate audit from the agent's explicit post-audit recommendation."""
    if not final_required:
        return {"stage": "candidate_audit", "final_decision_required": False,
                "note": "run verify --final after the agent reviews the generated audit artifacts"}, []
    checks = []
    decision = spec.get("final_decision")
    if not isinstance(decision, dict):
        add_check(checks, "final_decision", "fail",
                  "--final 要求 final_decision object；先运行首次 verify，再由 agent 复核并写入唯一推荐")
        return {"stage": "final_protocol", "final_decision_required": True, "status": "failed"}, checks
    for key in ("decision_status", "selected_candidate_id", "compared_candidate_ids", "evidence_reviewed", "rationale"):
        value = decision.get(key)
        if value is None or (isinstance(value, str) and not value.strip()) or (isinstance(value, list) and not value):
            add_check(checks, "final_decision." + key, "fail", "最终决策字段必填且非空")
    if decision.get("decision_status") != "final_after_first_audit":
        add_check(checks, "final_decision.decision_status", "fail",
                  "必须为 final_after_first_audit，表示 agent 已阅读首次审计产物")
    revised = spec.get("revised_plan", {})
    revised_id = candidate_identity(revised) if isinstance(revised, dict) else None
    selected = decision.get("selected_candidate_id")
    if selected != revised_id:
        add_check(checks, "final_decision.selected_candidate_id", "fail",
                  "唯一主推荐必须与 revised_plan candidate_id 一致: " + str(revised_id))
    compared = decision.get("compared_candidate_ids")
    expected = [assessment.get("candidate_id") for assessment in assessments]
    compared_ok = isinstance(compared, list) and all(isinstance(value, str) for value in compared)
    if not compared_ok or len(compared) != len(expected) or set(compared) != set(expected):
        add_check(checks, "final_decision.compared_candidate_ids", "fail",
                  "必须无遗漏、无重复地列出全部原候选和修订候选: " + ", ".join(str(value) for value in expected))
    reviewed = decision.get("evidence_reviewed")
    required_artifacts = {"validation.json", "response_tradeoff.json", "search_trace.json"}
    reviewed_ok = isinstance(reviewed, list) and all(isinstance(value, str) for value in reviewed)
    if not reviewed_ok or not required_artifacts <= set(reviewed):
        add_check(checks, "final_decision.evidence_reviewed", "fail",
                  "必须登记首次 audit 的 validation.json、response_tradeoff.json、search_trace.json")
    best = tradeoff.get("best_supplied_evaluation") or {}
    best_id = best.get("candidate_id")
    if best_id and selected != best_id and not str(decision.get("best_supplied_deviation_rationale", "")).strip():
        add_check(checks, "final_decision.best_supplied_deviation_rationale", "fail",
                  "主推荐不同于 supplied best 时，必须给出可审计的偏离理由")
    summary = {"stage": "final_protocol", "final_decision_required": True,
               "status": "passed" if not any(check["status"] == "fail" for check in checks) else "failed",
               "selected_candidate_id": selected, "best_supplied_candidate_id": best_id,
               "scope": "primary experimental recommendation; next points and supplied-best metadata are supporting evidence only"}
    return summary, checks


def response_audit(spec, assessments, claim_ledger):
    """Validate supplied responses and compute deterministic Pareto/min-max utility."""
    checks = []
    metrics_raw = spec.get("response_metrics", [])
    metrics_raw = metrics_raw if isinstance(metrics_raw, list) else []
    raw_responses = spec.get("candidate_responses", {})
    if raw_responses is None:
        raw_responses = {}
    if not isinstance(raw_responses, dict):
        add_check(checks, "candidate_responses.type", "fail", "candidate_responses 必须是 keyed object")
        raw_responses = {}
    ranking = spec.get("response_ranking", {})
    if not isinstance(ranking, dict):
        add_check(checks, "response_ranking.type", "fail", "response_ranking 必须是 object")
        ranking = {}
    weights_raw = ranking.get("weights", {})
    ranking_active = bool(raw_responses) or ranking.get("requested") is True or bool(weights_raw)
    verified_ids = {claim["id"] for claim in claim_ledger if claim.get("audit_status") == "verified"}
    synthetic = spec.get("synthetic") is True
    metrics = []
    for index, metric in enumerate(metrics_raw):
        mid = metric_identity(metric, index)
        record = {"metric_id": mid, "name": metric.get("name") if isinstance(metric, dict) else None,
                  "unit": metric.get("unit") if isinstance(metric, dict) else None,
                  "method": metric.get("method") if isinstance(metric, dict) else None,
                  "acceptance": metric.get("acceptance") if isinstance(metric, dict) else None,
                  "direction": metric.get("direction") if isinstance(metric, dict) else None,
                  "target": metric.get("target") if isinstance(metric, dict) else None,
                  "acceptable_tolerance": metric.get("acceptable_tolerance") if isinstance(metric, dict) else None,
                  "dominance_tolerance": metric.get("dominance_tolerance") if isinstance(metric, dict) else None}
        if ranking_active:
            direction = record["direction"]
            target = as_decimal(record["target"])
            acceptable = as_decimal(record["acceptable_tolerance"])
            dominance = as_decimal(record["dominance_tolerance"])
            if direction not in ("maximize", "minimize"):
                add_check(checks, "response_metric." + mid + ".direction", "fail", "请求排序时 direction 必须显式为 maximize/minimize；不得推断")
            if target is None:
                add_check(checks, "response_metric." + mid + ".target", "fail", "请求排序时 target 必须显式提供；不得推断")
            if acceptable is None or acceptable < 0:
                add_check(checks, "response_metric." + mid + ".acceptable_tolerance", "fail", "acceptable_tolerance 必须为有限非负数")
            if dominance is None or dominance < 0:
                add_check(checks, "response_metric." + mid + ".dominance_tolerance", "fail", "请求排序时 dominance_tolerance 必须为有限非负数")
            record.update(target_decimal=target, acceptable_decimal=acceptable, dominance_decimal=dominance)
        metrics.append(record)
    metric_ids = [m["metric_id"] for m in metrics]
    alias_map = {}
    ambiguous_aliases = set()
    for assessment in assessments:
        cid = assessment.get("candidate_id") or assessment.get("plan_id")
        source = assessment.get("_source_plan", {})
        aliases = candidate_aliases(source)
        aliases.extend([str(cid), str(assessment.get("plan_id"))])
        if assessment.get("plan_id") == "revised_plan":
            aliases.append("revised_plan")
        for alias in dict.fromkeys(alias for alias in aliases if alias and alias != "None"):
            if alias in alias_map and alias_map[alias] != cid:
                ambiguous_aliases.add(alias)
            else:
                alias_map[alias] = cid
    resolved_responses = {}
    for key, values in raw_responses.items():
        if key in ambiguous_aliases or key not in alias_map:
            add_check(checks, "candidate_responses." + str(key), "fail", "response key 未知或有候选/version alias 歧义")
            continue
        cid = alias_map[key]
        if cid in resolved_responses:
            add_check(checks, "candidate_responses." + str(key), "fail", "同一 resolved candidate_id 有重复 response entry")
            continue
        resolved_responses[cid] = (key, values)
    evaluations = []
    for assessment in assessments:
        cid = assessment.get("candidate_id") or assessment.get("plan_id")
        supplied_key, values = resolved_responses.get(cid, (None, {}))
        record = {"candidate_id": cid, "plan_id": assessment.get("plan_id"), "version": assessment.get("version"),
                  "feasible": bool(assessment.get("feasible")), "rejection_reasons": assessment.get("errors", []),
                  "total_cost": assessment.get("total_cost"), "est_days": assessment.get("est_days"),
                  "response_entry_key": supplied_key, "responses": {}, "basis_summary": {},
                  "response_complete": False, "ranking_status": "not_requested"}
        if not isinstance(values, dict):
            add_check(checks, "response." + cid, "fail", "候选 response entry 必须是 metric-keyed object")
            values = {}
        for extra in sorted(set(values) - set(metric_ids)):
            add_check(checks, "response." + cid + "." + str(extra), "fail", "response metric key 不在 response_metrics 中")
        complete = ranking_active
        basis_counts = {}
        for metric in metrics:
            mid = metric["metric_id"]
            entry = values.get(mid)
            value_record = {"status": "missing", "value": None, "unit": metric["unit"], "basis": "unmeasured",
                            "rationale": "未提供 response entry；不插补", "basis_claim_ids": []}
            if entry is None:
                complete = False
                if ranking_active:
                    add_check(checks, "response." + cid + "." + mid + ".missing", "fail", "缺少 response；该候选保持 unranked，不插补")
            elif not isinstance(entry, dict) or any(key not in entry for key in ("value", "unit", "basis", "rationale", "basis_claim_ids")):
                complete = False
                add_check(checks, "response." + cid + "." + mid + ".schema", "fail", "response 必须含 value/unit/basis/rationale/basis_claim_ids")
            else:
                value = as_decimal(entry.get("value"))
                basis = entry.get("basis")
                claims = entry.get("basis_claim_ids")
                value_record = dict(entry)
                value_record["value"] = value
                basis_counts[basis] = basis_counts.get(basis, 0) + 1
                if entry.get("unit") != metric["unit"]:
                    complete = False
                    add_check(checks, "response." + cid + "." + mid + ".unit", "fail", "response unit 必须与 response_metrics.unit 完全一致",
                              expected=metric["unit"], actual=entry.get("unit"))
                if basis not in RESPONSE_BASES:
                    complete = False
                    add_check(checks, "response." + cid + "." + mid + ".basis", "fail", "未知 response basis")
                if basis == "unmeasured":
                    if entry.get("value") is not None:
                        complete = False
                        add_check(checks, "response." + cid + "." + mid + ".unmeasured", "fail", "unmeasured.value 必须为 null")
                    value_record["status"] = "unmeasured"
                    complete = False
                else:
                    if value is None:
                        complete = False
                        add_check(checks, "response." + cid + "." + mid + ".value", "fail", "response value 必须为有限数值，缺测只能用 unmeasured/null")
                    else:
                        value_record["status"] = "numeric_supplied"
                if basis == "source_reported":
                    if not isinstance(claims, list) or not claims or any(ref not in verified_ids for ref in claims):
                        complete = False
                        add_check(checks, "response." + cid + "." + mid + ".basis_claim_ids", "fail",
                                  "source_reported 必须全部引用已核验 supported claim IDs")
                elif basis == "prospective_assumption":
                    if not isinstance(entry.get("rationale"), str) or not entry.get("rationale").strip():
                        complete = False
                        add_check(checks, "response." + cid + "." + mid + ".rationale", "fail", "prospective_assumption 必须给 rationale")
                elif basis == "synthetic_example":
                    if not synthetic or not spec.get("_case_synthetic"):
                        complete = False
                        add_check(checks, "response." + cid + "." + mid + ".synthetic", "fail",
                                  "synthetic_example 仅在 case.synthetic=true 且 spec.synthetic=true 时允许")
                if value is not None and metric.get("target_decimal") is not None and metric.get("acceptable_decimal") is not None:
                    target, tol = metric["target_decimal"], metric["acceptable_decimal"]
                    value_f, target_f, tol_f = Fraction(value), Fraction(target), Fraction(tol)
                    meets = value_f >= target_f - tol_f if metric.get("direction") == "maximize" else value_f <= target_f + tol_f
                    value_record["target_acceptance"] = "within_target_tolerance" if meets else "outside_target_tolerance"
            record["responses"][mid] = value_record
        record["basis_summary"] = basis_counts
        record["response_complete"] = complete
        if ranking_active:
            if not assessment.get("feasible"):
                record["ranking_status"] = "excluded_infeasible"
            elif not complete:
                record["ranking_status"] = "unranked_incomplete_or_invalid_response"
            else:
                record["ranking_status"] = "eligible"
        evaluations.append(record)
    eligible = [record for record in evaluations if ranking_active and record["ranking_status"] == "eligible"]
    cost_tol = as_decimal(ranking.get("cost_dominance_tolerance", "0"))
    time_tol = as_decimal(ranking.get("time_dominance_tolerance", "0"))
    if ranking_active and (cost_tol is None or cost_tol < 0 or time_tol is None or time_tol < 0):
        add_check(checks, "response_ranking.dominance_tolerances", "fail", "cost/time dominance tolerance 必须为有限非负数")
        cost_tol = time_tol = Decimal(0)
    tolerances = {m["metric_id"]: m.get("dominance_decimal") for m in metrics}
    tolerances.update(total_cost=cost_tol or Decimal(0), est_days=time_tol or Decimal(0))

    def objective_value(record, objective):
        if objective == "total_cost" or objective == "est_days":
            return as_decimal(record[objective]), "minimize"
        metric = next(m for m in metrics if m["metric_id"] == objective)
        return as_decimal(record["responses"][objective].get("value")), metric["direction"]

    objectives = metric_ids + ["total_cost", "est_days"]
    dominators = {record["candidate_id"]: [] for record in eligible}
    dominates = {record["candidate_id"]: [] for record in eligible}
    for left in eligible:
        for right in eligible:
            if left is right:
                continue
            all_weak, any_strict = True, False
            for objective in objectives:
                lval, direction = objective_value(left, objective)
                rval, _ = objective_value(right, objective)
                if direction == "maximize":
                    lval, rval = -lval, -rval
                tolerance = tolerances[objective]
                lval_f, rval_f, tolerance_f = Fraction(lval), Fraction(rval), Fraction(tolerance)
                if lval_f > rval_f + tolerance_f:
                    all_weak = False
                    break
                if lval_f < rval_f - tolerance_f:
                    any_strict = True
            if all_weak and any_strict:
                dominators[right["candidate_id"]].append(left["candidate_id"])
                dominates[left["candidate_id"]].append(right["candidate_id"])
    for mapping in (dominators, dominates):
        for key in mapping:
            mapping[key] = sorted(mapping[key])
    remaining = sorted(record["candidate_id"] for record in eligible)
    layers = []
    while remaining:
        layer = [cid for cid in remaining if not any(d in remaining for d in dominators[cid])]
        if not layer:
            add_check(checks, "pareto.cycle", "fail", "Pareto layer 无法确定")
            break
        layers.append(layer)
        remaining = [cid for cid in remaining if cid not in layer]
    layer_by_id = {cid: index + 1 for index, layer in enumerate(layers) for cid in layer}
    for record in evaluations:
        record["pareto_layer"] = layer_by_id.get(record["candidate_id"])
        record["dominators"] = dominators.get(record["candidate_id"], [])
        record["dominates"] = dominates.get(record["candidate_id"], [])
        record["utility"] = None
        record["regret_to_best_supplied_utility"] = None

    utility = {"status": "not_requested", "normalization": "exact_min_max_rational_from_Decimal_inputs",
               "regret_definition": "max_supplied_utility - candidate_utility", "raw_weights": {},
               "normalized_weights": {}, "ranges": {}, "scope": "provided feasible response-complete values only; not a scientific/global optimum"}
    invalid_weights = False
    raw_weights = {}
    if weights_raw:
        if not isinstance(weights_raw, dict):
            add_check(checks, "response_ranking.weights", "fail", "weights 必须是 object")
            invalid_weights = True
        else:
            for objective in objectives:
                key = "cost_weight" if objective == "total_cost" else "time_weight" if objective == "est_days" else objective
                value = as_decimal(weights_raw.get(key))
                if value is None or value < 0:
                    add_check(checks, "response_ranking.weights." + key, "fail", "每个 response/cost/time 权重必须为有限非负数")
                    invalid_weights = True
                else:
                    raw_weights[objective] = value
            extras = set(weights_raw) - set(metric_ids) - {"cost_weight", "time_weight"}
            if extras:
                add_check(checks, "response_ranking.weights.extras", "fail", "weights 含未知键", keys=sorted(extras))
                invalid_weights = True
    if weights_raw and not invalid_weights and raw_weights and eligible:
        weight_fractions = {key: Fraction(value) for key, value in raw_weights.items()}
        weight_sum = sum(weight_fractions.values(), Fraction(0))
        if weight_sum <= 0:
            add_check(checks, "response_ranking.weights.sum", "fail", "权重总和必须 >0")
        else:
            normalized_weights = {key: value / weight_sum for key, value in weight_fractions.items()}
            ranges, normalized_components = {}, {}
            for objective in objectives:
                values, direction = [], "minimize"
                for record in eligible:
                    value, direction = objective_value(record, objective)
                    values.append(value)
                low, high = min(values), max(values)
                span = Fraction(high) - Fraction(low)
                ranges[objective] = {"min": low, "max": high, "span": fraction_text(span), "direction": direction,
                                     "all_equal_policy": "normalized_utility_1"}
                for record in eligible:
                    value, _ = objective_value(record, objective)
                    if span == 0:
                        component = Fraction(1)
                    elif direction == "maximize":
                        component = (Fraction(value) - Fraction(low)) / span
                    else:
                        component = (Fraction(high) - Fraction(value)) / span
                    normalized_components.setdefault(record["candidate_id"], {})[objective] = component
            scores = {}
            for record in eligible:
                cid = record["candidate_id"]
                components = normalized_components[cid]
                score = sum((normalized_weights[obj] * components[obj] for obj in objectives), Fraction(0))
                scores[cid] = score
                record["normalized_components"] = {obj: fraction_text(components[obj]) for obj in objectives}
                record["weighted_components"] = {obj: fraction_text(normalized_weights[obj] * components[obj]) for obj in objectives}
                record["utility"] = fraction_text(score)
            best_score = max(scores.values())
            for record in eligible:
                record["regret_to_best_supplied_utility"] = fraction_text(best_score - scores[record["candidate_id"]])
            utility = {"status": "computed", "normalization": "exact_min_max_rational_from_Decimal_inputs",
                       "regret_definition": "max_supplied_utility - candidate_utility",
                       "raw_weights": raw_weights,
                       "normalized_weights": {key: fraction_text(value) for key, value in normalized_weights.items()},
                       "ranges": ranges, "utility_by_candidate": {key: fraction_text(value) for key, value in scores.items()},
                       "regret_by_candidate": {key: fraction_text(best_score - value) for key, value in scores.items()},
                       "min_regret": "0", "max_regret": fraction_text(max(best_score - value for value in scores.values())),
                       "all_equal_range_policy": "normalized utility = 1", "minimum_utility": fraction_text(min(scores.values())),
                       "maximum_utility": fraction_text(best_score),
                       "scope": "provided feasible response-complete values only; not a scientific/global optimum"}
    elif weights_raw:
        utility["status"] = "not_computed_invalid_weights_or_no_eligible_candidates"
    best = {"status": "unavailable", "reason": "没有 response-complete 可行候选，未插补响应或生成优胜者"}
    utility_eligible = [record for record in eligible if record["utility"] is not None]
    if utility_eligible:
        chosen = sorted(utility_eligible, key=lambda rec: (-Fraction(rec["utility"]), rec["candidate_id"]))[0]
        best = {"status": "computed", "candidate_id": chosen["candidate_id"],
                "selection_basis": "maximum supplied-weight min-max utility; canonical candidate_id tie break",
                "utility": chosen["utility"], "regret_to_best_supplied_utility": chosen["regret_to_best_supplied_utility"],
                "pareto_layer": chosen["pareto_layer"],
                "scope": "best supplied evaluation only; excludes infeasible/incomplete responses; no global/scientific optimum claim"}
    elif layers:
        chosen = sorted(layers[0])[0]
        best = {"status": "computed_without_utility", "candidate_id": chosen,
                "selection_basis": "canonical candidate_id within first Pareto layer; no weights supplied",
                "pareto_layer": 1, "scope": "supplied evidence only; no global/scientific optimum claim"}
    complete_failures = any(check["status"] == "fail" for check in checks)
    if not ranking_active:
        status = "not_requested"
    elif not eligible or any(record["ranking_status"] == "unranked_incomplete_or_invalid_response" for record in evaluations):
        status = "partially_ranked" if eligible else "unranked"
    else:
        status = "ranked_with_infeasible_exclusions" if any(not record["feasible"] for record in evaluations) else "ranked"
    basis_summary = {
        "source_reported": "verified source-reported values; in a synthetic case these are fixture values, not physical measurements",
        "prospective_assumption": "agent-declared prospective scenario assumptions; not measured future responses",
        "unmeasured": "null and excluded from ranking", "synthetic_example": "overt synthetic scenario only",
    }
    tradeoff = {
        "status": status, "ranking_requested": ranking_active, "ranking_status": "unranked" if not eligible else "ranked_for_eligible_only",
        "candidate_production_process": {
            "input_candidates": "all input candidate_plans audited in input order",
            "revision": "revised_plan retained as agent-authored; computed selection never overwrites candidate identity",
            "response_keys": "resolved candidate_id plus unique candidate/version aliases",
            "ranking_population": "feasible AND response-complete only",
        },
        "metrics": metrics, "explicit_tolerances": tolerances,
        "all_evaluations": evaluations, "pareto": {"layers": layers, "dominators": dominators,
        "dominates": dominates, "rule": "all direction-adjusted objectives weakly better within tolerance and at least one strictly better beyond tolerance",
        "objective_order": objectives},
        "utility": utility, "best_supplied_evaluation": best, "basis_interpretation": basis_summary,
        "validation_failure_present": complete_failures,
        "scope": "deterministic audit of supplied evidence/scenario values plus exact cost/time; not prediction, measurement, or global/scientific optimization",
    }
    if synthetic:
        tradeoff.update(synthetic=True, warning="SYNTHETIC；source_reported 数值是合成 fixture，不是实测或未来响应承诺。")
    return tradeoff, checks


def domain_values(domain):
    if domain["type"] == "enum":
        return list(domain["values"])
    low, high, step = domain["min"], domain["max"], domain["step"]
    with localcontext() as context:
        context.prec = precision_for(low, high, step)
        count = int((high - low) / step) + 1
        return [low + step * index for index in range(count)]


def parameter_coordinate(value, domain):
    if domain["type"] == "enum":
        index = next((i for i, allowed in enumerate(domain["values"]) if enum_key(value) == enum_key(allowed)), None)
        if index is None:
            return None
        return Fraction(index, max(1, len(domain["values"]) - 1))
    number = as_decimal(value)
    if number is None:
        return None
    span = Fraction(domain["max"]) - Fraction(domain["min"])
    if span == 0:
        return Fraction(0)
    return (Fraction(number) - Fraction(domain["min"])) / span


def parameter_distance(left, right, domains, names):
    total = Fraction(0)
    for name in names:
        lc = parameter_coordinate(left.get(name), domains[name])
        rc = parameter_coordinate(right.get(name), domains[name])
        if lc is None or rc is None:
            return None
        total += abs(lc - rc)
    return total / max(1, len(names))


def canonical_parameters(parameters):
    return enum_key(parameters)


def bounded_next_search(spec, case, domains, rules, assessments, revised_assessment):
    """Bounded maximin geometry search; no response model and no hidden auto-revision."""
    checks = []
    inherited_confirmations = []
    strategy = spec.get("search_strategy", {})
    strategy = strategy if isinstance(strategy, dict) else {}
    synthetic = spec.get("synthetic") is True
    names = sorted(domains)
    cap_raw = strategy.get("max_enumeration", 512)
    cap = cap_raw if isinstance(cap_raw, int) and not isinstance(cap_raw, bool) else 0
    if cap < 1 or cap > 512:
        add_check(checks, "search.max_enumeration", "fail", "max_enumeration 必须为 1..512 的整数")
        cap = 1
    count_raw = strategy.get("proposal_count", 1)
    proposal_count = count_raw if isinstance(count_raw, int) and not isinstance(count_raw, bool) else 0
    if proposal_count < 1 or proposal_count > 16:
        add_check(checks, "search.proposal_count", "fail", "proposal_count 必须为 1..16 的整数")
        proposal_count = 1
    anchors = []
    for assessment in assessments:
        if assessment.get("parameters"):
            anchors.append({"candidate_id": assessment.get("candidate_id") or assessment.get("plan_id"),
                            "parameters": assessment["parameters"], "role": "revised_plan" if assessment.get("plan_id") == "revised_plan" else "supplied_candidate"})
    observations = strategy.get("observations", [])
    observations_out = []
    observed_cost = Decimal(0)
    observed_days = Decimal(0)
    contract = case.get("resource_contract", {})
    if not isinstance(observations, list):
        add_check(checks, "search.observations", "fail", "observations 必须为 list")
        observations = []
    for index, observation in enumerate(observations):
        oid = str(observation.get("observation_id", "observation-" + str(index + 1))) if isinstance(observation, dict) else "observation-" + str(index + 1)
        required = ("observation_id", "parameters", "cost_items", "total_cost", "est_days", "round_type", "record_status")
        valid_schema = isinstance(observation, dict) and all(key in observation for key in required)
        if not valid_schema or observation.get("round_type") != "planned_round_observation" or observation.get("record_status") != "agent_supplied":
            add_check(checks, "search.observation." + oid, "fail", "observation 必须显式记录 planned_round_observation/agent_supplied 及完整成本时间")
            continue
        assessed = audit_plan(observation, "observation." + oid, domains, contract, rules)
        inherited_confirmations.extend(unit_inheritance_confirmations([assessed]))
        observations_out.append({"observation_id": oid, "feasible": assessed["feasible"],
                                 "total_cost": assessed.get("total_cost"), "est_days": assessed.get("est_days"),
                                 "errors": assessed.get("errors", []), "physical_execution_by_skill": False})
        if not assessed["feasible"]:
            add_check(checks, "search.observation." + oid + ".feasibility", "fail", "planned observation 未通过 domain/cost/deadline/cross 审计")
            continue
        anchors.append({"candidate_id": oid, "parameters": observation["parameters"], "role": "agent_supplied_planned_round"})
        observed_cost = exact_decimal_sum((observed_cost, assessed["total_cost"]))
        observed_days = exact_decimal_sum((observed_days, assessed["est_days"]))
    # Do not materialize a product pool: a tiny cap must remain bounded even on huge ranges.
    counts = []
    for name in names:
        domain = domains[name]
        if domain["type"] == "enum":
            count = len(domain["values"])
        else:
            with localcontext() as context:
                context.prec = precision_for(domain["min"], domain["max"], domain["step"])
                count = int((domain["max"] - domain["min"]) / domain["step"]) + 1
        counts.append(count)
    total = 1
    for count in counts:
        total *= count
    examined = min(total, cap)
    complete_enumeration = examined == total

    def axis_stream(domain):
        if domain["type"] == "enum":
            yield from domain["values"]
        else:
            with localcontext() as context:
                context.prec = precision_for(domain["min"], domain["max"], domain["step"])
                count = int((domain["max"] - domain["min"]) / domain["step"]) + 1
                for value_index in range(count):
                    yield domain["min"] + domain["step"] * value_index

    def product_stream(depth=0, prefix=()):
        if depth == len(names):
            yield prefix
            return
        for value in axis_stream(domains[names[depth]]):
            yield from product_stream(depth + 1, prefix + (value,))

    parameter_records = []
    subset_for_hash = []
    if not names or not revised_assessment.get("feasible"):
        stop_early = "no_valid_parameter_domain" if not names else "revised_plan_infeasible"
    else:
        stop_early = None
    for index, point in enumerate(itertools.islice(product_stream(), examined)):
        parameters = dict(zip(names, point))
        subset_for_hash.append(parameters)
        record = {"evaluation_index": index + 1, "parameters": parameters, "cross_constraint_checks": [],
                  "min_anchor_distance": None, "rejection_reasons": [], "cost_status": "not_evaluated"}
        for rindex, rule in enumerate(rules):
            rid = str(rule.get("id", "rule-" + str(rindex + 1))) if isinstance(rule, dict) else "rule-" + str(rindex + 1)
            violation, error = rule_violation(rule, parameters)
            passed = not violation and not error
            record["cross_constraint_checks"].append({"id": rid, "status": "pass" if passed else "fail",
                                                       "detail": error or violation or "satisfied_or_antecedent_false"})
            if not passed:
                record["rejection_reasons"].append("cross_constraint:" + rid + ":" + str(error or violation))
        distances = []
        for anchor in anchors:
            distance = parameter_distance(parameters, anchor["parameters"], domains, names)
            if distance is not None:
                distances.append((distance, anchor["candidate_id"]))
        if distances:
            minimum = min(distance for distance, _ in distances)
            record["min_anchor_distance"] = fraction_text(minimum)
            record["closest_anchor_ids"] = sorted(anchor for distance, anchor in distances if distance == minimum)
        else:
            record["rejection_reasons"].append("missing_compatible_parameter_anchor")
        parameter_records.append(record)
    subset_hash = hashlib.sha256(enum_key(subset_for_hash).encode("utf-8")).hexdigest()
    model = strategy.get("per_point_cost_model")
    baseline_cost = as_decimal(revised_assessment.get("total_cost")) or Decimal(0)
    baseline_days = as_decimal(revised_assessment.get("est_days")) or Decimal(0)
    baseline_cost = exact_decimal_sum((baseline_cost, observed_cost))
    baseline_days = exact_decimal_sum((baseline_days, observed_days))
    budget = as_decimal(contract.get("budget_cap")) if isinstance(contract, dict) else None
    deadline = as_decimal(contract.get("deadline_days")) if isinstance(contract, dict) else None
    currency = contract.get("currency") if isinstance(contract, dict) else None
    model_present = model is not None
    model_valid = isinstance(model, dict) and isinstance(model.get("cost_items"), list) and model.get("est_days") is not None
    if model_present and not model_valid:
        add_check(checks, "search.per_point_cost_model", "fail", "per_point_cost_model 必须含 cost_items 和 est_days")
    if model_present and model_valid:
        model_inheritance_collected = False
        for record in parameter_records:
            if record["rejection_reasons"]:
                record["cost_status"] = "not_evaluated_due_to_geometry_or_cross_rejection"
                continue
            plan = dict(model)
            plan["parameters"] = record["parameters"]
            assessment = audit_plan(plan, "next-preview-" + str(record["evaluation_index"]), domains, contract, rules)
            if not model_inheritance_collected:
                inherited_confirmations.extend(unit_inheritance_confirmations([assessment]))
                model_inheritance_collected = True
            point_cost = assessment.get("total_cost")
            point_days = assessment.get("est_days")
            cumulative_cost = exact_decimal_sum((baseline_cost, point_cost)) if point_cost is not None else None
            cumulative_days = exact_decimal_sum((baseline_days, point_days)) if point_days is not None else None
            arithmetic_failures = [check["id"] for check in assessment["checks"] if check["status"] == "fail"]
            record.update(cost_status="valid_arithmetic" if not arithmetic_failures else "invalid",
                          per_point_cost=point_cost, per_point_est_days=point_days,
                          cumulative_revised_plus_observations_plus_point_cost=cumulative_cost,
                          cumulative_revised_plus_observations_plus_point_days=cumulative_days,
                          cost_check_failures=arithmetic_failures)
            if arithmetic_failures:
                record["rejection_reasons"].extend("cost_or_deadline:" + failure for failure in arithmetic_failures)
            if cumulative_cost is not None and budget is not None and cumulative_cost > budget:
                record["rejection_reasons"].append("cumulative_budget:" + decimal_text(cumulative_cost) + ">" + decimal_text(budget))
            if cumulative_days is not None and deadline is not None and cumulative_days > deadline:
                record["rejection_reasons"].append("cumulative_deadline:" + decimal_text(cumulative_days) + ">" + decimal_text(deadline))
    else:
        for record in parameter_records:
            record["cost_status"] = "unknown_missing_per_point_cost_model" if not model_present else "unknown_invalid_per_point_cost_model"
    candidates = [record for record in parameter_records if not record["rejection_reasons"] and record["min_anchor_distance"] is not None]
    candidates.sort(key=lambda record: (-Fraction(record["min_anchor_distance"]), canonical_parameters(record["parameters"])))
    selected = candidates[:proposal_count] if model_present and model_valid else []
    batch_cost = exact_decimal_sum(as_decimal(record["per_point_cost"]) for record in selected)
    batch_days = exact_decimal_sum(as_decimal(record["per_point_est_days"]) for record in selected)
    path_cost = exact_decimal_sum((baseline_cost, batch_cost))
    path_days = exact_decimal_sum((baseline_days, batch_days))
    batch_ok = bool(selected) and len(selected) == proposal_count and (budget is None or path_cost <= budget) and (deadline is None or path_days <= deadline)
    next_points = []
    if batch_ok:
        for index, record in enumerate(selected):
            next_points.append({
                "proposal_id": "NEXT-" + str(index + 1), "parameters": record["parameters"],
                "selection_method": "maximum min normalized L1 distance; exact rational ordering of Decimal domains; canonical parameters tie break",
                "min_anchor_distance": record["min_anchor_distance"], "closest_anchor_ids": record["closest_anchor_ids"],
                "per_point_cost": record["per_point_cost"], "per_point_est_days": record["per_point_est_days"],
                "currency": currency, "response_prediction_status": "not_performed_no_response_fields",
                "execution_status": "proposed_only_requires_authorization",
            })
    if stop_early:
        stop = {"code": stop_early, "reason": "无法形成有效域或 agent revised_plan 不可行", "basis": "domain/revised_plan checks"}
    elif not model_present:
        stop = {"code": "missing_per_point_cost_model", "reason": "几何候选已记录，但不发布无成本依据的 next point",
                "basis": "search_strategy.per_point_cost_model absent; response prediction not performed"}
    elif not model_valid:
        stop = {"code": "invalid_per_point_cost_model", "reason": "成本模型 schema 无效", "basis": "per_point_cost_model checks"}
    elif batch_ok:
        stop = {"code": "next_point_selected", "reason": "在显式枚举子集与累计预算/期限内选出几何提议；停止而非预测响应",
                "basis": "bounded maximin + Decimal resource/cumulative arithmetic"}
    else:
        stop = {"code": "infeasible_next_point_budget", "reason": "没有足够完整且满足 revised plan + observations + batch 累计预算/期限的可行 next batch",
                "basis": "all examined candidate rejection reasons and exact cumulative arithmetic"}
        add_check(checks, "search.next_point.infeasible", "fail", stop["reason"], stop_code=stop["code"])
    enumeration = {"method": "canonical Cartesian product over actual finite parameter domains",
                   "parameter_order": names, "max_enumeration": cap, "total_domain_points": total,
                   "examined": len(parameter_records), "complete_enumeration": complete_enumeration,
                   "canonical_subset_sha256": subset_hash,
                   "subset_scope": "first examined points in canonical parameter order with enum declared order" if not complete_enumeration else "complete domain"}
    trace = {
        "status": "proposal_emitted" if next_points else "no_proposal",
        "candidate_production_process": {
            "fixed_candidate_stage": "all original candidates and the agent-authored revision audited once; no candidate silently replaced",
            "response_stage": "response_tradeoff.json contains every response evaluation, Pareto tolerances/dominators/layers, utility and rejection reasons",
            "proposal_stage": "bounded maximin over actual finite domains; no response predictor, surrogate, or scientific optimum claim",
        },
        "evaluations": [{"candidate_id": record.get("candidate_id") or record.get("plan_id"),
                         "feasible": record.get("feasible"), "rejection_reasons": record.get("errors", [])}
                        for record in assessments],
        "anchors": anchors, "observations": observations_out,
        "enumeration": enumeration, "parameter_evaluations": parameter_records,
        "ranked_geometry_candidates": [record["evaluation_index"] for record in candidates],
        "proposal_count_requested": proposal_count, "next_points": next_points,
        "response_model": {"status": "not_used", "next_point_response_prediction": "not_performed"},
        "comparison_accounting": {
            "baseline_revised_plan_cost": as_decimal(revised_assessment.get("total_cost")),
            "agent_supplied_planned_observation_cost": observed_cost,
            "baseline_revised_plan_days": as_decimal(revised_assessment.get("est_days")),
            "agent_supplied_planned_observation_days": observed_days,
            "alternatives_added_to_spent_cost": False,
            "spent_cost": None, "spent_cost_status": "unknown_planning_only_no_execution_ledger",
            "selected_batch_cost_if_authorized": batch_cost if next_points else None,
            "selected_batch_days_if_authorized": batch_days if next_points else None,
            "cumulative_planned_path_cost": path_cost if next_points else None,
            "cumulative_planned_path_days": path_days if next_points else None,
            "budget_cap": budget, "deadline_days": deadline,
            "note": "Each rejected/alternative preview is comparison arithmetic only; no physical execution, purchase or booking occurred.",
        },
        "stop": stop, "physical_execution": "not_performed",
        "unit_inheritance_confirmations": inherited_confirmations,
        "scope": "bounded planning proposal only; global optimality and future response are unknown",
    }
    if synthetic:
        trace.update(synthetic=True, warning="SYNTHETIC；next points 仅为合成规划，不是实验执行、响应预测或硬件 trace。")
    return trace, checks


def md_value(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=decimal_default)
    return str(value)


def render_plan(spec, assessment, tradeoff, search, resource_audit, final=False):
    synthetic = spec.get("synthetic") is True
    lines = ["# 实验参数规划、响应取舍与有界下一步审计", "",
             "> 本文件仅为规划与算术审计；不是科学验证、湿实验批准、供应商报价、设备预约、响应预测或实测结果。"]
    if synthetic:
        lines += ["> **SYNTHETIC / 合成示例：所有响应数值仅是来源支持的 fixture，不是物理测量。**"]
    decision = spec.get("final_decision")
    if final and isinstance(decision, dict) and decision.get("decision_status") == "final_after_first_audit":
        lines += ["", "## 唯一主推荐（首次审计后复核）", "",
                  "Selected candidate：**" + str(decision.get("selected_candidate_id")) + "**", "",
                  str(decision.get("rationale", "")), "",
                  "比较对象：" + md_value(decision.get("compared_candidate_ids")) + "；已复核：" + md_value(decision.get("evidence_reviewed"))]
    lines += ["", "## 研究假设", "", md_value(spec.get("hypotheses")), "", "## 变量与对照", "",
              md_value(spec.get("variables")), "", md_value(spec.get("controls")), "", "## 参数建议与可行域", "",
              md_value(spec.get("parameter_choices")), "", md_value({key: assessment.get(key) for key in ("candidate_id", "version", "feasible", "parameters", "total_cost", "est_days", "errors")}), "", "## 响应指标、证据与 Pareto/成本/时间取舍", "",
              md_value(spec.get("response_metrics")), "",
              "排序范围：" + tradeoff["scope"] + "", "",
              "| candidate | feasible | response/ranking | Pareto layer | utility | exact regret | cost | days |", "|---|---|---|---:|---:|---:|---:|---:|"]
    for record in tradeoff.get("all_evaluations", []):
        basis = md_value(record.get("basis_summary", {}))
        lines.append("| " + " | ".join([str(record.get("candidate_id")), str(record.get("feasible")),
                     str(record.get("ranking_status")) + "; " + basis, str(record.get("pareto_layer")),
                     str(record.get("utility")), str(record.get("regret_to_best_supplied_utility")),
                     str(record.get("total_cost")), str(record.get("est_days"))]) + " |")
    lines += ["", "Pareto layers（仅 response-complete 且 feasible）：" + md_value(tradeoff.get("pareto", {}).get("layers")), "",
              "Dominators：" + md_value(tradeoff.get("pareto", {}).get("dominators")), "",
              "显式 tolerances：" + md_value(tradeoff.get("explicit_tolerances")), "",
              "best_supplied_evaluation：" + md_value(tradeoff.get("best_supplied_evaluation")), "",
              "source_reported 与 prospective_assumption 分开保留；合成 source_reported 不是历史实测。", "",
              "## 有界 next-experiment 提议与停止", "",
              "枚举：" + md_value(search.get("enumeration")), "",
              "Anchor：" + md_value(search.get("anchors")), "", "Next points（不含响应预测）：" + md_value(search.get("next_points")), "",
              "累计计划路径：" + md_value(search.get("comparison_accounting")), "",
              "**STOP " + str(search.get("stop", {}).get("code")) + "**：" + str(search.get("stop", {}).get("reason")), "",
              "停止依据：" + str(search.get("stop", {}).get("basis")), "",
              "## 步骤与资源", "", md_value(spec.get("steps")), "", md_value(spec.get("resources")), "",
              "资源单位/价格与 booking 保留：" + md_value(resource_audit), "", "## 精确成本与时间", "",
              md_value(spec.get("revised_plan", {}).get("cost_items")), "", md_value(spec.get("time_breakdown")), "",
              "## 风险与异常", "", md_value(spec.get("risks")), "", md_value(spec.get("exceptions")), "",
              "## 搜索策略与停止条件", "", md_value(spec.get("search_strategy")), "", md_value(spec.get("stop_criteria")), "",
              "## 不确定性与专家确认", "", md_value(spec.get("uncertainties")), "", md_value(spec.get("expert_confirmations")), ""]
    steps = spec.get("steps", [])
    if isinstance(steps, list) and steps:
        lines += ["", "### 实际实验操作顺序", "",
                  "| order | operation | purpose | resources | duration | record |", "|---:|---|---|---|---|---|"]
        ordered_steps = sorted((step for step in steps if isinstance(step, dict)),
                               key=lambda step: as_decimal(step.get("order")) if as_decimal(step.get("order")) is not None else Decimal(0))
        for step in ordered_steps:
            cells = [step.get("order"), step.get("action"), step.get("purpose"), step.get("resources"),
                     step.get("duration"), step.get("record")]
            lines.append("| " + " | ".join(md_value(cell).replace("|", "\\|").replace("\n", " ") for cell in cells) + " |")
    return "\n".join(lines)


def executable_revised_plan(raw_revision, spec, tradeoff, search, confirmations, uncertainties):
    """Self-contained main-result plan; never mutate the raw agent-authored revision."""
    if not isinstance(raw_revision, dict) or (raw_revision.get("field") == "revised_plan" and raw_revision.get("status") == "partial"):
        return copy.deepcopy(raw_revision)
    plan = copy.deepcopy(raw_revision)
    plan["agent_authored_revision"] = copy.deepcopy(raw_revision)
    steps = copy.deepcopy(spec.get("steps", [])) if isinstance(spec.get("steps"), list) else []
    for index, step in enumerate(steps):
        if isinstance(step, dict):
            step.setdefault("order", index + 1)
    if steps and all(isinstance(step, dict) and as_decimal(step.get("order")) is not None for step in steps):
        steps.sort(key=lambda step: as_decimal(step["order"]))
    protocol = {}
    for section in ("hypotheses", "variables", "controls", "response_metrics", "resources",
                    "time_breakdown", "risks", "exceptions"):
        protocol[section] = copy.deepcopy(spec.get(section, []))
    protocol["steps"] = steps
    protocol["quality"] = copy.deepcopy(spec.get("_protocol_quality", {}))
    protocol["step_ordering"] = "experimental_operation steps ordered by explicit numeric order, otherwise authored array order; missing order is 1-based position"
    protocol["expert_confirmations"] = copy.deepcopy(confirmations)
    protocol["uncertainties"] = copy.deepcopy(uncertainties)
    plan["scientific_protocol"] = protocol
    plan["planning"] = {
        "parameter_choices": copy.deepcopy(spec.get("parameter_choices", [])),
        "candidate_revisions": copy.deepcopy(spec.get("candidate_revisions", [])),
        "search_strategy": copy.deepcopy(spec.get("search_strategy", {})),
        "stop_criteria": copy.deepcopy(spec.get("stop_criteria", [])),
        "bounded_enumeration": copy.deepcopy(search.get("enumeration", {})),
        "physical_execution": "not_performed",
    }
    plan["best_supplied_evaluation"] = copy.deepcopy(tradeoff.get("best_supplied_evaluation", {}))
    plan["best_supplied_evaluation"]["scoped_language"] = (
        "Computed only over supplied feasible response-complete evaluations under the declared rule; "
        "not a scientific/global optimum and never a replacement for the agent-authored parameter choice."
    )
    plan["response_tradeoff_summary"] = {
        "status": tradeoff.get("status"), "ranking_status": tradeoff.get("ranking_status"),
        "pareto_layers": copy.deepcopy(tradeoff.get("pareto", {}).get("layers", [])),
        "basis": copy.deepcopy(tradeoff.get("basis_interpretation", {})),
        "candidate_basis": {record.get("candidate_id"): copy.deepcopy(record.get("basis_summary", {}))
                            for record in tradeoff.get("all_evaluations", [])},
        "no_missing_response_imputation": True,
        "missing_response_policy": "missing/unmeasured responses remain null and unranked; no imputation",
        "scope": tradeoff.get("scope"),
    }
    plan["next_experiments"] = copy.deepcopy(search.get("next_points", []))
    plan["search_stop"] = copy.deepcopy(search.get("stop", {}))
    plan["comparison_accounting"] = copy.deepcopy(search.get("comparison_accounting", {}))
    plan["document_distinction"] = (
        "result.json.revised_plan is the executable composite. Its agent_authored_revision and the separate "
        "revised_plan.json are the raw agent document; computed best/search fields never overwrite its identity, "
        "version, parameters, costs, or rationale."
    )
    return plan


def render_svg(assessments, contract, synthetic, tradeoff, search):
    width = 1280
    row_h = 122
    top = 205
    bottom = 154
    height = top + row_h * max(1, len(assessments)) + bottom
    title = "SYNTHETIC / 合成示例 — 可行性、响应 Pareto 与有界搜索" if synthetic else "候选可行性、响应 Pareto 与有界搜索 — 规划非验证"
    budget = as_decimal(contract.get("budget_cap")) if isinstance(contract, dict) else None
    numeric_costs = [a["total_cost"] for a in assessments if a.get("total_cost") is not None]
    scale = budget if budget is not None and budget > 0 else (max(numeric_costs) if numeric_costs else Decimal(1))
    if scale <= 0:
        scale = Decimal(1)
    layers = tradeoff.get("pareto", {}).get("layers", [])
    best = tradeoff.get("best_supplied_evaluation", {})
    stop = search.get("stop", {})
    next_points = search.get("next_points", [])
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="' + str(width) + '" height="' + str(height) + '" viewBox="0 0 ' + str(width) + ' ' + str(height) + '">',
             '<rect width="100%" height="100%" fill="#f7f8fa"/>',
             '<style>text{font-family:Arial,"Noto Sans CJK SC",sans-serif;fill:#17202a}.mono{font-family:monospace}.label{font-size:17px}.small{font-size:14px;fill:#4b5563}</style>',
             '<text x="36" y="42" font-size="24" font-weight="700">' + html.escape(title) + '</text>',
             '<text x="36" y="72" class="small">绿色=机器约束通过，红色=拒绝；成本条按 budget_cap 缩放。响应只对 supplied feasible complete 数值排序。</text>',
             '<text x="36" y="101" class="label">Pareto layers=' + html.escape(md_value(layers)) + ' · best_supplied=' + html.escape(str(best.get("candidate_id") or best.get("status"))) + '</text>',
             '<text x="36" y="130" class="small">source_reported ≠ prospective assumption；合成来源值不是实测。utility 也不证明科学/全局最优。</text>',
             '<text x="36" y="159" class="label">STOP ' + html.escape(str(stop.get("code"))) + ' · examined=' + html.escape(str(search.get("enumeration", {}).get("examined"))) + '/' + html.escape(str(search.get("enumeration", {}).get("total_domain_points"))) + ' · next=' + html.escape(str(len(next_points))) + '</text>',
             '<text x="36" y="184" class="small">Next 仅给参数与经核算成本，不给响应预测；累计 revised + observations + batch 才构成计划路径。</text>']
    if not assessments:
        lines.append('<text x="36" y="240" class="label">无候选可审计</text>')
    by_id = {record["candidate_id"]: record for record in tradeoff.get("all_evaluations", [])}
    for index, assessment in enumerate(assessments):
        y = top + index * row_h
        color = "#16794c" if assessment.get("feasible") else "#b42318"
        pale = "#e8f5ee" if assessment.get("feasible") else "#fff0ee"
        cid = str(assessment.get("candidate_id") or assessment.get("plan_id"))
        response = by_id.get(cid, {})
        cost = assessment.get("total_cost")
        cost_text = decimal_text(cost) if cost is not None else "UNKNOWN"
        days = assessment.get("est_days")
        days_text = decimal_text(days) if days is not None else "UNKNOWN"
        params = ", ".join(str(k) + "=" + md_value(v) for k, v in sorted(assessment.get("parameters", {}).items()))
        width_dec = Decimal(0) if cost is None or cost < 0 else min(Decimal(1), cost / scale)
        bar_width = int(width_dec * Decimal(450))
        rank = "layer=" + str(response.get("pareto_layer")) + "; utility=" + str(response.get("utility")) + "; " + str(response.get("ranking_status"))
        lines.extend([
            '<rect x="28" y="' + str(y) + '" width="1224" height="106" rx="10" fill="' + pale + '" stroke="' + color + '"/>',
            '<text x="48" y="' + str(y + 25) + '" class="label" font-weight="700">' + html.escape(cid + " · " + assessment["status"]) + '</text>',
            '<text x="48" y="' + str(y + 51) + '" class="small mono">' + html.escape(params[:100]) + '</text>',
            '<text x="48" y="' + str(y + 80) + '" class="small mono">cost=' + html.escape(cost_text + " " + str(assessment.get("currency") or "") + "; days=" + days_text) + '</text>',
            '<text x="550" y="' + str(y + 25) + '" class="small">' + html.escape(rank[:92]) + '</text>',
            '<rect x="720" y="' + str(y + 64) + '" width="450" height="18" fill="#dde1e6"/>',
            '<rect x="720" y="' + str(y + 64) + '" width="' + str(bar_width) + '" height="18" fill="' + color + '"/>',
        ])
    base_y = top + row_h * max(1, len(assessments)) + 20
    lines.append('<rect x="28" y="' + str(base_y) + '" width="1224" height="108" rx="10" fill="#eef2ff" stroke="#4056a1"/>')
    if next_points:
        point = next_points[0]
        next_text = "NEXT " + md_value(point["parameters"]) + " · distance=" + str(point["min_anchor_distance"]) + " · cost=" + md_value(point["per_point_cost"])
    else:
        next_text = "NO NEXT POINT / NO EXECUTABLE BATCH"
    lines.extend([
        '<text x="48" y="' + str(base_y + 28) + '" class="label" font-weight="700">' + html.escape(next_text[:145]) + '</text>',
        '<text x="48" y="' + str(base_y + 56) + '" class="small">' + html.escape(str(stop.get("reason"))[:150]) + '</text>',
        '<text x="48" y="' + str(base_y + 82) + '" class="small">Planning only: no wet-lab execution, measurement, supplier commitment, booking, or future-response guarantee.</text>',
        '</svg>'])
    return "\n".join(lines) + "\n"


def update_partial(output: Path, result, category, detail, code=4):
    result["status"] = "partial"
    result["validation"]["status"] = "failed" if code == 4 else "blocked"
    result["validation"]["failure_category"] = category
    result["validation"]["failure_detail"] = detail
    result.setdefault("change_log", []).append({"event": "partial", "category": category, "detail": detail})
    result["uncertainty"] = list(dict.fromkeys(result.get("uncertainty", []) + [detail]))
    result["_ledger"] = {"failure_category": category, "detail": detail}
    write_json(output / "result.json", result)
    return code


def command_verify(args) -> int:
    input_dir = Path(args.input).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    try:
        case = load_json(input_dir / "case.json")
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层必须是 object")
        inventory = load_json(work / "source_inventory.json")
        if not isinstance(inventory, list):
            raise ValueError("source_inventory.json 顶层必须是 list")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = early_result(case if "case" in locals() and isinstance(case, dict) else {}, required_fields(case) if "case" in locals() and isinstance(case, dict) else [])
        result["validation"] = {"status": "blocked"}
        return update_partial(output, result, "execution_failure", "case 或 inventory 无法读取；请先成功 bootstrap: " + str(exc), 3)
    fields = required_fields(case)
    result = early_result(case, fields, "验证尚未完成")
    spec_path = Path(args.spec).resolve() if args.spec else work / "evidence_spec.json"
    if not spec_path.is_file():
        result["sources"] = inventory
        write_json(output / "response_tradeoff.json", result["response_tradeoff"])
        write_json(output / "search_trace.json", result["search_trace"])
        return update_partial(output, result, "missing_material", "缺少 agent 编写的 evidence_spec.json；早期结果保持有效", 2)
    try:
        spec = load_json(spec_path)
        if not isinstance(spec, dict):
            raise ValueError("evidence_spec 顶层必须是 object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result["sources"] = inventory
        return update_partial(output, result, "malformed_input", "evidence_spec JSON 无效: " + str(exc), 3)
    synthetic = is_synthetic(case, spec)
    spec["_case_synthetic"] = case.get("synthetic") is True
    domain_checks = []
    domains = parse_domains(case.get("parameter_domains"), domain_checks)
    contract = case.get("resource_contract", {})
    input_checks = []
    if not isinstance(case.get("research_goal"), str) or not case.get("research_goal"):
        add_check(input_checks, "research_goal.present", "fail", "case.research_goal 必须为非空字符串")
    if not isinstance(contract, dict) or not contract.get("currency"):
        add_check(input_checks, "resource_contract.currency", "fail", "resource_contract.currency 必须明确")
    if not (input_dir / "task.md").is_file():
        add_check(input_checks, "task.present", "fail", "运行时 task.md 缺失", failure_category="missing_material")
    domain_checks.extend(input_checks)
    rules = gather_rules(case, spec)
    assessments = []
    candidates = case.get("candidate_plans", [])
    candidate_count = {"id": "candidate_plans.count", "status": "pass" if isinstance(candidates, list) and len(candidates) == 3 else "warn",
                       "detail": "组织方通常提供 3 个版本化候选", "actual": len(candidates) if isinstance(candidates, list) else None, "expected": 3}
    resolved_candidates = []
    identity_counts = {}
    source_by_id = {}
    if isinstance(candidates, list):
        for index, candidate in enumerate(candidates):
            cid = candidate_identity(candidate, index)
            resolved_candidates.append((index, candidate, cid))
            identity_counts[cid] = identity_counts.get(cid, 0) + 1
            source_by_id[cid] = candidate
        for index, candidate, cid in resolved_candidates:
            assessment = audit_plan(candidate, cid, domains, contract, rules)
            assessment["candidate_id"] = cid
            assessment["_source_plan"] = candidate
            if identity_counts[cid] > 1:
                detail = "候选解析 ID 重复，身份有歧义: " + cid + "；candidate_id/id/plan_id/version 解析后必须唯一"
                add_check(domain_checks, "candidate_plans[" + str(index) + "].identity.unique", "fail", detail,
                          candidate_id=cid, occurrences=identity_counts[cid])
                add_check(assessment["checks"], cid + ".identity.unique", "fail", detail)
                assessment["status"] = "rejected"
                assessment["feasible"] = False
                assessment["errors"] = [item["id"] + ": " + item["detail"] for item in assessment["checks"] if item["status"] == "fail"]
            assessments.append(assessment)
    else:
        add_check(domain_checks, "candidate_plans.present", "fail", "candidate_plans 必须是 list")
    revised = spec.get("revised_plan")
    revised_assessment = audit_plan(revised, "revised_plan", domains, contract, rules) if isinstance(revised, dict) else {
        "plan_id": "revised_plan", "status": "rejected", "feasible": False, "parameters": {}, "checks": [],
        "errors": ["revised_plan 必须是 object"], "total_cost": None, "est_days": None,
    }
    if isinstance(revised, dict):
        revised_assessment["candidate_id"] = candidate_identity(revised)
        revised_assessment["_source_plan"] = revised
    claim_ledger, claim_checks, verified_claims = provenance_audit(spec, inventory, work)
    section_checks = completeness_audit(spec)
    protocol_quality, protocol_checks = protocol_quality_audit(spec)
    spec["_protocol_quality"] = protocol_quality
    if spec.get("case_id") != case.get("case_id"):
        add_check(section_checks, "case_id.match", "fail", "evidence_spec.case_id 与 case.json 不一致")
    if isinstance(revised, dict) and isinstance(candidates, list):
        base_id = str(revised["base_candidate_id"]) if revised.get("base_candidate_id") is not None else None
        if base_id not in identity_counts:
            add_check(section_checks, "revised_plan.base_candidate_id", "fail", "修订必须引用输入 candidate_plans 中解析后的唯一候选 ID")
        elif identity_counts[base_id] > 1:
            add_check(section_checks, "revised_plan.base_candidate_id", "fail", "修订来源候选 ID 重复，不能确定唯一 base: " + base_id)
    if isinstance(revised, dict) and isinstance(revised.get("basis_claim_ids"), list):
        verified_ids = {claim["id"] for claim in claim_ledger if claim.get("audit_status") == "verified"}
        for reference in revised["basis_claim_ids"]:
            add_check(section_checks, "revised_plan.claim." + str(reference), "pass" if reference in verified_ids else "fail",
                      "依据引用已核验" if reference in verified_ids else "依据引用不是已核验 supported claim")
    material_failures = [record for record in inventory if record.get("kind") in ("pdf", "utf8_text") and record.get("status") != "extracted"]
    material_checks = []
    for record in material_failures:
        add_check(material_checks, "material." + str(record.get("source_path")), "fail", record.get("error", "材料未提取"),
                  failure_category=record.get("status"))
    response_input = list(assessments) + [revised_assessment]
    tradeoff, response_checks = response_audit(spec, response_input, claim_ledger)
    decision, decision_checks = final_decision_audit(spec, response_input, tradeoff, args.final)
    search, search_checks = bounded_next_search(spec, case, domains, rules, response_input, revised_assessment)
    search["response_tradeoff"] = {
        "status": tradeoff["status"], "all_evaluations": tradeoff["all_evaluations"],
        "explicit_tolerances": tradeoff["explicit_tolerances"], "pareto": tradeoff["pareto"],
        "utility": tradeoff["utility"], "best_supplied_evaluation": tradeoff["best_supplied_evaluation"],
    }
    # Keep internal source plans out of every public artifact; aliases have already been resolved.
    for assessment in response_input:
        assessment.pop("_source_plan", None)
    unresolved_dynamic = []
    for field in fields:
        if field in KNOWN_FIELDS:
            continue
        if isinstance(spec.get("output_fields"), dict) and field in spec["output_fields"]:
            result[field] = spec["output_fields"][field]
        else:
            unresolved_dynamic.append(field)
            result[field] = placeholder(field, "未知动态 required_field 未在 evidence_spec.output_fields 中填充")
    dynamic_checks = [{"id": "dynamic." + field, "status": "fail", "detail": "动态字段仍显式 partial"} for field in unresolved_dynamic]
    hard_checks = domain_checks + claim_checks + section_checks + protocol_checks + material_checks + dynamic_checks + response_checks + decision_checks + search_checks
    all_checks = domain_checks + [candidate_count] + [check for a in assessments for check in a["checks"]] + revised_assessment["checks"] + claim_checks + section_checks + protocol_checks + material_checks + dynamic_checks + response_checks + decision_checks + search_checks
    failed_revised = [check for check in revised_assessment["checks"] if check["status"] == "fail"]
    blockers = [check for check in hard_checks if check["status"] == "fail"] + failed_revised
    complete = not blockers
    failure_category = None
    if not complete:
        if material_failures:
            failure_category = "source_inability" if any(record.get("status") == "inability" for record in material_failures) else "source_extraction_failure"
        elif any(check.get("failure_category") == "missing_material" for check in input_checks):
            failure_category = "missing_material"
        else:
            failure_category = "audit_rejected_or_incomplete"
    resources = resource_contract_audit(contract)
    validation = {
        "status": "passed" if complete else "failed", "failure_category": failure_category,
        "scope": "planning_and_arithmetic_only", "scientific_validation": "not_performed",
        "interpretation": "COMPLETE 仅表示规划与审计产物完整；不表示科学有效、全局最优、湿实验批准、真实报价、预约或未来实测表现。",
        "candidate_count_check": candidate_count, "revised_plan_feasible": revised_assessment.get("feasible", False),
        "verified_supported_claims": verified_claims, "response_ranking_status": tradeoff["status"],
        "protocol_quality": protocol_quality, "final_decision": decision,
        "next_search_stop": search["stop"], "resource_contract_audit": resources,
        "blockers": blockers, "checks": all_checks,
        "prospective_notice": "价格、设备和预约字段来自输入 prospective contract，仅供本规划情景；booking 字段保留待确认，不是供应商承诺。",
    }
    revised_out = dict(revised) if isinstance(revised, dict) else placeholder("revised_plan", "缺失或类型错误")
    if synthetic and isinstance(revised_out, dict):
        revised_out.setdefault("synthetic", True)
    result["candidate_assessment"] = response_input
    result["validation"] = validation
    result["status"] = "complete" if complete else "partial"
    result["decision_stage"] = decision["stage"]
    result["response_tradeoff"] = tradeoff
    result["search_trace"] = search
    result["best_supplied_evaluation"] = tradeoff["best_supplied_evaluation"]
    uncertainty = spec.get("uncertainties", []) if isinstance(spec.get("uncertainties", []), list) else [md_value(spec.get("uncertainties"))]
    uncertainty += ["候选/Pareto/utility 是 supplied values 的确定性算术，不是科学证明、响应预测或全局最优。",
                    "source_reported 历史/来源值与 prospective_assumption 分别保留；合成 source_reported 不是物理实测。",
                    "next point 不含响应预测；缺 exact per-point 成本模型时不发布可执行批次。"]
    uncertainty += [record.get("source_path", "unknown") + ": " + record.get("error", "提取失败") for record in material_failures]
    result["uncertainty"] = list(dict.fromkeys(uncertainty))
    result["sources"] = inventory
    changes = [{"event": "verify", "detail": "已完成 domain/成本/期限/cross/来源/response Pareto/utility/bounded next 审计。"}]
    if isinstance(spec.get("change_log"), list):
        changes.extend(spec["change_log"])
    changes.extend(spec.get("candidate_revisions", []) if isinstance(spec.get("candidate_revisions", []), list) else [])
    result["change_log"] = changes
    confirmations = list(spec.get("expert_confirmations", [])) if isinstance(spec.get("expert_confirmations"), list) else []
    confirmations.extend(unit_inheritance_confirmations(response_input))
    confirmations.extend(search.get("unit_inheritance_confirmations", []))
    for resource in resources:
        if resource["category"] == "equipment":
            confirmations.append({"item": "设备 booking 确认: " + ", ".join(resource["identifiers"]),
                                  "equipment_id": resource.get("equipment_id"), "booking": resource.get("booking"),
                                  "status": "retained_for_explicit_confirmation", "confirmed_by_this_skill": False})
    result["confirmation_items"] = confirmations
    result["revised_plan"] = executable_revised_plan(
        revised_out if isinstance(revised_out, dict) else placeholder("revised_plan", "缺失或类型错误"),
        spec, tradeoff, search, confirmations, result["uncertainty"])
    if isinstance(result["revised_plan"], dict):
        result["revised_plan"]["recommendation_status"] = "primary_experimental_plan" if args.final else "candidate_audit_not_final"
        if args.final and isinstance(spec.get("final_decision"), dict):
            result["revised_plan"]["final_decision"] = copy.deepcopy(spec["final_decision"])
        result["revised_plan"]["document_distinction"] += "；最终模式只以本 revised_plan 为主推荐，best_supplied_evaluation 与 next_experiments 仅为支撑信息。"
    result["_ledger"] = {"completion_scope": "planning_and_arithmetic_artifacts" if complete else "partial",
                         "unresolved_dynamic_fields": unresolved_dynamic, "failure_category": failure_category,
                         "agent_revision_overwritten_by_search": False, "physical_execution": "not_performed"}
    if synthetic:
        result.update(synthetic=True, warning="SYNTHETIC；所有响应/成本/搜索输出均为合成规划，不是实测、报价、预约或科学验证。")
        tradeoff.setdefault("synthetic", True)
        search.setdefault("synthetic", True)
        validation["synthetic"] = True
    write_json(work / "evidence_ledger.json", claim_ledger)
    write_json(output / "evidence_ledger.json", claim_ledger)
    write_json(work / "revised_plan.json", revised_out)
    write_json(output / "revised_plan.json", revised_out)
    write_json(work / "response_tradeoff.json", tradeoff)
    write_json(output / "response_tradeoff.json", tradeoff)
    write_json(work / "search_trace.json", search)
    write_json(output / "search_trace.json", search)
    write_text(output / "plan.md", render_plan(spec, revised_assessment, tradeoff, search, resources, final=args.final))
    write_json(work / "validation.json", validation)
    write_json(output / "validation.json", validation)
    write_json(output / "sources.json", inventory)
    svg = render_svg(response_input, contract, synthetic, tradeoff, search)
    write_text(output / "feasibility.svg", svg)
    write_text(work / "feasibility.svg", svg)
    write_json(output / "result.json", result)
    if complete:
        print(json.dumps({"event": "verify", "status": "complete", "feasible_candidates": sum(a["feasible"] for a in assessments),
                          "verified_claims": verified_claims, "response_status": tradeoff["status"],
                          "decision_stage": decision["stage"],
                          "next_stop": search["stop"]["code"], "result": str(output / "result.json")}, ensure_ascii=False))
        return 0
    print(json.dumps({"event": "verify", "status": "partial", "failure_category": failure_category,
                      "blocker_count": len(blockers)}, ensure_ascii=False), file=sys.stderr)
    return 4


def build_parser():
    parser = argparse.ArgumentParser(description="Constraint Ledger Plus: provenance + response trade-off + bounded planning search")
    parser.add_argument("--version", action="version", version="constraint-ledger-plus 2.2.0")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, function in (("bootstrap", command_bootstrap), ("verify", command_verify)):
        child = sub.add_parser(name)
        child.add_argument("--input", default="/input", help="只读输入目录（默认 /input）")
        child.add_argument("--work", default="/app/work", help="可写工作目录（默认 /app/work）")
        child.add_argument("--output", default="/app/output", help="交付目录（默认 /app/output）")
        if name == "bootstrap":
            child.add_argument("--max-chars", type=int, default=2000000, help="每份来源最大提取 UTF-8 字节数")
            child.add_argument("--pdf-timeout", type=int, default=45, help="单份 PDF pdftotext 秒数上限")
        else:
            child.add_argument("--spec", help="evidence_spec.json；默认 WORK/evidence_spec.json")
            child.add_argument("--final", action="store_true", help="复核首次审计后的 final_decision，并发布唯一主推荐")
        child.set_defaults(function=function)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "bootstrap" and (args.max_chars < 1024 or args.pdf_timeout < 1):
        print("max-chars >=1024 且 pdf-timeout >=1", file=sys.stderr)
        return 3
    return args.function(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("execution interrupted", file=sys.stderr)
        sys.exit(70)
