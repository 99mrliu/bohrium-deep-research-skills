#!/usr/bin/env python3
"""Deterministic provenance audit for patent/literature search work records."""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

TEXT_SUFFIXES = {".txt", ".md", ".json", ".jsonl", ".csv", ".tsv", ".xml", ".html"}
ROLES = {"official_register", "official_facsimile", "publisher", "index", "aggregator", "user_material", "other"}
ACCESS = {"green", "yellow", "red"}
STATUSES = {"ok", "partial", "failed"}


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(root):
    root = Path(root).resolve()
    records = []
    for path in sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: str(p)):
        relative = path.relative_to(root).as_posix()
        if "/work/" in "/" + relative or "/output/" in "/" + relative:
            continue
        records.append({"path": relative, "bytes": path.stat().st_size, "sha256": sha256(path)})
    return records


def contract_properties(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        return {str(name): {} for name in contract}
    if not isinstance(contract, dict):
        return {}
    if isinstance(contract.get("properties"), dict):
        return contract["properties"]
    if isinstance(contract.get("fields"), dict):
        return contract["fields"]
    if isinstance(contract.get("fields"), list):
        answer = {}
        for item in contract["fields"]:
            if isinstance(item, str):
                answer[item] = {}
            elif isinstance(item, dict) and item.get("name"):
                answer[str(item["name"])] = item
        return answer
    reserved = {"title", "description", "type", "required", "additionalProperties", "$schema"}
    return {key: value if isinstance(value, dict) else {} for key, value in contract.items() if key not in reserved}


def default_for(schema):
    if not isinstance(schema, dict):
        return None
    if "default" in schema:
        return schema["default"]
    if "const" in schema:
        return schema["const"]
    if isinstance(schema.get("enum"), list) and len(schema["enum"]) == 1:
        return schema["enum"][0]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "null")
    if kind == "object" or "properties" in schema:
        return {key: default_for(value) for key, value in schema.get("properties", {}).items()}
    if kind == "array":
        return []
    if kind == "boolean":
        return None
    return None


def normalized_name(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def semantic_value(name, schema, data):
    key = normalized_name(name)
    aliases = {
        "candidates": {"candidates", "results", "records", "documents", "searchresults", "candidatedocuments", "literature"},
        "queries": {"queries", "searchqueries", "querylog", "searchstrategy", "searchhistory"},
        "families": {"families", "patentfamilies", "familygroups", "familyanalysis"},
        "legal_status": {"legalstatus", "legalstatuses", "statusassessments", "legalstatusanalysis"},
        "claims": {"claims", "claimversions", "claimanalysis", "claimscope"},
        "evidence": {"evidence", "evidencerecords", "evidenceledger", "citations"},
        "uncertainty": {"uncertainty", "uncertainties", "limitations", "warnings"},
        "changes": {"changerecords", "changes", "changelog", "revisionrecords"},
        "omissions": {"omissions", "coveragegaps", "misseditems", "omissionstatement"},
        "summary": {"summary", "abstract", "conclusion"},
    }
    for target, names in aliases.items():
        if key in names:
            return data[target]
    return default_for(schema)


def empty_record(case_id, sources):
    return {
        "synthetic_example": False,
        "case_id": case_id,
        "scope": {"research_question": None, "jurisdictions": [], "date_limits": [], "required_claim_versions": []},
        "queries": [],
        "candidates": [],
        "evidence": [],
        "families": [],
        "legal_status": [],
        "claims": [],
        "omissions": [],
        "uncertainty": ["骨架已建立；实际检索、筛选和证据尚未写入。"],
        "change_records": [{"at": utc_now(), "change": "initialized", "reason": "先保存可交付的部分结果"}],
        "sources": sources,
    }


def type_matches(value, schema):
    if not isinstance(schema, dict) or value is None:
        return True
    kind = schema.get("type")
    if isinstance(kind, list):
        return any(type_matches(value, dict(schema, type=item)) for item in kind)
    checks = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float), "null": type(None)}
    if kind in checks:
        if kind in {"integer", "number"} and isinstance(value, bool):
            return False
        return isinstance(value, checks[kind])
    return True


def build_result(case, record, status, uncertainties):
    case_id = case.get("case_id")
    summary = "纳入 %d 条，排除 %d 条，待定 %d 条；登记 %d 条查询。" % (
        sum(c.get("screening", {}).get("decision") == "include" for c in record.get("candidates", [])),
        sum(c.get("screening", {}).get("decision") == "exclude" for c in record.get("candidates", [])),
        sum(c.get("screening", {}).get("decision") == "uncertain" for c in record.get("candidates", [])),
        len(record.get("queries", [])),
    )
    data = {
        "candidates": record.get("candidates", []), "queries": record.get("queries", []),
        "families": record.get("families", []), "legal_status": record.get("legal_status", []),
        "claims": record.get("claims", []), "evidence": record.get("evidence", []),
        "uncertainty": uncertainties, "changes": record.get("change_records", []),
        "omissions": record.get("omissions", []), "summary": summary,
        "coverage_requirements": record.get("coverage_requirements", []),
        "coverage_matrix": record.get("coverage_matrix", []),
        "dedup_report": record.get("dedup_report", []),
    }
    result = {
        "case_id": case_id, "status": status, "sources": record.get("sources", []),
        "uncertainty": uncertainties, "change_records": record.get("change_records", []),
        "candidates": data["candidates"], "search_queries": data["queries"],
        "patent_families": data["families"], "legal_status": data["legal_status"],
        "claim_versions": data["claims"], "evidence": data["evidence"],
        "omissions": data["omissions"], "summary": summary,
        "coverage_requirements": data["coverage_requirements"],
        "coverage_matrix": data["coverage_matrix"], "dedup_report": data["dedup_report"],
        "scope": record.get("scope", {}), "synthetic_example": bool(record.get("synthetic_example", False)),
    }
    for name, schema in contract_properties(case).items():
        if name == "case_id":
            result[name] = case_id
        elif name == "status":
            result[name] = status
        elif name == "sources":
            result[name] = record.get("sources", [])
        elif name not in result:
            result[name] = semantic_value(name, schema, data)
        if not type_matches(result.get(name), schema):
            uncertainties.append("契约字段 %s 的实际类型与声明不一致。" % name)
    required = case.get("output_contract", {}).get("required", []) if isinstance(case.get("output_contract"), dict) else []
    for name in required:
        if result.get(name) is None:
            uncertainties.append("必需契约字段 %s 无证据可填，保留 null。" % name)
    return result


def get_text(evidence, input_root, work):
    extraction = evidence.get("extraction", {}).get("text_path")
    if evidence.get("source_base") == "work":
        path = (work / evidence.get("source_path", "")).resolve()
        base = work.resolve()
    elif extraction:
        path = (work / extraction).resolve()
        base = work.resolve()
    else:
        path = (input_root / evidence.get("source_path", "")).resolve()
        base = input_root.resolve()
    try:
        path.relative_to(base)
    except ValueError:
        return None, "文本路径越出允许根目录"
    if not path.is_file():
        return None, "来源或提取文本不存在"
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return None, "原件不是可直接复核的文本；需提供 extraction.text_path"
    try:
        return path.read_text(encoding="utf-8"), None
    except UnicodeDecodeError:
        return None, "文本不是 UTF-8，未进行猜测解码"


def audit(case, record, input_root, work):
    issues = list(record.get("uncertainty", []))
    if not case.get("case_id"):
        issues.append("case.json 缺少 case_id。")
    if record.get("case_id") != case.get("case_id"):
        issues.append("工作记录 case_id 与输入不一致。")
    sources = {item["path"]: item for item in record.get("sources", []) if isinstance(item, dict) and item.get("path")}
    evidence_list = record.get("evidence", [])
    evidence = {}
    evidence_by_candidate = {}
    evidence_by_query = {}
    for item in evidence_list:
        eid = item.get("evidence_id")
        if not eid or eid in evidence:
            issues.append("证据 ID 缺失或重复：%s。" % eid)
            continue
        evidence[eid] = item
        if item.get("candidate_id"):
            evidence_by_candidate.setdefault(item["candidate_id"], []).append(eid)
        if item.get("query_id"):
            evidence_by_query.setdefault(item["query_id"], []).append(eid)
        source_path = item.get("source_path")
        if source_path not in sources:
            issues.append("%s 的来源未登记：%s。" % (eid, source_path))
            continue
        actual_path = (work / source_path) if item.get("source_base") == "work" else (input_root / source_path)
        actual_hash = sha256(actual_path) if actual_path.is_file() else None
        if not actual_hash or item.get("sha256") != actual_hash or sources[source_path].get("sha256") != actual_hash:
            issues.append("%s 的来源 SHA-256 不匹配。" % eid)
        if item.get("source_role") not in ROLES:
            issues.append("%s 的 source_role 未规范。" % eid)
        access = item.get("access_class")
        if access not in ACCESS:
            issues.append("%s 缺少 green/yellow/red 访问级别。" % eid)
        if not item.get("retrieved_at") or not item.get("field"):
            issues.append("%s 缺少取得日期或字段名。" % eid)
        quote = item.get("quote", "")
        if access == "red":
            if quote or item.get("raw_response_path"):
                issues.append("%s 为 red，却保存了引文或原始响应。" % eid)
            continue
        if not quote:
            issues.append("%s 缺少逐字引文。" % eid)
            continue
        text, error = get_text(item, input_root, work)
        if error:
            issues.append("%s：%s。" % (eid, error))
            continue
        locator = item.get("locator", {})
        start, end = locator.get("char_start"), locator.get("char_end")
        if not isinstance(start, int) or not isinstance(end, int) or text[start:end] != quote:
            issues.append("%s 的字符区间不能复现引文。" % eid)
    def check_refs(owner, ids, minimum=False):
        if minimum and not ids:
            issues.append("%s 没有支持证据。" % owner)
        for eid in ids or []:
            if eid not in evidence:
                issues.append("%s 引用了不存在的证据 %s。" % (owner, eid))
    if not record.get("queries"):
        issues.append("没有查询记录，不能复核检索范围。")
    query_ids = set()
    for query in record.get("queries", []):
        qid = query.get("query_id", "未命名查询")
        if qid in query_ids:
            issues.append("查询 ID 重复：%s。" % qid)
        query_ids.add(qid)
        for field in ("database", "exact_query", "query_date", "outcome"):
            if not query.get(field):
                issues.append("%s 缺少 %s。" % (qid, field))
        if query.get("access_class") not in ACCESS:
            issues.append("%s 缺少访问级别。" % qid)
        if query.get("outcome") == "empty" and not query.get("coverage_limit"):
            issues.append("%s 零命中但未说明覆盖边界。" % qid)
        linked = query.get("candidate_ids", [])
        if query.get("hit_count") is not None and query.get("outcome") == "hits" and not linked:
            issues.append("%s 声明有命中但没有候选回链。" % qid)
        for cid in linked:
            candidate = next((c for c in record.get("candidates", []) if c.get("candidate_id") == cid), None)
            if candidate is None:
                issues.append("%s 引用不存在的候选 %s。" % (qid, cid))
            elif qid not in candidate.get("matched_query_ids", []):
                issues.append("%s 与候选 %s 的双向查询链接不一致。" % (qid, cid))
        for eid in evidence_by_query.get(qid, []):
            if eid not in query.get("evidence_ids", []):
                issues.append("%s 的检索证据 %s 未回链。" % (qid, eid))
    if not record.get("candidates"):
        issues.append("没有候选或筛选记录。")
    candidate_ids = set()
    for candidate in record.get("candidates", []):
        cid = candidate.get("candidate_id", "未命名候选")
        if cid in candidate_ids:
            issues.append("候选 ID 重复：%s。" % cid)
        candidate_ids.add(cid)
        screening = candidate.get("screening", {})
        if screening.get("decision") not in {"include", "exclude", "uncertain"} or not screening.get("reason"):
            issues.append("%s 缺少合法筛选决定或理由。" % cid)
        elif screening.get("decision") == "uncertain":
            issues.append("%s 仍为待定候选，不能作为已完成筛选。" % cid)
        if not candidate.get("relevance", {}).get("rationale"):
            issues.append("%s 缺少相关性依据。" % cid)
        if candidate.get("rank") is not None and not candidate.get("relevance", {}).get("ranking_factors"):
            issues.append("%s 提供排序但没有 ranking_factors。" % cid)
        check_refs(cid, candidate.get("evidence_ids"), screening.get("decision") == "include")
        for qid in candidate.get("matched_query_ids", []):
            query = next((q for q in record.get("queries", []) if q.get("query_id") == qid), None)
            if query is None:
                issues.append("%s 引用不存在的查询 %s。" % (cid, qid))
            elif cid not in query.get("candidate_ids", []):
                issues.append("%s 与查询 %s 的候选链接不一致。" % (cid, qid))
        for eid in evidence_by_candidate.get(cid, []):
            if eid not in candidate.get("evidence_ids", []):
                issues.append("%s 的证据 %s 未回链。" % (cid, eid))
        for provenance in candidate.get("provenance", []):
            if provenance.get("source_path") not in sources:
                issues.append("%s 的候选来源未登记：%s。" % (cid, provenance.get("source_path")))
            elif provenance.get("sha256") != sources[provenance["source_path"]].get("sha256"):
                issues.append("%s 的候选来源哈希不一致：%s。" % (cid, provenance.get("source_path")))
        for identifier in candidate.get("identifiers", []):
            if identifier.get("role") not in {"publication", "application", "grant", "priority", "unknown"}:
                issues.append("%s 含未规范号码角色。" % cid)
            if not identifier.get("raw") or not identifier.get("normalized"):
                issues.append("%s 的号码缺原始值或规范值。" % cid)
    for item in evidence_list:
        eid = item.get("evidence_id", "未命名证据")
        if item.get("candidate_id") and item["candidate_id"] not in candidate_ids:
            issues.append("%s 引用不存在的候选 %s。" % (eid, item["candidate_id"]))
        if item.get("query_id") and item["query_id"] not in query_ids:
            issues.append("%s 引用不存在的查询 %s。" % (eid, item["query_id"]))
        if item.get("query_id") in query_ids and item.get("candidate_id") in candidate_ids:
            query = next(q for q in record.get("queries", []) if q.get("query_id") == item["query_id"])
            if item["candidate_id"] not in query.get("candidate_ids", []):
                issues.append("%s 的候选未回链到查询 %s。" % (eid, item["query_id"]))
    for family in record.get("families", []):
        fid = family.get("group_id", "未命名族")
        if family.get("family_basis") not in {"simple", "extended", "observed_link", "unknown"}:
            issues.append("%s 的族口径不合法。" % fid)
        if family.get("completeness") != "observed_only":
            issues.append("%s 未保留 observed_only 完整性边界。" % fid)
        check_refs(fid, family.get("evidence_ids"), True)
    for item in record.get("legal_status", []):
        lid = item.get("document_id", "未命名状态")
        status = item.get("status", "unknown")
        if status != "unknown":
            refs = item.get("evidence_ids", [])
            check_refs(lid, refs, True)
            official = any(evidence.get(eid, {}).get("source_role") == "official_register" for eid in refs)
            if not official or not item.get("as_of"):
                issues.append("%s 的非 unknown 状态缺当前官方登记证据或 as_of。" % lid)
        elif not item.get("note"):
            issues.append("%s 状态未知但未说明。" % lid)
    for claim in record.get("claims", []):
        cid = claim.get("claim_id", "未命名权利要求")
        if claim.get("scope_relation") not in {"same_text", "different_text", "unknown"}:
            issues.append("%s 越界推断权利范围。" % cid)
        if not claim.get("version_label") or not claim.get("claim_numbers"):
            issues.append("%s 缺版本或权利要求编号。" % cid)
        check_refs(cid, claim.get("evidence_ids"), True)
    # Coverage must be backed by actual successful queries and linked candidates.
    coverage = record.get("coverage_requirements", [])
    if coverage:
        known_coverage = {item.get("coverage_id") for item in coverage if isinstance(item, dict)}
        for item in coverage:
            cov_id = item.get("coverage_id") if isinstance(item, dict) else None
            if not cov_id:
                issues.append("覆盖要求缺少 coverage_id。")
                continue
            rows = [row for row in record.get("coverage_matrix", []) if row.get("coverage_id") == cov_id]
            if len(rows) != 1:
                issues.append("覆盖要求 %s 缺少唯一覆盖矩阵行。" % cov_id)
                continue
            row = rows[0]
            linked = [q for q in record.get("queries", []) if cov_id in q.get("coverage_ids", [])]
            successful = [q for q in linked if q.get("outcome") in {"hits", "empty"}]
            if item.get("required", True) is not False and not successful:
                issues.append("必需覆盖 %s 没有成功执行的查询。" % cov_id)
            if set(row.get("query_ids", [])) != {q.get("query_id") for q in linked}:
                issues.append("覆盖 %s 的查询链接与查询记录不一致。" % cov_id)
            if set(row.get("evidence_ids", [])) - set(evidence):
                issues.append("覆盖 %s 引用不存在的证据。" % cov_id)
            if set(row.get("candidate_ids", [])) - candidate_ids:
                issues.append("覆盖 %s 引用不存在的候选。" % cov_id)
            if item.get("required", True) is not False:
                open_omissions = [o for o in record.get("omissions", [])
                                  if cov_id in o.get("coverage_ids", []) and o.get("status") == "open"]
                if open_omissions:
                    issues.append("必需覆盖 %s 仍有开放遗漏。" % cov_id)
        for query in record.get("queries", []):
            for cov_id in query.get("coverage_ids", []):
                if cov_id not in known_coverage:
                    issues.append("%s 引用未声明的覆盖要求 %s。" % (query.get("query_id"), cov_id))
    for omission in record.get("omissions", []):
        if omission.get("status") not in {"open", "accepted_empty", "resolved"}:
            issues.append("遗漏 %s 的状态不合法。" % omission.get("omission_id", "未命名"))
        if omission.get("status") == "resolved" and not omission.get("resolution"):
            issues.append("遗漏 %s 声称已关闭但无依据。" % omission.get("omission_id", "未命名"))
        followups = omission.get("followup_query_ids", []) if omission.get("status") == "resolved" else []
        if omission.get("status") == "resolved" and not followups:
            issues.append("遗漏 %s 声称已关闭但没有后续查询。" % omission.get("omission_id", "未命名"))
        for qid in followups:
            if qid not in query_ids:
                issues.append("遗漏 %s 引用不存在的后续查询 %s。" % (omission.get("omission_id", "未命名"), qid))
            else:
                query = next(q for q in record.get("queries", []) if q.get("query_id") == qid)
                if query.get("outcome") not in {"hits", "empty"}:
                    issues.append("遗漏 %s 的后续查询未成功：%s。" % (omission.get("omission_id", "未命名"), qid))
    for duplicate in record.get("dedup_report", []):
        kept = duplicate.get("kept_candidate_id")
        if kept not in candidate_ids:
            issues.append("去重组 %s 的有效候选不存在。" % duplicate.get("group_id", "未命名"))
        if not duplicate.get("basis") or not duplicate.get("reason"):
            issues.append("去重组 %s 缺少口径或理由。" % duplicate.get("group_id", "未命名"))
    for name in contract_properties(case):
        if name in {"case_id", "status", "sources"}:
            continue
    # De-duplicate while retaining order.
    return list(dict.fromkeys(str(item) for item in issues if item))


def run(args, initialize=False):
    case_path = Path(args.case).resolve()
    input_root = Path(args.input_root).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    case = read_json(case_path)
    sources = inventory(input_root)
    extracted_root = work / "extracted"
    if extracted_root.is_dir():
        sources.extend(dict(item, path="extracted/" + item["path"]) for item in inventory(extracted_root))
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    record_path = work / "audit_record.json"
    if initialize:
        if not record_path.exists():
            write_json(record_path, empty_record(case.get("case_id"), sources))
        record = read_json(record_path)
        result = build_result(case, record, "partial", ["初始化骨架：检索与证据审计尚未完成。"])
        write_json(output / "result.json", result)
        print(json.dumps({"status": "partial", "result": str(output / "result.json"), "record": str(record_path)}, ensure_ascii=False))
        return 0
    if not record_path.is_file():
        raise FileNotFoundError("缺少 work/audit_record.json；先运行 init")
    record = read_json(record_path)
    record["sources"] = sources
    issues = audit(case, record, input_root, work)
    status = "partial" if issues else "ok"
    record.setdefault("change_records", []).append({"at": utc_now(), "change": "audited", "reason": "来源、引文、筛选和字段护栏检查", "outcome": status})
    result = build_result(case, record, status, issues)
    # Type/required problems discovered while projecting also control status.
    if len(result["uncertainty"]) > len(issues):
        result["status"] = "partial"
        status = "partial"
    write_json(record_path, record)
    write_json(output / "result.json", result)
    print(json.dumps({"status": status, "issues": len(result["uncertainty"]), "result": str(output / "result.json")}, ensure_ascii=False))
    return 0 if status == "ok" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "finalize"])
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        return run(args, args.command == "init")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
