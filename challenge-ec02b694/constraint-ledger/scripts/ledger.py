#!/usr/bin/env python3
"""Source-ledger and exact candidate-feasibility auditor; Python 3 stdlib only."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from decimal import Decimal, InvalidOperation, localcontext

KNOWN_FIELDS = (
    "case_id", "revised_plan", "candidate_assessment", "validation", "status",
    "uncertainty", "sources", "change_log", "confirmation_items",
)
TEXT_SUFFIXES = {".txt", ".md", ".json", ".csv", ".tsv", ".yaml", ".yml", ".xml", ".html"}
SECTIONS = (
    "hypotheses", "variables", "controls", "parameter_choices", "response_metrics",
    "steps", "resources", "time_breakdown", "risks", "exceptions",
    "expert_confirmations", "search_strategy", "stop_criteria", "uncertainties", "revised_plan",
)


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
    """Enough precision for exact addition/multiplication; never silently round audits."""
    digits = 0
    for value in values:
        if isinstance(value, Decimal):
            digits += len(value.as_tuple().digits) + max(0, value.as_tuple().exponent) + 4
    return max(50, 2 * digits + 20)


def decode_utf8_prefix(data: bytes, truncated: bool) -> str:
    """Avoid rejecting valid UTF-8 solely because a byte limit split its last character."""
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
    # Explicit resource/grammar bound: oversized values are invalid, never rounded.
    if len(result.as_tuple().digits) > 512 or abs(result.as_tuple().exponent) > 512:
        return None
    return result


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


def early_result(case, fields, reason="等待 agent 编写 evidence_spec.json"):
    result = {
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "revised_plan": {},
        "candidate_assessment": [],
        "validation": {"status": "pending", "scope": "planning_and_arithmetic_only"},
        "status": "partial",
        "uncertainty": [reason, "机器算术审计不构成科学验证、实测结果或安全批准。"],
        "sources": [],
        "change_log": [{"event": "bootstrap", "detail": "已保存早期诚实部分结果。"}],
        "confirmation_items": [],
        "_ledger": {"failure_category": "missing_material", "missing": ["evidence_spec.json"]},
    }
    for field in fields:
        if field not in result:
            result[field] = placeholder(field, "动态 required_field 尚未由 evidence_spec.output_fields 填充")
    return result


def bounded_text(data: bytes, limit: int):
    truncated = len(data) > limit
    return data[:limit], truncated


def inventory_sources(input_dir: Path, work: Path, max_chars: int, pdf_timeout: int):
    records = []
    material_dir = work / "materials"
    pdf_tool = shutil.which("pdftotext")
    paths = sorted((p for p in input_dir.rglob("*") if p.is_file()), key=lambda p: p.as_posix())
    for source in paths:
        rel = source.relative_to(input_dir).as_posix()
        record = {"source_path": rel, "size_bytes": source.stat().st_size}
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
    """Resolve organizer candidate IDs consistently, retaining version as a separate field."""
    if isinstance(candidate, dict):
        for key in ("candidate_id", "id", "plan_id", "version"):
            value = candidate.get(key)
            if value is not None:
                return str(value)
    return "candidate-" + str(index + 1) if index is not None else None


def make_template(case):
    candidates = case.get("candidate_plans", []) if isinstance(case, dict) else []
    ids = []
    if isinstance(candidates, list):
        for index, item in enumerate(candidates):
            ids.append(candidate_identity(item, index))
    cross = case.get("cross_constraints", []) if isinstance(case, dict) else []
    return {
        "schema_note": "由 agent 根据实际材料填写；所有科学事实给出逐条证据。删除本说明，不填虚构值。",
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "planning_only": True,
        "scientific_claims": [{
            "id": "claim-001", "claim": "UNKNOWN：替换为材料实际命题", "status": "unknown",
            "evidence": [{"source_path": "relative/path.pdf", "page": 1, "section": "section title",
                          "line": None, "quote": "EXACT verbatim quote; otherwise mark unknown"}],
        }],
        "hypotheses": [], "variables": [], "controls": [], "parameter_choices": [],
        "response_metrics": [{"name": "UNKNOWN", "unit": "UNKNOWN", "method": "UNKNOWN", "acceptance": "UNKNOWN"}],
        "steps": [], "resources": [], "cross_constraints": cross, "time_breakdown": [],
        "risks": [], "exceptions": [], "expert_confirmations": [], "uncertainties": [],
        "candidate_revisions": [{"base_candidate_id": ids[0] if ids else None, "change": "UNKNOWN", "reason": "UNKNOWN"}],
        "revised_plan": {"base_candidate_id": ids[0] if ids else None, "version": "agent-revision-1",
                         "parameters": {}, "cost_items": [], "total_cost": None, "est_days": None,
                         "rationale": "UNKNOWN", "basis_claim_ids": []},
        "search_strategy": {"method": "fixed_candidate_audit_plus_bounded_revision", "selection": "UNKNOWN",
                            "response_prediction": "unknown unless actual measurements support it"},
        "stop_criteria": [], "output_fields": {}, "change_log": [],
    }


def command_bootstrap(args) -> int:
    input_dir = Path(args.input).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        case = {"case_id": None}
        fields = required_fields(case)
        result = early_result(case, fields, "缺少 /input/case.json 或显式输入等价文件")
        result["_ledger"] = {"failure_category": "missing_material", "missing": ["case.json"]}
        write_json(output / "result.json", result)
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
        print("malformed case.json: " + str(exc), file=sys.stderr)
        return 3
    fields = required_fields(case)
    write_json(output / "result.json", early_result(case, fields))
    records = inventory_sources(input_dir, work, args.max_chars, args.pdf_timeout)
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
    for key in ("prospective_unit_price", "unit_price", "prospective_price", "price"):
        if key in resource:
            value = resource[key]
            if isinstance(value, dict):
                value = value.get("amount", value.get("value"))
            return as_decimal(value)
    return None


def resource_named(resource, item_name):
    return any(resource.get(key) == item_name for key in ("item", "name", "id", "reagent", "resource", "equipment"))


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
                  expected=expected, actual=subtotal, currency=currency)
        items_valid = items_valid and passed
        if item.get("currency") is not None and currency is not None and item.get("currency") != currency:
            add_check(checks, cid + ".currency", "fail", "item currency 与 resource_contract 不一致")
            items_valid = False
        matches = [resource for _, resource in resources if resource_named(resource, item.get("item"))]
        if not matches:
            add_check(checks, cid + ".prospective_price", "unknown",
                      "item 未匹配资源清单；仅审计 candidate 内部算术，不声称核对合同单价")
        if matches:
            contracted = resource_price(matches[0])
            if contracted is None:
                add_check(checks, cid + ".prospective_price", "unknown", "匹配资源没有可机读 prospective price")
            else:
                same = contracted == price
                add_check(checks, cid + ".prospective_price", "pass" if same else "fail",
                          "单价与输入 prospective price 一致" if same else "单价偏离 prospective price",
                          expected=contracted, actual=price)
                items_valid = items_valid and same
    total = as_decimal(plan.get("total_cost"))
    if total is None or total < 0:
        add_check(checks, plan_id + ".cost.total", "fail", "total_cost 必须为有限非负数")
        items_valid = False
    else:
        passed = items_valid and total == item_sum
        add_check(checks, plan_id + ".cost.total", "pass" if passed else "fail", "total_cost 等于各 subtotal 精确之和" if passed else "total_cost 校验失败",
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


def provenance_audit(spec, inventory, work):
    claims_out, checks = [], []
    by_path = {record.get("source_path"): record for record in inventory}
    claims = spec.get("scientific_claims", [])
    if not isinstance(claims, list):
        add_check(checks, "claims.type", "fail", "scientific_claims 必须是 list")
        claims = []
    verified = 0
    seen_claim_ids = set()
    for index, claim in enumerate(claims):
        cid = str(claim.get("id", "claim-" + str(index + 1))) if isinstance(claim, dict) else "claim-" + str(index + 1)
        if cid in seen_claim_ids:
            add_check(checks, "claim." + cid + ".unique", "fail", "claim id 重复，证据引用有歧义")
        seen_claim_ids.add(cid)
        result = {"id": cid, "claim": claim.get("claim") if isinstance(claim, dict) else None,
                  "declared_status": claim.get("status") if isinstance(claim, dict) else None, "evidence": []}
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
    if isinstance(metrics, list):
        for index, metric in enumerate(metrics):
            if not isinstance(metric, dict) or any(not metric.get(key) for key in ("name", "unit", "method", "acceptance")):
                add_check(checks, "response_metrics[" + str(index) + "]", "fail", "unit、method、acceptance、name 均必填")
    revised = spec.get("revised_plan", {})
    if isinstance(revised, dict):
        for key in ("base_candidate_id", "version", "rationale"):
            if not revised.get(key):
                add_check(checks, "revised_plan." + key, "fail", "修订版本、来源候选与理由必须显式记录")
        if not isinstance(revised.get("basis_claim_ids"), list) or not revised.get("basis_claim_ids"):
            add_check(checks, "revised_plan.basis_claim_ids", "fail", "修订方案需引用至少一个 claim id；无证据时另述 unknown 并给确认项")
    return checks


def md_value(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=decimal_default)
    return str(value)


def render_plan(spec, assessment):
    lines = ["# 实验参数规划与候选审计", "", "> 本文件仅为规划与算术审计；不是科学验证、湿实验批准、供应商报价、设备预约或实测结果。", "",
             "## 研究假设", "", md_value(spec.get("hypotheses")), "", "## 变量与对照", "",
             md_value(spec.get("variables")), "", md_value(spec.get("controls")), "", "## 参数建议与可行域", "",
             md_value(spec.get("parameter_choices")), "", md_value(assessment), "", "## 响应指标与判读", "",
             md_value(spec.get("response_metrics")), "", "## 步骤与资源", "", md_value(spec.get("steps")), "",
             md_value(spec.get("resources")), "", "## 精确成本与时间", "",
             md_value(spec.get("revised_plan", {}).get("cost_items")), "", md_value(spec.get("time_breakdown")), "",
             "## 风险与异常", "", md_value(spec.get("risks")), "", md_value(spec.get("exceptions")), "",
             "## 搜索与停止", "", md_value(spec.get("search_strategy")), "", md_value(spec.get("stop_criteria")), "",
             "## 不确定性与专家确认", "", md_value(spec.get("uncertainties")), "", md_value(spec.get("expert_confirmations")), ""]
    return "\n".join(lines)


def render_svg(assessments, contract, synthetic):
    width = 1280
    row_h = 132
    height = 150 + row_h * max(1, len(assessments))
    title = "SYNTHETIC / 合成示例 — 候选可行性及成本审计" if synthetic else "候选可行性及成本审计 — 规划用途，非实验验证"
    budget = as_decimal(contract.get("budget_cap")) if isinstance(contract, dict) else None
    numeric_costs = [a["total_cost"] for a in assessments if a.get("total_cost") is not None]
    scale = budget if budget is not None and budget > 0 else (max(numeric_costs) if numeric_costs else Decimal(1))
    if scale <= 0:
        scale = Decimal(1)
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="' + str(width) + '" height="' + str(height) + '" viewBox="0 0 ' + str(width) + ' ' + str(height) + '">',
             '<rect width="100%" height="100%" fill="#f7f8fa"/>',
             '<style>text{font-family:Arial,"Noto Sans CJK SC",sans-serif;fill:#17202a}.mono{font-family:monospace}.label{font-size:17px}.small{font-size:14px;fill:#4b5563}</style>',
             '<text x="36" y="45" font-size="25" font-weight="700">' + html.escape(title) + '</text>',
             '<text x="36" y="76" class="small">条长按 budget_cap（无有效上限时按最大候选成本）缩放；数值标签保留精确输入。绿色=全部机器检查通过，红色=至少一项拒绝。</text>',
             '<text x="36" y="102" class="small">成本并不证明科学优越性；可行性并不替代安全、伦理、设备或专家批准。</text>']
    if not assessments:
        lines.append('<text x="36" y="160" class="label">无候选可审计</text>')
    for index, assessment in enumerate(assessments):
        y = 132 + index * row_h
        color = "#16794c" if assessment.get("feasible") else "#b42318"
        pale = "#e8f5ee" if assessment.get("feasible") else "#fff0ee"
        label = str(assessment.get("candidate_id") or assessment.get("plan_id"))
        cost = assessment.get("total_cost")
        cost_text = decimal_text(cost) if cost is not None else "UNKNOWN"
        days = assessment.get("est_days")
        days_text = decimal_text(days) if days is not None else "UNKNOWN"
        params = ", ".join(str(k) + "=" + md_value(v) for k, v in sorted(assessment.get("parameters", {}).items()))
        width_dec = Decimal(0) if cost is None or cost < 0 else min(Decimal(1), cost / scale)
        bar_width = int(width_dec * Decimal(520))
        lines.extend([
            '<rect x="28" y="' + str(y) + '" width="1224" height="112" rx="10" fill="' + pale + '" stroke="' + color + '"/>',
            '<text x="48" y="' + str(y + 28) + '" class="label" font-weight="700">' + html.escape(label) + " · " + html.escape(assessment["status"]) + '</text>',
            '<text x="48" y="' + str(y + 56) + '" class="small mono">' + html.escape(params[:145]) + '</text>',
            '<text x="48" y="' + str(y + 87) + '" class="label mono">cost=' + html.escape(cost_text) + " " + html.escape(str(assessment.get("currency") or "")) + "; days=" + html.escape(days_text) + '</text>',
            '<rect x="650" y="' + str(y + 68) + '" width="520" height="20" fill="#dde1e6"/>',
            '<rect x="650" y="' + str(y + 68) + '" width="' + str(bar_width) + '" height="20" fill="' + color + '"/>',
        ])
    lines.append("</svg>")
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
        return update_partial(output, result, "missing_material", "缺少 agent 编写的 evidence_spec.json；早期结果保持有效", 2)
    try:
        spec = load_json(spec_path)
        if not isinstance(spec, dict):
            raise ValueError("evidence_spec 顶层必须是 object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result["sources"] = inventory
        return update_partial(output, result, "malformed_input", "evidence_spec JSON 无效: " + str(exc), 3)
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
    if isinstance(candidates, list):
        for index, candidate in enumerate(candidates):
            cid = candidate_identity(candidate, index)
            resolved_candidates.append((index, candidate, cid))
            identity_counts[cid] = identity_counts.get(cid, 0) + 1
        for index, candidate, cid in resolved_candidates:
            assessment = audit_plan(candidate, cid, domains, contract, rules)
            assessment["candidate_id"] = cid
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
    claim_ledger, claim_checks, verified_claims = provenance_audit(spec, inventory, work)
    section_checks = completeness_audit(spec)
    if spec.get("case_id") != case.get("case_id"):
        add_check(section_checks, "case_id.match", "fail", "evidence_spec.case_id 与 case.json 不一致")
    if isinstance(revised, dict) and isinstance(candidates, list):
        base_id = str(revised["base_candidate_id"]) if revised.get("base_candidate_id") is not None else None
        if base_id not in identity_counts:
            add_check(section_checks, "revised_plan.base_candidate_id", "fail", "修订必须引用输入 candidate_plans 中解析后的唯一候选 ID")
        elif identity_counts[base_id] > 1:
            add_check(section_checks, "revised_plan.base_candidate_id", "fail",
                      "修订来源候选 ID 重复，不能确定唯一 base: " + base_id)
    if isinstance(revised, dict) and isinstance(revised.get("basis_claim_ids"), list):
        verified_ids = {claim["id"] for claim in claim_ledger if claim.get("audit_status") == "verified"}
        for reference in revised["basis_claim_ids"]:
            add_check(section_checks, "revised_plan.claim." + str(reference),
                      "pass" if reference in verified_ids else "fail",
                      "依据引用已核验" if reference in verified_ids else "依据引用不是已核验 supported claim")
    material_failures = [record for record in inventory if record.get("kind") in ("pdf", "utf8_text") and record.get("status") != "extracted"]
    material_checks = []
    for record in material_failures:
        add_check(material_checks, "material." + str(record.get("source_path")), "fail", record.get("error", "材料未提取"),
                  failure_category=record.get("status"))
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
    hard_checks = domain_checks + claim_checks + section_checks + material_checks + dynamic_checks
    all_checks = domain_checks + [candidate_count] + [check for a in assessments for check in a["checks"]] + revised_assessment["checks"] + claim_checks + section_checks + material_checks + dynamic_checks
    failed_revised = [check for check in revised_assessment["checks"] if check["status"] == "fail"]
    blockers = [check for check in hard_checks if check["status"] == "fail"] + failed_revised
    complete = not blockers
    if unresolved_dynamic:
        complete = False
    failure_category = None
    if not complete:
        if material_failures:
            failure_category = "source_inability" if any(record.get("status") == "inability" for record in material_failures) else "source_extraction_failure"
        elif any(check.get("failure_category") == "missing_material" for check in input_checks):
            failure_category = "missing_material"
        else:
            failure_category = "audit_rejected_or_incomplete"
    validation = {
        "status": "passed" if complete else "failed",
        "failure_category": failure_category,
        "scope": "planning_and_arithmetic_only",
        "scientific_validation": "not_performed",
        "interpretation": "COMPLETE 仅表示规划与审计产物完整；不表示科学有效、湿实验批准、真实报价、预约或未来实测表现。",
        "candidate_count_check": candidate_count,
        "revised_plan_feasible": revised_assessment.get("feasible", False),
        "verified_supported_claims": verified_claims,
        "blockers": blockers,
        "checks": all_checks,
        "prospective_notice": "价格与预约字段来自输入合同，仅供本规划情景，不是供应商承诺。",
    }
    result["revised_plan"] = revised if isinstance(revised, dict) else placeholder("revised_plan", "缺失或类型错误")
    result["candidate_assessment"] = assessments + [revised_assessment]
    result["validation"] = validation
    result["status"] = "complete" if complete else "partial"
    uncertainty = spec.get("uncertainties", []) if isinstance(spec.get("uncertainties", []), list) else [md_value(spec.get("uncertainties"))]
    uncertainty = uncertainty + ["候选审计是确定性机器算术，不是科学证明或实测响应。", "未验证的命题保持 unknown；响应排序若无实测依据，不得声称最优。"]
    uncertainty += [record.get("source_path", "unknown") + ": " + record.get("error", "提取失败") for record in material_failures]
    result["uncertainty"] = uncertainty
    result["sources"] = inventory
    changes = [{"event": "verify", "detail": "已完成 domain/成本/期限/cross-constraint/来源定位审计。"}]
    if isinstance(spec.get("change_log"), list):
        changes.extend(spec["change_log"])
    changes.extend(spec.get("candidate_revisions", []) if isinstance(spec.get("candidate_revisions", []), list) else [])
    result["change_log"] = changes
    result["confirmation_items"] = spec.get("expert_confirmations", [])
    result["_ledger"] = {"completion_scope": "planning_and_arithmetic_artifacts" if complete else "partial",
                         "unresolved_dynamic_fields": unresolved_dynamic,
                         "failure_category": failure_category}
    write_json(work / "evidence_ledger.json", claim_ledger)
    write_json(output / "evidence_ledger.json", claim_ledger)
    write_json(work / "revised_plan.json", revised if isinstance(revised, dict) else {})
    write_json(output / "revised_plan.json", revised if isinstance(revised, dict) else {})
    write_text(output / "plan.md", render_plan(spec, revised_assessment))
    write_json(work / "validation.json", validation)
    write_json(output / "validation.json", validation)
    write_json(output / "sources.json", inventory)
    all_assessments = assessments + [revised_assessment]
    svg = render_svg(all_assessments, contract, bool(case.get("synthetic") or spec.get("synthetic")))
    write_text(output / "feasibility.svg", svg)
    write_text(work / "feasibility.svg", svg)
    write_json(output / "result.json", result)
    if complete:
        print(json.dumps({"event": "verify", "status": "complete", "feasible_candidates": sum(a["feasible"] for a in assessments),
                          "verified_claims": verified_claims, "result": str(output / "result.json")}, ensure_ascii=False))
        return 0
    category = failure_category
    print(json.dumps({"event": "verify", "status": "partial", "failure_category": category,
                      "blocker_count": len(blockers)}, ensure_ascii=False), file=sys.stderr)
    return 4


def build_parser():
    parser = argparse.ArgumentParser(description="Constraint ledger: source provenance + exact bounded-candidate audit")
    parser.add_argument("--version", action="version", version="constraint-ledger 1.0.0")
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
