#!/usr/bin/env python3
"""Two-stage, recoverable workflow for source-bound statistical manuscript review."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

from statistical_checks import run_document

DEFAULT_CONTRACT = ["case_id", "status", "review_report", "findings", "sources", "uncertainty", "change_log"]
TEXT_EXTENSIONS = {".md", ".txt", ".tex", ".csv", ".json"}
COVERAGE_LABELS = {
    "research_design": "研究设计",
    "variable_definition": "变量定义",
    "statistical_method": "统计方法",
    "sample_size": "样本量与检验效能",
    "result_reporting": "结果报告",
    "factual_verification": "事实核验",
    "citation_support": "引用支持",
    "argumentation": "论证链",
    "academic_norms": "学术规范",
}
COVERAGE_STATES = {"checked_clean", "issues_found", "partially_checked", "unable_to_check", "not_applicable"}
CATEGORIES = {"factual_error", "evidence_insufficient", "normative_issue", "suggestion"}
SEVERITIES = {"critical", "major", "minor", "suggestion"}


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def write_text(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(value)
    os.replace(temporary, path)


def normalize(text):
    return re.sub(r"\s+", " ", text or "").strip()


def contract_fields(case):
    raw = case.get("output_contract") if isinstance(case, dict) else None
    note = None
    if isinstance(raw, list) and raw and all(isinstance(x, str) for x in raw):
        fields = list(raw)
    elif isinstance(raw, dict) and raw:
        if isinstance(raw.get("properties"), dict):
            fields = list(raw["properties"])
            if isinstance(raw.get("required"), list):
                fields += [x for x in raw["required"] if isinstance(x, str)]
        elif isinstance(raw.get("fields"), (list, dict)):
            raw_fields = raw["fields"]
            fields = list(raw_fields) if isinstance(raw_fields, dict) else [x for x in raw_fields if isinstance(x, str)]
        elif isinstance(raw.get("required"), list):
            fields = [x for x in raw["required"] if isinstance(x, str)]
        else:
            fields = list(raw)
            note = "output_contract 为字典，取其键作为字段名"
    else:
        fields = list(DEFAULT_CONTRACT)
        note = "output_contract 缺失或结构未识别，使用默认字段集"
    for required in ("case_id", "status"):
        if required not in fields:
            fields.insert(0, required)
    return list(dict.fromkeys(fields)), note


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def extract_pdf(path):
    executable = shutil.which("pdftotext")
    if not executable:
        return None, "extract_error", "pdftotext unavailable"
    try:
        process = subprocess.run([executable, "-layout", "-enc", "UTF-8", path, "-"],
                                 capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "extract_error", str(exc)
    if process.returncode:
        return None, "extract_error", process.stderr.decode("utf-8", errors="replace")[:500]
    text = process.stdout.decode("utf-8", errors="replace")
    if not text.strip():
        return None, "extract_error", "empty extraction; scanned PDF or missing text layer is possible"
    pages = text.split("\f")
    return "\n".join(f"\n[[PDF_PAGE_{index}]]\n{page}" for index, page in enumerate(pages, 1) if page.strip()), "ok", None


def initialize(input_dir, work_dir, out_dir):
    if not os.path.isdir(input_dir):
        raise ValueError(f"input directory does not exist: {input_dir}")
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    extracted_dir = os.path.join(work_dir, "extracted")
    os.makedirs(extracted_dir, exist_ok=True)
    case_path = os.path.join(input_dir, "case.json")
    case = {}
    case_note = None
    if os.path.isfile(case_path):
        try:
            case = read_json(case_path)
            if not isinstance(case, dict):
                case, case_note = {}, "case.json top level is not an object"
        except (json.JSONDecodeError, OSError) as exc:
            case_note = f"case.json could not be parsed: {exc}"
    else:
        case_note = "case.json missing"
    case_id = case.get("case_id") or case.get("id") or "unknown-case"
    fields, contract_note = contract_fields(case)
    entries = []
    for root, dirs, names in os.walk(input_dir):
        dirs.sort()
        for name in sorted(names):
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            relative = os.path.relpath(path, input_dir)
            extension = os.path.splitext(name)[1].lower()
            entry = {"file": relative, "bytes": os.path.getsize(path), "sha256": sha256(path),
                     "extract_status": None, "extract_method": None, "characters": 0, "note": None,
                     "extracted_file": None}
            text = None
            if extension in TEXT_EXTENSIONS:
                entry["extract_method"] = "utf-8 direct read"
                try:
                    with open(path, encoding="utf-8") as handle:
                        text = handle.read()
                    entry["extract_status"] = "ok"
                except (OSError, UnicodeError) as exc:
                    entry.update(extract_status="extract_error", note=str(exc))
            elif extension == ".pdf":
                entry["extract_method"] = "pdftotext -layout"
                text, entry["extract_status"], entry["note"] = extract_pdf(path)
            elif extension == ".docx":
                entry.update(extract_status="needs_office_tool", extract_method="none",
                             note="DOCX requires an external Office text extractor")
            else:
                entry.update(extract_status="unsupported", extract_method="none",
                             note="binary or unsupported source; inspect with an appropriate renderer if required")
            if text is not None:
                safe = re.sub(r"[^A-Za-z0-9._-]", "_", relative)
                target_name = f"{len(entries):03d}-{safe}.txt"
                target = os.path.join(extracted_dir, target_name)
                write_text(target, text)
                entry.update(characters=len(text), extracted_file=os.path.join("extracted", target_name))
            entries.append(entry)
    inventory = {"case_id": case_id, "output_contract_fields": fields,
                 "contract_note": contract_note, "case_note": case_note, "files": entries}
    write_json(os.path.join(work_dir, "inventory.json"), inventory)
    coverage = {key: {"status": "unable_to_check", "notes": "review not yet supplied"} for key in COVERAGE_LABELS}
    template = {"status": "partial", "summary": None, "task_requirements": [],
                "coverage": coverage, "findings": [], "uncertainty": [], "change_log": []}
    write_json(os.path.join(work_dir, "review.template.json"), template)
    write_json(os.path.join(work_dir, "statistics.template.json"), {"checks": []})
    uncertainty = [x for x in (case_note, contract_note) if x]
    uncertainty += [f"{e['file']}: {e['extract_status']} ({e['note']})" for e in entries if e["extract_status"] != "ok"]
    result = {"case_id": case_id, "status": "partial", "findings": [], "sources": entries,
              "uncertainty": uncertainty,
              "change_log": ["init: source inventory, text extraction and fallback result written"],
              "coverage": coverage, "null_reasons": {}}
    for field in fields:
        if field not in result:
            result[field] = None
            result["null_reasons"][field] = "Only initialization has completed; substantive review is pending"
    result["status_reason"] = "Recoverable fallback: no completed review has been supplied"
    write_json(os.path.join(out_dir, "result.json"), result)
    print(json.dumps({"case_id": case_id, "files": len(entries),
                      "extract_ok": sum(e["extract_status"] == "ok" for e in entries),
                      "fallback": os.path.join(out_dir, "result.json")}, ensure_ascii=False))


def source_texts(inventory, work_dir):
    texts = {}
    for entry in inventory["files"]:
        if entry["extract_status"] == "ok" and entry["extracted_file"]:
            with open(os.path.join(work_dir, entry["extracted_file"]), encoding="utf-8") as handle:
                texts[entry["file"]] = handle.read()
    return texts


def anchor(quote, texts, requested_file=None):
    if not isinstance(quote, str) or not normalize(quote):
        return {"status": "not_verified", "reason": "empty source quote"}
    candidates = [(requested_file, texts.get(requested_file))] if requested_file else sorted(texts.items())
    for filename, text in candidates:
        if text is not None and normalize(quote) in normalize(text):
            return {"status": "verified", "matched_file": filename}
    return {"status": "not_verified", "reason": "normalized quote not found in extracted source",
            "requested_file": requested_file}


def finding_sort_key(item):
    match = re.search(r"(\d+)$", str(item.get("id", "")))
    return (int(match.group(1)) if match else 10**9, str(item.get("id", "")))


def render_report(result):
    lines = [f"# 研究方法与统计审查：{result['case_id']}", "",
             f"- 运行状态：**{result['status']}**",
             f"- 确认问题：{sum(f.get('status') == 'confirmed' for f in result['findings'])}；待复核：{sum(f.get('status') == 'pending_review' for f in result['findings'])}",
             "", "## 总体判断", "", result.get("summary") or "未完成总体判断。", "",
             "## 检查面覆盖", "", "| 检查面 | 状态 | 实际检查与边界 |", "|---|---|---|"]
    for key, label in COVERAGE_LABELS.items():
        entry = result["coverage"].get(key, {})
        lines.append(f"| {label} | {entry.get('status', 'unable_to_check')} | {entry.get('notes', '未登记')} |")
    lines.extend(["", "## 任务要求覆盖", "",
                  "| 要求 ID | task.md 逐字要求 | 检查面 | 状态 | 关联问题 | 引文锚定 |",
                  "|---|---|---|---|---|---|"])
    for requirement in result.get("task_requirements", []):
        quote = normalize(requirement.get("task_quote")).replace("|", "\\|")
        facets = ", ".join(requirement.get("facets", []))
        finding_ids = ", ".join(requirement.get("finding_ids", [])) or "—"
        anchor_status = requirement.get("evidence_anchor", {}).get("status", "not_verified")
        lines.append(f"| {requirement.get('id')} | {quote} | {facets} | {requirement.get('status')} | {finding_ids} | {anchor_status} |")
    if not result.get("task_requirements"):
        lines.append("| — | 未登记任务要求 | — | unable_to_check | — | not_verified |")
    lines.extend(["", "## 逐条审查单", ""])
    for finding in result["findings"]:
        lines.extend([f"### {finding['id']}：{finding.get('claim', '未命名问题')}", "",
                      f"- 检查面：{finding.get('facet')}；类型：{finding.get('category')}；严重度：{finding.get('severity')}；状态：{finding.get('status')}",
                      f"- 位置：{finding.get('location')}",
                      f"- 原文：> {finding.get('original_text')}",
                      f"- 判断依据：{finding.get('evidence')}",
                      f"- 修改建议：{finding.get('revision')}"])
        if finding.get("computation_ids"):
            lines.append(f"- 关联复算：{', '.join(finding['computation_ids'])}")
        if finding.get("downgrade_reason"):
            lines.append(f"- 降级原因：{finding['downgrade_reason']}")
        lines.append("")
    statistics = result.get("statistical_audit") or {}
    lines.extend(["## 独立统计复算", "",
                  "以下结果只检验所报摘要数值的算术一致性，不单独证明模型选择正确。", ""])
    for check in statistics.get("results", []):
        lines.append(f"### {check['check_id']}（{check.get('type')}）")
        lines.append("")
        lines.append(f"- 状态：{check['status']}；位置：{check.get('location') or '未登记'}；证据：{check.get('evidence', {}).get('status')}")
        if check["status"] == "not_evaluable":
            lines.append(f"- 不可复算原因：{check.get('reason')}")
        else:
            lines.append("```json")
            lines.append(json.dumps(check["calculation"], ensure_ascii=False, indent=2, sort_keys=True))
            lines.append("```")
        lines.append("")
    figure = result.get("figure_audit")
    if figure:
        lines.extend(["## 图形数值对账", "", f"- 状态：{figure.get('status')}",
                      f"- 重建图：{figure.get('reconstruction') or '未生成'}",
                      f"- 数值比较：{len(figure.get('comparisons', []))} 项；仅供与原图人工复核，不冒充原图。", ""])
    if result.get("uncertainty"):
        lines.extend(["## 不确定性与未检查边界", ""] + [f"- {item}" for item in result["uncertainty"]] + [""])
    lines.extend(["## 变更记录", ""] + [f"- {item}" for item in result.get("change_log", [])] + [""])
    return "\n".join(lines)


def finalize(work_dir, out_dir, review_path, statistics_path, figure_path):
    inventory = read_json(os.path.join(work_dir, "inventory.json"))
    review = read_json(review_path)
    if not isinstance(review, dict):
        raise ValueError("review must be a JSON object")
    texts = source_texts(inventory, work_dir)
    uncertainty = [x for x in (inventory.get("case_note"), inventory.get("contract_note")) if x]
    uncertainty += [f"{e['file']}: {e['extract_status']} ({e['note']})" for e in inventory["files"] if e["extract_status"] != "ok"]
    uncertainty += [str(x) for x in review.get("uncertainty", [])]
    validation = {"quote_failures": [], "invalid_computation_references": [], "duplicate_check_ids": [],
                  "coverage_gaps": [], "invalid_findings": [], "contract_nulls": [],
                  "task_requirement_gaps": [], "pending_findings": []}
    findings = []
    seen_ids = set()
    for index, original in enumerate(review.get("findings", []), 1):
        if not isinstance(original, dict):
            validation["invalid_findings"].append(f"finding {index} is not an object")
            continue
        finding = dict(original)
        finding["id"] = str(finding.get("id") or f"F{index:03d}")
        if finding["id"] in seen_ids:
            finding["id"] += f"-duplicate-{index}"
        seen_ids.add(finding["id"])
        evidence = anchor(finding.get("original_text"), texts, finding.get("source_file"))
        finding["evidence_anchor"] = evidence
        reasons = []
        if evidence["status"] != "verified":
            reasons.append("source quote could not be anchored")
            validation["quote_failures"].append(finding["id"])
        if finding.get("category") not in CATEGORIES:
            reasons.append("invalid or missing category")
        if finding.get("severity") not in SEVERITIES:
            reasons.append("invalid or missing severity")
        if finding.get("facet") not in COVERAGE_LABELS:
            reasons.append("invalid or missing facet")
        for field in ("location", "claim", "evidence", "revision"):
            if not finding.get(field):
                reasons.append(f"missing {field}")
        if reasons:
            finding["status"] = "pending_review"
            finding["downgrade_reason"] = "; ".join(reasons)
            validation["invalid_findings"].append(finding["id"])
        else:
            finding["status"] = finding.get("status", "confirmed")
            if finding["status"] not in {"confirmed", "pending_review"}:
                finding["status"] = "pending_review"
                finding["downgrade_reason"] = "unsupported finding status"
        findings.append(finding)
    findings.sort(key=finding_sort_key)
    known_finding_ids = {finding["id"] for finding in findings}
    for finding in findings:
        if finding.get("status") == "pending_review":
            validation["pending_findings"].append(finding["id"])

    task_requirements = []
    supplied_requirements = review.get("task_requirements")
    seen_requirement_ids = set()
    if not isinstance(supplied_requirements, list) or not supplied_requirements:
        validation["task_requirement_gaps"].append("task_requirements")
        supplied_requirements = []
    for index, original in enumerate(supplied_requirements, 1):
        requirement_id = str(original.get("id") or f"R{index:03d}") if isinstance(original, dict) else f"R{index:03d}"
        if not isinstance(original, dict):
            validation["task_requirement_gaps"].append(f"{requirement_id}:not_an_object")
            task_requirements.append({"id": requirement_id, "task_quote": None, "facets": [],
                                      "status": "unable_to_check", "finding_ids": [],
                                      "notes": "Requirement entry is not an object",
                                      "evidence_anchor": {"status": "not_verified"}})
            continue
        requirement = dict(original)
        requirement["id"] = requirement_id
        if requirement_id in seen_requirement_ids:
            validation["task_requirement_gaps"].append(f"{requirement_id}:duplicate_id")
        seen_requirement_ids.add(requirement_id)
        evidence = anchor(requirement.get("task_quote"), texts, requirement.get("source_file") or "task.md")
        requirement["evidence_anchor"] = evidence
        if evidence["status"] != "verified":
            validation["task_requirement_gaps"].append(f"{requirement_id}:task_quote")
        facets = requirement.get("facets")
        if (not isinstance(facets, list) or not facets or
                any(not isinstance(facet, str) or facet not in COVERAGE_LABELS for facet in facets)):
            validation["task_requirement_gaps"].append(f"{requirement_id}:facets")
            facets = []
            requirement["facets"] = facets
        status = requirement.get("status")
        if status not in COVERAGE_STATES:
            validation["task_requirement_gaps"].append(f"{requirement_id}:status")
        elif status in {"partially_checked", "unable_to_check"}:
            validation["task_requirement_gaps"].append(f"{requirement_id}:status")
        if not isinstance(requirement.get("notes"), str) or not requirement.get("notes", "").strip():
            validation["task_requirement_gaps"].append(f"{requirement_id}:notes")
        finding_ids = requirement.get("finding_ids")
        if not isinstance(finding_ids, list) or any(not isinstance(x, str) for x in finding_ids):
            validation["task_requirement_gaps"].append(f"{requirement_id}:finding_ids")
            finding_ids = []
            requirement["finding_ids"] = finding_ids
        for finding_id in finding_ids:
            if finding_id not in known_finding_ids:
                validation["task_requirement_gaps"].append(f"{requirement_id}:unknown_finding:{finding_id}")
        if status == "issues_found" and not finding_ids:
            validation["task_requirement_gaps"].append(f"{requirement_id}:issues_without_findings")
        if status == "checked_clean" and finding_ids:
            validation["task_requirement_gaps"].append(f"{requirement_id}:clean_with_findings")
        task_requirements.append(requirement)

    if statistics_path:
        statistics = run_document(read_json(statistics_path))
    else:
        statistics = {"engine_version": "1.0", "results": [], "summary": {"total": 0, "evaluated": 0, "not_evaluable": 0},
                      "scope": "No structured numerical checks supplied"}
    calculations = {}
    duplicate_check_ids = set()
    for check in statistics["results"]:
        check["evidence"] = anchor(check.get("source_quote"), texts, check.get("source_file"))
        if check["check_id"] in calculations:
            duplicate_check_ids.add(check["check_id"])
            validation["duplicate_check_ids"].append(check["check_id"])
        calculations[check["check_id"]] = check
        if check["status"] != "evaluated":
            uncertainty.append(f"{check['check_id']}: not_evaluable ({check.get('reason')})")
    for finding in findings:
        for computation_id in finding.get("computation_ids", []):
            check = calculations.get(computation_id)
            if check is None or computation_id in duplicate_check_ids:
                validation["invalid_computation_references"].append(f"{finding['id']}->{computation_id}")
                finding["status"] = "pending_review"
                finding["downgrade_reason"] = "referenced computation does not exist or its ID is duplicated"
            elif check["status"] != "evaluated" or check["evidence"]["status"] != "verified":
                validation["invalid_computation_references"].append(f"{finding['id']}->{computation_id}")
                finding["status"] = "pending_review"
                finding["downgrade_reason"] = "referenced computation is not evaluable or its source is not verified"

    coverage = {}
    supplied_coverage = review.get("coverage") if isinstance(review.get("coverage"), dict) else {}
    for key in COVERAGE_LABELS:
        entry = supplied_coverage.get(key)
        if not isinstance(entry, dict) or entry.get("status") not in COVERAGE_STATES or not isinstance(entry.get("notes"), str) or not entry.get("notes", "").strip():
            coverage[key] = {"status": "unable_to_check", "notes": "missing, invalid, or unexplained coverage entry"}
            validation["coverage_gaps"].append(key)
        else:
            coverage[key] = {"status": entry["status"], "notes": entry["notes"]}
            if entry["status"] in {"partially_checked", "unable_to_check"}:
                validation["coverage_gaps"].append(key)
            if entry["status"] == "not_applicable" and (not isinstance(entry["notes"], str) or len(entry["notes"].strip()) < 8):
                validation["coverage_gaps"].append(key)

    figure = read_json(figure_path) if figure_path else None
    change_log = ["init: source inventory and fallback result", "agent: task requirements, review and explicitly sourced parameters supplied",
                  "finalize: task and source quotes anchored, coverage checked, statistics recalculated, result rendered"]
    change_log += [str(x) for x in review.get("change_log", [])]
    result = {"case_id": inventory["case_id"], "status": "complete", "summary": review.get("summary"),
              "task_requirements": task_requirements, "findings": findings, "sources": inventory["files"],
              "uncertainty": list(dict.fromkeys(uncertainty)), "change_log": change_log, "coverage": coverage,
              "statistical_audit": statistics, "figure_audit": figure, "validation": validation, "null_reasons": {}}
    hard_gaps = (validation["quote_failures"] or validation["invalid_computation_references"] or
                 validation["duplicate_check_ids"] or validation["coverage_gaps"] or
                 validation["invalid_findings"] or validation["task_requirement_gaps"] or
                 validation["pending_findings"])
    if review.get("status") != "complete" or hard_gaps or not result.get("summary"):
        result["status"] = "partial"
        result["status_reason"] = "See validation and uncertainty; incomplete checks, missing summary, or unverified evidence remain"
    values = dict(result)
    fields = inventory["output_contract_fields"]
    result["review_report"] = ""
    for field in fields:
        if field == "review_report":
            continue
        if field not in values:
            result[field] = None
            result["null_reasons"][field] = "No source-backed value was supplied for this original contract field"
            validation["contract_nulls"].append(field)
        elif field not in result:
            result[field] = values[field]
    result["review_report"] = render_report(result)
    write_json(os.path.join(out_dir, "result.json"), result)
    write_text(os.path.join(out_dir, "review_report.md"), result["review_report"])
    write_json(os.path.join(work_dir, "statistical_results.json"), statistics)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"],
                      "findings": len(findings), "statistics": statistics["summary"],
                      "validation": {k: len(v) for k, v in validation.items()},
                      "result": os.path.join(out_dir, "result.json")}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init_parser = subparsers.add_parser("init")
    init_parser.add_argument("--input-dir", default="/input")
    init_parser.add_argument("--work-dir", default="/app/work")
    init_parser.add_argument("--out-dir", default="/app/output")
    final_parser = subparsers.add_parser("finalize")
    final_parser.add_argument("--work-dir", default="/app/work")
    final_parser.add_argument("--out-dir", default="/app/output")
    final_parser.add_argument("--review", required=True)
    final_parser.add_argument("--statistics")
    final_parser.add_argument("--figure-comparison")
    args = parser.parse_args()
    try:
        if args.command == "init":
            initialize(args.input_dir, args.work_dir, args.out_dir)
        else:
            os.makedirs(args.out_dir, exist_ok=True)
            finalize(args.work_dir, args.out_dir, args.review, args.statistics, args.figure_comparison)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
