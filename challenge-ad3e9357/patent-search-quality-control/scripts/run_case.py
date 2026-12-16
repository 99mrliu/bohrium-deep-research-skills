#!/usr/bin/env python3
"""Audit search-process records and emit a contract-safe result.json.

This tool does not search sources or verify source authenticity. It checks the
quality and completeness of records supplied in an optional runtime record;
without one, records embedded in case.json are supported for compatibility.
Exit codes are 0=ok, 2=partial, and 1=failed.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import copy
import hashlib
import json
import math
import os
import shlex
import time
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
MISSING = object()
SUCCESS_QUERY_STATES = {"completed", "empty"}
KNOWN_QUERY_STATES = SUCCESS_QUERY_STATES | {
    "planned",
    "permission_denied",
    "rate_limited",
    "interface_error",
    "timeout",
}
STATE_ALIASES = {
    "success": "completed",
    "complete": "completed",
    "no_results": "empty",
    "no_result": "empty",
    "rate_limit": "rate_limited",
    "ratelimited": "rate_limited",
    "permission": "permission_denied",
    "forbidden": "permission_denied",
    "error": "interface_error",
}
SCHEMA_KEYS = {
    "$ref",
    "type",
    "properties",
    "items",
    "required",
    "additionalProperties",
    "enum",
    "const",
    "default",
    "nullable",
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def text(value):
    return value if isinstance(value, str) else ""


def string_list(value):
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def unique(items):
    seen = set()
    answer = []
    for item in items:
        marker = json.dumps(item, ensure_ascii=False, sort_keys=True) if isinstance(item, (dict, list)) else item
        if marker not in seen:
            seen.add(marker)
            answer.append(item)
    return answer


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(temporary), str(path))


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(65536)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def base_result(case_id=""):
    return {
        "case_id": case_id,
        "status": "partial",
        "ok": False,
        "stage": "initialized",
        "example_type": "",
        "research_question": "",
        "scope": {},
        "queries": [],
        "candidates": [],
        "exclusions": [],
        "omissions": [],
        "conflicts": [],
        "coverage_matrix": {},
        "quality_gates": [],
        "sources": [],
        "materials": [],
        "task_record": {},
        "uncertainties": [],
        "limitations": [],
        "missing_fields": [],
        "defaulted_fields": [],
        "errors": [],
        "change_records": [],
        "summary": {},
        "contract_validation": {"valid": False, "errors": []},
    }


class RunState:
    def __init__(self, args):
        self.args = args
        self.started = time.monotonic()
        self.deadline = self.started + min(900, max(1, args.budget_seconds))
        self.work = Path(args.work)
        self.output = Path(args.output)
        self.checkpoints = self.work / "checkpoints"
        self.work.mkdir(parents=True, exist_ok=True)
        self.output.mkdir(parents=True, exist_ok=True)
        self.checkpoints.mkdir(parents=True, exist_ok=True)
        self.events = []
        self.result = base_result()
        self.data = self.result
        self.case = {}
        self.contract = {}
        self.fatal = False
        self.budget_recorded = False
        self.command = shlex.join(
            [
                "python3",
                "scripts/run_case.py",
                "--case",
                args.case,
                "--task",
                args.task,
                "--work",
                args.work,
                "--output",
                args.output,
            ]
            + (["--record", args.record] if args.record else [])
        )

    def note(self, stage, detail):
        self.events.append({"stage": stage, "at": utc_now(), "detail": detail})
        self.data["change_records"] = copy.deepcopy(self.events)

    def save(self, stage, detail, result=None):
        self.note(stage, detail)
        self.data["stage"] = stage
        self.data["change_records"] = copy.deepcopy(self.events)
        if self.contract:
            self.result, _, _ = project_result(self.data, self.contract)
        else:
            self.result = copy.deepcopy(self.data)
        sequence = len(self.events)
        checkpoint_name = "%03d-%s.json" % (sequence, stage.replace("_", "-"))
        write_json(
            self.checkpoints / checkpoint_name,
            {"stage": stage, "saved_at": utc_now(), "result": self.result},
        )
        write_json(self.output / "result.json", self.result)
        work_record = {
            "record_type": "search_quality_control_work_record",
            "example_type": self.data.get("example_type", ""),
            "case_id": self.data.get("case_id", ""),
            "tool_version": VERSION,
            "command": self.command,
            "inputs": {"case": self.args.case, "task": self.args.task},
            "work_directory": self.args.work,
            "output_file": str(Path(self.args.output) / "result.json"),
            "status": self.data.get("status", "partial"),
            "last_stage": stage,
            "last_checkpoint": str(Path("checkpoints") / checkpoint_name),
            "updated_at": utc_now(),
            "events": self.events,
        }
        write_json(self.work / "work_record.json", work_record)

    def check_budget(self):
        if time.monotonic() > self.deadline and not self.budget_recorded:
            self.budget_recorded = True
            self.data["limitations"].append("已达到运行时间预算；停止扩展，仅保存当前部分结果与校验状态。")
            self.data["uncertainties"].append("时间预算内未完成全部质量检查。")
            raise TimeoutError("quality-control time budget exhausted")


def normalize_queries(raw, errors):
    queries = []
    if not isinstance(raw, list):
        if raw is not None:
            errors.append("input:queries 不是数组，无法作为已执行查询处理。")
        return queries
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            errors.append("input:queries[%d] 不是对象，已保留异常且不计为查询。" % index)
            continue
        query = copy.deepcopy(item)
        query["query_id"] = text(item.get("query_id")) or "Q%03d" % index
        query["source"] = text(item.get("source"))
        query["query"] = text(item.get("query"))
        original_state = text(item.get("status")).lower()
        query["status"] = STATE_ALIASES.get(original_state, original_state or "planned")
        query["coverage_ids"] = string_list(item.get("coverage_ids"))
        query["error"] = text(item.get("error"))
        count = item.get("result_count")
        query["result_count"] = count if isinstance(count, int) and not isinstance(count, bool) and count >= 0 else None
        queries.append(query)
    return queries


def normalize_candidates(raw, errors):
    candidates = []
    if not isinstance(raw, list):
        if raw is not None:
            errors.append("input:candidates 不是数组，无法作为候选集处理。")
        return candidates
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            errors.append("input:candidates[%d] 不是对象，已保留异常且不计为候选。" % index)
            continue
        candidate = copy.deepcopy(item)
        candidate["candidate_id"] = text(item.get("candidate_id")) or "CAND%03d" % index
        candidate["title"] = text(item.get("title"))
        candidate["source"] = text(item.get("source"))
        candidate["locator"] = text(item.get("locator"))
        candidate["matched_query_ids"] = string_list(item.get("matched_query_ids"))
        candidate["coverage_ids"] = string_list(item.get("coverage_ids"))
        candidate["relevance"] = text(item.get("relevance") or item.get("rationale"))
        decision = text(item.get("decision")).lower()
        candidate["decision"] = decision if decision in {"included", "excluded", "pending"} else "pending"
        candidate["exclusion_reason"] = text(item.get("exclusion_reason"))
        candidate["missing_metadata"] = string_list(item.get("missing_metadata"))
        candidates.append(candidate)
    return candidates


def normalize_exclusions(case, candidates, errors):
    exclusions = []
    raw = case.get("exclusions", [])
    if not isinstance(raw, list):
        errors.append("input:exclusions 不是数组，按未提供排除记录处理。")
        raw = []
    seen_candidates = set()
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            errors.append("input:exclusions[%d] 不是对象，无法形成排除闭环。" % index)
            continue
        exclusion = copy.deepcopy(item)
        exclusion["exclusion_id"] = text(item.get("exclusion_id")) or "EX%03d" % index
        exclusion["candidate_id"] = text(item.get("candidate_id"))
        exclusion["coverage_ids"] = string_list(item.get("coverage_ids"))
        exclusion["query_ids"] = string_list(item.get("query_ids") or item.get("matched_query_ids"))
        exclusion["reason"] = text(item.get("reason") or item.get("exclusion_reason"))
        exclusions.append(exclusion)
        seen_candidates.add(exclusion["candidate_id"])
    for candidate in candidates:
        if candidate["decision"] == "excluded" and candidate["candidate_id"] not in seen_candidates:
            exclusions.append(
                {
                    "exclusion_id": "EX-AUTO-%s" % candidate["candidate_id"],
                    "candidate_id": candidate["candidate_id"],
                    "coverage_ids": candidate["coverage_ids"],
                    "query_ids": candidate["matched_query_ids"],
                    "reason": candidate["exclusion_reason"],
                    "derivation": "candidate.decision=excluded",
                }
            )
    return exclusions


def normalize_named_records(raw, prefix, errors):
    records = []
    if raw is None:
        return records
    if not isinstance(raw, list):
        errors.append("input:%s 不是数组，按未提供记录处理。" % prefix.lower())
        return records
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            errors.append("input:%s[%d] 不是对象，无法审计。" % (prefix.lower(), index))
            continue
        record = copy.deepcopy(item)
        key = "%s_id" % prefix.lower()
        record[key] = text(item.get(key)) or "%s%03d" % (prefix, index)
        records.append(record)
    return records


def coverage_requirements(case):
    scope = case.get("scope") if isinstance(case.get("scope"), dict) else {}
    raw = case.get("coverage_requirements", scope.get("required_coverage", []))
    requirements = []
    if isinstance(raw, list):
        for index, item in enumerate(raw, 1):
            if isinstance(item, str):
                requirements.append(
                    {"coverage_id": "COV%03d" % index, "requirement": item, "required": True}
                )
            elif isinstance(item, dict):
                requirements.append(
                    {
                        "coverage_id": text(item.get("coverage_id")) or "COV%03d" % index,
                        "requirement": text(item.get("requirement") or item.get("description")),
                        "required": item.get("required", True) is not False,
                    }
                )
    if not requirements:
        requirements.append(
            {
                "coverage_id": "C_UNDECLARED",
                "requirement": "",
                "required": True,
                "diagnostic": "未提供检索覆盖要求；此行不是新增检索范围。",
            }
        )
    return requirements


def audit_task(path):
    try:
        digest = file_digest(path)
        size = Path(path).stat().st_size
        return {"path": path, "available": True, "sha256": digest, "bytes": size}, []
    except FileNotFoundError:
        return {"path": path, "available": False, "error": "missing"}, ["任务材料 task.md 缺失。"]
    except PermissionError:
        return {"path": path, "available": False, "error": "permission_denied"}, ["任务材料 task.md 无读取权限。"]
    except OSError as exc:
        return {"path": path, "available": False, "error": type(exc).__name__}, ["任务材料 task.md 读取异常：%s。" % type(exc).__name__]


def audit_materials(raw, case_path):
    materials = []
    problems = []
    if raw is None:
        return materials, problems
    if not isinstance(raw, list):
        return materials, ["input:materials 不是数组，材料可用性未知。"]
    base = Path(case_path).parent
    for index, item in enumerate(raw, 1):
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            problems.append("input:materials[%d] 无效。" % index)
            continue
        record = copy.deepcopy(item)
        record["material_id"] = text(item.get("material_id")) or "M%03d" % index
        record["required"] = item.get("required", True) is not False
        display_path = text(item.get("path"))
        record["path"] = display_path
        record["content_reviewed"] = False
        if not display_path:
            record["available"] = False
            record["error"] = "missing_path"
            problems.append("材料 %s 缺少路径。" % record["material_id"])
            continue
        candidate = Path(display_path)
        if not candidate.is_absolute():
            candidate = base / candidate
        try:
            record["available"] = candidate.is_file()
            record["error"] = "" if record["available"] else "missing"
            if not record["available"]:
                problems.append("材料 %s 不存在或不是文件。" % record["material_id"])
        except PermissionError:
            record["available"] = False
            record["error"] = "permission_denied"
            problems.append("材料 %s 无访问权限。" % record["material_id"])
        except OSError as exc:
            record["available"] = False
            record["error"] = type(exc).__name__
            problems.append("材料 %s 检查异常：%s。" % (record["material_id"], type(exc).__name__))
        materials.append(record)
    return materials, problems


def add_automatic_omissions(omissions, requirements, queries):
    existing = {text(item.get("omission_id")) for item in omissions}
    for query in queries:
        if query["status"] in SUCCESS_QUERY_STATES:
            continue
        coverage_ids = query["coverage_ids"] or ["UNMAPPED"]
        for coverage_id in coverage_ids:
            omission_id = "O-AUTO-%s-%s" % (query["query_id"], coverage_id)
            if omission_id in existing:
                continue
            omissions.append(
                {
                    "omission_id": omission_id,
                    "coverage_id": coverage_id,
                    "reason": "查询 %s 状态为 %s，不能记为完成。" % (query["query_id"], query["status"]),
                    "status": "open",
                    "followup_query_ids": [],
                    "resolution": "",
                }
            )
            existing.add(omission_id)
    query_coverage = {cid for query in queries for cid in query["coverage_ids"]}
    for requirement in requirements:
        cid = requirement["coverage_id"]
        if cid not in query_coverage:
            omission_id = "O-AUTO-NOQUERY-%s" % cid
            if omission_id not in existing:
                omissions.append(
                    {
                        "omission_id": omission_id,
                        "coverage_id": cid,
                        "reason": "该覆盖要求没有关联查询。",
                        "status": "open",
                        "followup_query_ids": [],
                        "resolution": "",
                    }
                )
                existing.add(omission_id)
    return omissions


def build_sources(queries, candidates):
    names = unique([q["source"] for q in queries if q["source"]] + [c["source"] for c in candidates if c["source"]])
    sources = []
    for index, name in enumerate(names, 1):
        sources.append(
            {
                "source_id": "SRC%03d" % index,
                "name": name,
                "query_ids": [q["query_id"] for q in queries if q["source"] == name],
                "candidate_ids": [c["candidate_id"] for c in candidates if c["source"] == name],
                "versions": unique([text(q.get("source_version")) for q in queries if q["source"] == name and text(q.get("source_version"))]),
                "query_dates": unique([text(q.get("query_date")) for q in queries if q["source"] == name and text(q.get("query_date"))]),
                "verification": "traceability_only_not_authenticity_verification",
            }
        )
    return sources


def resolved_followups(omissions, coverage_id, successful_query_ids):
    followed = set()
    for omission in omissions:
        if text(omission.get("coverage_id")) != coverage_id or text(omission.get("status")) != "resolved":
            continue
        if not text(omission.get("resolution")):
            continue
        ids = set(string_list(omission.get("followup_query_ids")))
        if ids and ids.issubset(successful_query_ids):
            followed.update(ids)
    return followed


def build_coverage_matrix(requirements, queries, candidates, exclusions, omissions, conflicts):
    query_by_id = {q["query_id"]: q for q in queries}
    candidate_by_id = {c["candidate_id"]: c for c in candidates}
    successful_query_ids = {q["query_id"] for q in queries if q["status"] in SUCCESS_QUERY_STATES}
    rows = []
    mapped_ids = {r["coverage_id"] for r in requirements}
    if any(not q["coverage_ids"] for q in queries) or any(not c["coverage_ids"] for c in candidates):
        rows_requirements = requirements + [
            {"coverage_id": "UNMAPPED", "requirement": "未映射记录诊断行", "required": True, "diagnostic": True}
        ]
        mapped_ids.add("UNMAPPED")
    else:
        rows_requirements = requirements
    for requirement in rows_requirements:
        cid = requirement["coverage_id"]
        if cid == "UNMAPPED":
            qids = [q["query_id"] for q in queries if not q["coverage_ids"]]
            candidate_ids = [c["candidate_id"] for c in candidates if not c["coverage_ids"]]
        else:
            qids = [q["query_id"] for q in queries if cid in q["coverage_ids"]]
            candidate_ids = [c["candidate_id"] for c in candidates if cid in c["coverage_ids"]]
        exclusion_ids = [
            text(e.get("exclusion_id"))
            for e in exclusions
            if cid in string_list(e.get("coverage_ids"))
            or text(e.get("candidate_id")) in candidate_ids
        ]
        coverage_omissions = [o for o in omissions if text(o.get("coverage_id")) == cid]
        open_omissions = [o for o in coverage_omissions if text(o.get("status")) != "resolved"]
        resolved = resolved_followups(omissions, cid, successful_query_ids)
        failed = [
            qid
            for qid in qids
            if query_by_id[qid]["status"] not in SUCCESS_QUERY_STATES and qid not in resolved
        ]
        pending = [c for c in candidate_ids if candidate_by_id[c]["decision"] == "pending"]
        unresolved_conflicts = [
            text(c.get("conflict_id"))
            for c in conflicts
            if text(c.get("status")) != "resolved"
            and (text(c.get("coverage_id")) == cid or text(c.get("candidate_id")) in candidate_ids)
        ]
        successful = [qid for qid in qids if qid in successful_query_ids]
        gaps = []
        if not successful:
            gaps.append("无成功执行的关联查询")
        if failed:
            gaps.append("存在未补救查询异常或未执行查询")
        if pending:
            gaps.append("存在待定候选")
        if open_omissions:
            gaps.append("存在开放遗漏")
        if unresolved_conflicts:
            gaps.append("存在未解决冲突")
        if not successful and not candidate_ids:
            state = "uncovered"
        elif gaps:
            state = "partial"
        else:
            state = "covered"
        rows.append(
            {
                "coverage_id": cid,
                "requirement": requirement.get("requirement", ""),
                "required": requirement.get("required", True),
                "query_ids": qids,
                "successful_query_ids": successful,
                "candidate_ids": candidate_ids,
                "included_candidate_ids": [c for c in candidate_ids if candidate_by_id[c]["decision"] == "included"],
                "exclusion_ids": exclusion_ids,
                "omission_ids": [text(o.get("omission_id")) for o in coverage_omissions],
                "conflict_ids": unresolved_conflicts,
                "status": state,
                "gaps": gaps,
                "next_action": "补充或修复查询并关联证据" if state != "covered" else "",
            }
        )
    query_rows = [
        {
            "query_id": q["query_id"],
            "coverage_ids": q["coverage_ids"] or ["UNMAPPED"],
            "status": q["status"],
            "candidate_ids": [c["candidate_id"] for c in candidates if q["query_id"] in c["matched_query_ids"]],
        }
        for q in queries
    ]
    candidate_rows = [
        {
            "candidate_id": c["candidate_id"],
            "coverage_ids": c["coverage_ids"] or ["UNMAPPED"],
            "matched_query_ids": c["matched_query_ids"],
            "decision": c["decision"],
        }
        for c in candidates
    ]
    exclusion_rows = []
    for exclusion in exclusions:
        candidate = candidate_by_id.get(text(exclusion.get("candidate_id")), {})
        coverage_ids = string_list(exclusion.get("coverage_ids")) or string_list(candidate.get("coverage_ids")) or ["UNMAPPED"]
        exclusion_rows.append(
            {
                "exclusion_id": text(exclusion.get("exclusion_id")),
                "candidate_id": text(exclusion.get("candidate_id")),
                "coverage_ids": coverage_ids,
                "reason_recorded": bool(text(exclusion.get("reason"))),
            }
        )
    omission_rows = []
    for omission in omissions:
        followups = string_list(omission.get("followup_query_ids"))
        omission_rows.append(
            {
                "omission_id": text(omission.get("omission_id")),
                "coverage_id": text(omission.get("coverage_id")) or "UNMAPPED",
                "status": text(omission.get("status")) or "open",
                "reason": text(omission.get("reason")),
                "followup_query_ids": followups,
                "followup_statuses": {qid: query_by_id[qid]["status"] for qid in followups if qid in query_by_id},
                "resolution": text(omission.get("resolution")),
            }
        )
    return {
        "obligations": rows,
        "query_coverage": query_rows,
        "candidate_coverage": candidate_rows,
        "exclusion_coverage": exclusion_rows,
        "omission_coverage": omission_rows,
    }


def gate(gate_id, name, findings):
    return {
        "gate_id": gate_id,
        "name": name,
        "status": "fail" if findings else "pass",
        "findings": findings,
    }


def process_gates(state, task_record, requirements):
    case = state.case
    queries = state.data["queries"]
    candidates = state.data["candidates"]
    exclusions = state.data["exclusions"]
    omissions = state.data["omissions"]
    conflicts = state.data["conflicts"]
    matrix = state.data["coverage_matrix"]
    qids = {q["query_id"] for q in queries}
    cids = {c["candidate_id"] for c in candidates}
    coverage_ids = {r["coverage_id"] for r in requirements}
    gates = []
    findings = []
    if not state.data["case_id"]:
        findings.append("case_id 缺失")
    if not isinstance(state.contract, dict) or not state.contract:
        findings.append("output_contract 缺失或不是非空对象")
    gates.append(gate("G1", "案例标识与输出契约", findings))

    findings = list(state.data["missing_fields"])
    if not state.data["research_question"]:
        findings.append("research_question 缺失")
    if not task_record.get("available"):
        findings.append("task.md 不可用")
    if any(not m.get("available") for m in state.data["materials"]):
        findings.append("一项或多项材料不可用")
    if any(r["coverage_id"] == "C_UNDECLARED" for r in requirements):
        findings.append("未声明覆盖要求")
    gates.append(gate("G2", "任务、材料与范围完整性", unique(findings)))

    findings = []
    if not queries:
        findings.append("没有查询记录，不能证明已检索")
    for query in queries:
        if not query["source"] or not query["query"]:
            findings.append("%s 缺少 source 或 query" % query["query_id"])
        if query["status"] not in KNOWN_QUERY_STATES:
            findings.append("%s 使用未知状态 %s" % (query["query_id"], query["status"]))
        elif query["status"] not in SUCCESS_QUERY_STATES:
            findings.append("%s 未完成：%s" % (query["query_id"], query["status"]))
        if not query["coverage_ids"]:
            findings.append("%s 未映射覆盖要求" % query["query_id"])
        unknown = set(query["coverage_ids"]) - coverage_ids
        if unknown:
            findings.append("%s 引用了未知覆盖标识" % query["query_id"])
        linked = [c for c in candidates if query["query_id"] in c["matched_query_ids"]]
        if (query["status"] == "empty" or query["result_count"] == 0) and linked:
            findings.append("%s 声明零命中却关联候选" % query["query_id"])
    gates.append(gate("G3", "查询执行与状态真实性", findings))

    findings = []
    for candidate in candidates:
        cid = candidate["candidate_id"]
        for field in ("title", "source", "locator", "relevance"):
            if not candidate[field]:
                findings.append("%s 缺少 %s" % (cid, field))
        if candidate["decision"] == "pending":
            findings.append("%s 决策待定" % cid)
        if not candidate["matched_query_ids"]:
            findings.append("%s 没有关联查询" % cid)
        unknown_queries = set(candidate["matched_query_ids"]) - qids
        if unknown_queries:
            findings.append("%s 引用了未知查询" % cid)
        if not candidate["coverage_ids"]:
            findings.append("%s 未映射覆盖要求" % cid)
        if set(candidate["coverage_ids"]) - coverage_ids:
            findings.append("%s 引用了未知覆盖标识" % cid)
        if candidate["missing_metadata"]:
            findings.append("%s 缺少元数据：%s" % (cid, ",".join(candidate["missing_metadata"])))
    gates.append(gate("G4", "候选可追溯性与决策", findings))

    findings = []
    for exclusion in exclusions:
        eid = text(exclusion.get("exclusion_id"))
        if not text(exclusion.get("reason")):
            findings.append("%s 缺少排除理由" % eid)
        if text(exclusion.get("candidate_id")) not in cids:
            findings.append("%s 未关联有效候选" % eid)
        unknown_queries = set(string_list(exclusion.get("query_ids"))) - qids
        if unknown_queries:
            findings.append("%s 引用了未知查询" % eid)
    included_excluded = [c["candidate_id"] for c in candidates if c["decision"] == "included" and any(e.get("candidate_id") == c["candidate_id"] for e in exclusions)]
    if included_excluded:
        findings.append("纳入候选同时存在排除记录：%s" % ",".join(included_excluded))
    gates.append(gate("G5", "排除理由与反向一致性", findings))

    findings = []
    for row in matrix["obligations"]:
        if row["required"] and row["status"] != "covered":
            findings.append("%s 覆盖状态为 %s" % (row["coverage_id"], row["status"]))
    for omission in omissions:
        oid = text(omission.get("omission_id"))
        status = text(omission.get("status")) or "open"
        if status != "resolved":
            findings.append("%s 遗漏未关闭" % oid)
        elif not text(omission.get("resolution")):
            findings.append("%s 缺少关闭依据" % oid)
        followups = string_list(omission.get("followup_query_ids"))
        unknown = set(followups) - qids
        if unknown:
            findings.append("%s 关闭动作引用未知查询" % oid)
        elif status == "resolved" and followups and not set(followups).issubset({q["query_id"] for q in queries if q["status"] in SUCCESS_QUERY_STATES}):
            findings.append("%s 的后续查询未成功完成" % oid)
    gates.append(gate("G6", "覆盖与遗漏闭环", findings))

    findings = []
    for conflict in conflicts:
        cid = text(conflict.get("conflict_id"))
        if not text(conflict.get("description")):
            findings.append("%s 缺少冲突说明" % cid)
        if text(conflict.get("status")) != "resolved":
            findings.append("%s 冲突未解决" % cid)
        elif not text(conflict.get("resolution")):
            findings.append("%s 缺少冲突解决依据" % cid)
    gates.append(gate("G7", "冲突披露与解决", findings))
    return gates


def resolve_ref(spec, root):
    if not isinstance(spec, dict) or "$ref" not in spec:
        return spec
    reference = spec.get("$ref")
    if not isinstance(reference, str) or not reference.startswith("#/"):
        return spec
    target = root
    for token in reference[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or token not in target:
            return spec
        target = target[token]
    merged = copy.deepcopy(target)
    for key, value in spec.items():
        if key != "$ref":
            merged[key] = value
    return merged


def semantic_child(semantic, key, path):
    if not isinstance(semantic, dict):
        return MISSING
    if key in semantic:
        return semantic[key]
    aliases = {
        "run_status": "status",
        "search_queries": "queries",
        "search_results": "candidates",
        "results": "candidates",
        "documents": "candidates",
        "excluded": "exclusions",
        "gaps": "omissions",
        "uncertainty": "uncertainties",
        "change_log": "change_records",
    }
    alias = aliases.get(key)
    if alias in semantic:
        return semantic[alias]
    if path == "$" and key in {"id", "caseId"}:
        return semantic.get("case_id", MISSING)
    return MISSING


def schema_type(spec, semantic=MISSING):
    declared = spec.get("type")
    if isinstance(declared, list):
        if semantic is None and "null" in declared:
            return "null"
        non_null = [item for item in declared if item != "null"]
        return non_null[0] if non_null else "null"
    if isinstance(declared, str):
        return declared
    if "properties" in spec:
        return "object"
    if "items" in spec:
        return "array"
    for key in ("const", "default"):
        if key in spec:
            value = spec[key]
            if value is None:
                return "null"
            if isinstance(value, bool):
                return "boolean"
            if isinstance(value, str):
                return "string"
            if isinstance(value, int):
                return "integer"
            if isinstance(value, float):
                return "number"
            if isinstance(value, list):
                return "array"
            if isinstance(value, dict):
                return "object"
    if isinstance(spec.get("enum"), list) and spec["enum"]:
        return schema_type({"default": spec["enum"][0]})
    if semantic is not MISSING and semantic is not None:
        if isinstance(semantic, bool):
            return "boolean"
        if isinstance(semantic, str):
            return "string"
        if isinstance(semantic, int):
            return "integer"
        if isinstance(semantic, float):
            return "number"
        if isinstance(semantic, list):
            return "array"
        if isinstance(semantic, dict):
            return "object"
    return "null"


def default_value(kind, spec):
    if "const" in spec:
        return copy.deepcopy(spec["const"])
    if isinstance(spec.get("enum"), list) and spec["enum"]:
        return copy.deepcopy(spec["enum"][0])
    return {
        "object": {},
        "array": [],
        "string": "",
        "integer": 0,
        "number": 0,
        "boolean": False,
        "null": None,
    }.get(kind)


def coerce_scalar(value, kind, spec):
    if kind == "null":
        return None if value is None else MISSING
    if kind == "string":
        answer = value if isinstance(value, str) else MISSING
    elif kind == "boolean":
        answer = value if isinstance(value, bool) else MISSING
    elif kind == "integer":
        answer = value if isinstance(value, int) and not isinstance(value, bool) else MISSING
    elif kind == "number":
        answer = value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else MISSING
    else:
        answer = MISSING
    if answer is not MISSING and isinstance(spec.get("enum"), list) and answer not in spec["enum"]:
        return MISSING
    if answer is not MISSING and "const" in spec and answer != spec["const"]:
        return MISSING
    return answer


def build_value(spec, semantic, path, root, missing, defaulted):
    spec = resolve_ref(spec if isinstance(spec, dict) else {}, root)
    if not isinstance(spec, dict):
        spec = {}
    plain_template = isinstance(spec, dict) and bool(spec) and not (set(spec) & SCHEMA_KEYS)
    if plain_template:
        spec = {"type": "object", "properties": spec, "required": list(spec)}
    if semantic is MISSING and "default" in spec:
        defaulted.append(path)
        semantic = copy.deepcopy(spec["default"])
    kind = schema_type(spec, semantic)
    if kind == "object":
        properties = spec.get("properties", {})
        if not isinstance(properties, dict):
            properties = {}
        if not properties:
            if isinstance(semantic, dict):
                return copy.deepcopy(semantic)
            missing.append(path)
            return {}
        source = semantic if isinstance(semantic, dict) else {}
        answer = {}
        for key, child_spec in properties.items():
            child = semantic_child(source, key, path)
            answer[key] = build_value(child_spec, child, path + "." + key, root, missing, defaulted)
        if spec.get("additionalProperties") is True and isinstance(semantic, dict):
            for key, value in semantic.items():
                if key not in answer:
                    answer[key] = copy.deepcopy(value)
        return answer
    if kind == "array":
        if not isinstance(semantic, list):
            missing.append(path)
            return []
        item_spec = spec.get("items", MISSING)
        if item_spec is MISSING:
            return copy.deepcopy(semantic)
        return [build_value(item_spec, item, "%s[%d]" % (path, index), root, missing, defaulted) for index, item in enumerate(semantic)]
    if semantic is MISSING:
        missing.append(path)
        return default_value(kind, spec)
    answer = coerce_scalar(semantic, kind, spec)
    if answer is MISSING:
        missing.append(path)
        return default_value(kind, spec)
    return answer


def project_result(base, contract):
    missing = []
    defaulted = []
    projected = build_value(contract, base, "$", contract, missing, defaulted)
    if not isinstance(projected, dict):
        projected = {"case_id": base.get("case_id", "")}
    strict = isinstance(contract, dict) and contract.get("additionalProperties") is False
    if strict:
        result = projected
        result["case_id"] = base.get("case_id", "")
    else:
        result = copy.deepcopy(base)
        result.update(projected)
        result["case_id"] = base.get("case_id", "")
    return result, unique(missing), unique(defaulted)


def type_matches(value, kind):
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        return isinstance(value, list)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if kind == "null":
        return value is None
    return True


def validate_value(value, spec, path, root, errors):
    spec = resolve_ref(spec if isinstance(spec, dict) else {}, root)
    if not isinstance(spec, dict):
        return
    if spec and not (set(spec) & SCHEMA_KEYS):
        spec = {"type": "object", "properties": spec, "required": list(spec)}
    declared = spec.get("type")
    kinds = declared if isinstance(declared, list) else [schema_type(spec, value)]
    if not any(type_matches(value, kind) for kind in kinds):
        errors.append("%s 类型应为 %s" % (path, "/".join(kinds)))
        return
    if "const" in spec and value != spec["const"]:
        errors.append("%s 不等于 const" % path)
    if isinstance(spec.get("enum"), list) and value not in spec["enum"]:
        errors.append("%s 不在 enum 中" % path)
    if isinstance(value, dict):
        properties = spec.get("properties", {})
        if isinstance(properties, dict):
            for key, child_spec in properties.items():
                if key not in value:
                    errors.append("%s 缺少字段 %s" % (path, key))
                else:
                    validate_value(value[key], child_spec, path + "." + key, root, errors)
        for key in spec.get("required", []) if isinstance(spec.get("required", []), list) else []:
            if key not in value:
                errors.append("%s 缺少必需字段 %s" % (path, key))
        if spec.get("additionalProperties") is False and isinstance(properties, dict):
            for key in value:
                if key not in properties and not (path == "$" and key == "case_id"):
                    errors.append("%s 含未声明字段 %s" % (path, key))
    if isinstance(value, list) and "items" in spec:
        for index, item in enumerate(value):
            validate_value(item, spec["items"], "%s[%d]" % (path, index), root, errors)


def validate_contract(result, contract):
    errors = []
    if "case_id" not in result:
        errors.append("$ 缺少强制字段 case_id")
    validate_value(result, contract, "$", contract, errors)
    return unique(errors)


def limitations_from_gates(gates):
    limitations = []
    for item in gates:
        if item["status"] == "fail":
            limitations.append("%s %s：%s" % (item["gate_id"], item["name"], "；".join(item["findings"])))
    return limitations


def finalize(state, gates, contract_missing, defaulted):
    draft, draft_missing, draft_defaulted = project_result(state.data, state.contract)
    contract_missing = unique(contract_missing + draft_missing)
    defaulted = unique(defaulted + draft_defaulted)
    structural_errors = validate_contract(draft, state.contract) if state.contract else ["output_contract 不可用"]
    findings = []
    if contract_missing:
        findings.append("未填契约字段：" + ", ".join(contract_missing))
    if defaulted:
        findings.append("使用契约默认值但未由实际记录填充：" + ", ".join(defaulted))
    if structural_errors:
        findings.extend(structural_errors)
    gates = [item for item in gates if item.get("gate_id") != "G8"]
    gates.append(gate("G8", "最终契约镜像与类型校验", unique(findings)))
    state.data["quality_gates"] = gates
    if state.fatal:
        status = "failed"
    elif any(item["status"] == "fail" for item in gates):
        status = "partial"
    else:
        status = "ok"
    state.data["status"] = status
    state.data["ok"] = status == "ok"
    state.data["missing_fields"] = unique(state.data["missing_fields"] + contract_missing)
    state.data["defaulted_fields"] = unique(state.data["defaulted_fields"] + defaulted)
    state.data["limitations"] = unique(state.data["limitations"] + limitations_from_gates(gates))
    state.data["summary"]["status"] = status
    state.data["summary"]["failed_gate_ids"] = [g["gate_id"] for g in gates if g["status"] == "fail"]
    state.data["contract_validation"] = {
        "valid": not structural_errors,
        "errors": structural_errors,
        "missing_fields": contract_missing,
        "defaulted_fields": defaulted,
        "checked_at": utc_now(),
    }
    projected, missing_again, defaulted_again = project_result(state.data, state.contract)
    final_errors = validate_contract(projected, state.contract) if state.contract else ["output_contract 不可用"]
    state.data["contract_validation"] = {
        "valid": not final_errors,
        "errors": final_errors,
        "missing_fields": missing_again,
        "defaulted_fields": defaulted_again,
        "checked_at": utc_now(),
    }
    state.save("final_validated", "已保存最终状态与递归契约校验结果")
    if status == "ok":
        return 0
    if status == "partial":
        return 2
    return 1


def merge_runtime_record(case, record):
    """Overlay observed work without permitting identity/contract replacement."""
    if not isinstance(record, dict):
        raise ValueError("runtime record root must be an object")
    allowed = {
        "research_question", "scope", "coverage_requirements", "queries",
        "candidates", "exclusions", "omissions", "conflicts", "materials",
        "example_type",
    }
    merged = copy.deepcopy(case)
    for key in allowed:
        if key in record:
            merged[key] = copy.deepcopy(record[key])
    for key in ("case_id", "id", "output_contract"):
        if key in record and record[key] != case.get(key):
            raise ValueError("runtime record must not replace %s" % key)
    return merged


def run(args):
    state = RunState(args)
    state.save("initialized", "已尽早保存 partial 骨架；尚未声明检索完成")
    try:
        state.check_budget()
        state.case = read_json(args.case)
        if not isinstance(state.case, dict):
            raise ValueError("case.json 根节点必须是对象")
        if args.record:
            state.case = merge_runtime_record(state.case, read_json(args.record))
        state.data["case_id"] = text(state.case.get("case_id") or state.case.get("id"))
        state.data["example_type"] = text(state.case.get("example_type"))
        state.data["research_question"] = text(state.case.get("research_question"))
        state.data["scope"] = copy.deepcopy(state.case.get("scope")) if isinstance(state.case.get("scope"), dict) else {}
        state.contract = state.case.get("output_contract")
        if not state.data["case_id"]:
            state.fatal = True
            state.data["errors"].append("case_id 缺失，不能建立案例交付标识。")
            state.data["missing_fields"].append("input:case_id")
        if not isinstance(state.contract, dict) or not state.contract:
            state.fatal = True
            state.data["errors"].append("output_contract 缺失或不是非空对象，无法镜像最终契约。")
            state.data["missing_fields"].append("input:output_contract")
            state.contract = {"type": "object", "properties": {"case_id": {"type": "string"}, "status": {"type": "string"}}, "required": ["case_id", "status"], "additionalProperties": True}
        task_record, task_problems = audit_task(args.task)
        state.data["task_record"] = task_record
        state.data["limitations"].extend(task_problems)
        if not task_record.get("available"):
            state.data["missing_fields"].append("input:task.md")
        if not state.data["research_question"]:
            state.data["missing_fields"].append("input:research_question")
        if "queries" not in state.case:
            state.data["missing_fields"].append("input:queries")
        if "candidates" not in state.case:
            state.data["missing_fields"].append("input:candidates")
        materials, material_problems = audit_materials(state.case.get("materials"), args.case)
        state.data["materials"] = materials
        state.data["limitations"].extend(material_problems)
        if material_problems:
            state.data["missing_fields"].append("input:materials")
        state.data["queries"] = normalize_queries(state.case.get("queries"), state.data["errors"])
        state.data["candidates"] = normalize_candidates(state.case.get("candidates"), state.data["errors"])
        state.data["exclusions"] = normalize_exclusions(state.case, state.data["candidates"], state.data["errors"])
        state.data["omissions"] = normalize_named_records(state.case.get("omissions"), "OMISSION", state.data["errors"])
        state.data["conflicts"] = normalize_named_records(state.case.get("conflicts"), "CONFLICT", state.data["errors"])
        for query in state.data["queries"]:
            if query["status"] == "empty":
                state.data["uncertainties"].append("%s 零命中仅适用于所记录的来源、检索式与条件，不证明文献不存在。" % query["query_id"])
            elif query["status"] not in SUCCESS_QUERY_STATES:
                state.data["uncertainties"].append("%s 未成功执行（%s）：%s" % (query["query_id"], query["status"], query["error"] or "未提供异常细节"))
        for candidate in state.data["candidates"]:
            if candidate["missing_metadata"]:
                state.data["uncertainties"].append("%s 元数据缺失：%s" % (candidate["candidate_id"], ", ".join(candidate["missing_metadata"])))
        requirements = coverage_requirements(state.case)
        if any(r["coverage_id"] == "C_UNDECLARED" for r in requirements):
            state.data["missing_fields"].append("input:coverage_requirements")
        state.data["omissions"] = add_automatic_omissions(state.data["omissions"], requirements, state.data["queries"])
        state.data["sources"] = build_sources(state.data["queries"], state.data["candidates"])
        state.data["summary"] = {
            "query_count": len(state.data["queries"]),
            "candidate_count": len(state.data["candidates"]),
            "exclusion_count": len(state.data["exclusions"]),
            "omission_count": len(state.data["omissions"]),
            "conflict_count": len(state.data["conflicts"]),
        }
        projected, _, _ = project_result(state.data, state.contract)
        state.save("inputs_loaded", "已读取实际输入并镜像契约；异常与材料状态已登记", projected)

        state.check_budget()
        state.data["coverage_matrix"] = build_coverage_matrix(
            requirements,
            state.data["queries"],
            state.data["candidates"],
            state.data["exclusions"],
            state.data["omissions"],
            state.data["conflicts"],
        )
        projected, _, _ = project_result(state.data, state.contract)
        state.save("coverage_built", "已建立查询、候选、排除与遗漏覆盖矩阵", projected)

        state.check_budget()
        gates = process_gates(state, task_record, requirements)
        state.data["quality_gates"] = gates
        projected, _, _ = project_result(state.data, state.contract)
        state.save("quality_evaluated", "已执行输入至冲突质量门，未通过项保持 partial", projected)

        state.check_budget()
        projected, contract_missing, defaulted = project_result(state.data, state.contract)
        return finalize(state, gates, contract_missing, defaulted)
    except TimeoutError as exc:
        state.data["errors"].append(str(exc))
        gates = state.data.get("quality_gates", [])
        projected, missing, defaulted = project_result(state.data, state.contract)
        return finalize(state, gates, missing, defaulted)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        state.fatal = True
        state.data["status"] = "failed"
        state.data["ok"] = False
        state.data["errors"].append("输入或运行失败：%s: %s" % (type(exc).__name__, str(exc)))
        if not state.contract:
            state.contract = {"type": "object", "properties": {"case_id": {"type": "string"}, "status": {"type": "string"}, "errors": {"type": "array"}}, "additionalProperties": True}
        projected, missing, defaulted = project_result(state.data, state.contract)
        return finalize(state, state.data.get("quality_gates", []), missing, defaulted)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="input case.json path")
    parser.add_argument("--task", required=True, help="input task.md path")
    parser.add_argument("--work", required=True, help="checkpoint/work directory")
    parser.add_argument("--output", required=True, help="final output directory")
    parser.add_argument("--record", help="agent-maintained runtime JSON record; case identity and contract remain read-only")
    parser.add_argument("--budget-seconds", type=int, default=900, help="soft run budget, capped at 900 seconds")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        code = run(args)
    except Exception as exc:  # Last-resort nonzero failure; earlier checkpoints remain.
        print("fatal: %s: %s" % (type(exc).__name__, str(exc)), file=sys.stderr)
        return 1
    result_path = Path(args.output) / "result.json"
    print("status=%s result=%s" % ("ok" if code == 0 else "partial" if code == 2 else "failed", result_path))
    return code


if __name__ == "__main__":
    sys.exit(main())
