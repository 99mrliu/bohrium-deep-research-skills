#!/usr/bin/env python3
"""Offline evidence gate for bilingual scientific terminology libraries.

Subcommands:
  init     Create an early partial result and a curation template.
  check    Validate curation; return 1 if any collected term would be demoted.
  finalize Demote unsupported terms, emit the complete output contract.
Only Python's standard library is used. No network request is made.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

FILES = ("terms", "pending", "sources", "evidence", "changes", "run-log")
TERM_FIELDS = ("term_id", "zh", "en", "subfield", "definition", "usage_boundary", "aliases", "evidence_ids", "status")
EVIDENCE_FIELDS = ("evidence_id", "source_id", "quote", "locator", "reading_scope")
READ_OK = {"read", "verified", "partially_read"}
READ_BAD = {"missing", "unread", "access_failed", "concept_mismatch"}


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


def case_file(input_dir):
    for name in ("input.json", "case.json"):
        candidate = Path(input_dir) / name
        if candidate.is_file():
            return candidate
    matches = sorted(Path(input_dir).glob("*.json"))
    if not matches:
        raise ValueError("no input.json or case.json found")
    return matches[0]


def contract_fields(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, dict):
        return list(contract), contract
    if isinstance(contract, list):
        return [str(x) for x in contract], {}
    return [], {}


def blank_for(value):
    if isinstance(value, list):
        return []
    if isinstance(value, dict):
        return {}
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return None
    return None


def initial_result(case, status="partial"):
    result = {"case_id": case.get("case_id", case.get("id", "unknown")), "status": status}
    fields, template = contract_fields(case)
    for key in fields:
        result[key] = copy.deepcopy(template[key]) if key in template else None
        if key not in ("case_id", "status"):
            result[key] = blank_for(template.get(key))
    return result


def source_records(input_dir):
    path = Path(input_dir) / "sources.json"
    if not path.is_file():
        matches = sorted(Path(input_dir).rglob("sources.json"))
        path = matches[0] if matches else None
    if path is None:
        return []
    data = load_json(path)
    return data.get("sources", []) if isinstance(data, dict) else data


def curation_template(case):
    return {
        "schema_version": "term-evidence-curation/1.0",
        "case_id": case.get("case_id", case.get("id", "unknown")),
        "terms": [],
        "pending": [],
        "evidence": [],
        "changes": [],
        "contract": {},
        "incomplete": False,
        "partial_notes": "",
        "execution": {"network": "offline", "semantic_review": "agent", "external_search_performed": False}
    }


def norm_text(text):
    text = unicodedata.normalize("NFKC", str(text))
    text = re.sub(r"\\([_#*\[\]])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_term(text):
    return norm_text(text).casefold().replace("–", "-").replace("—", "-")


def norm_doi(value):
    doi = norm_text(value).casefold()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi.rstrip(" .")


def source_path(source, input_dir):
    for key in ("card", "source_card", "path"):
        value = source.get(key)
        if isinstance(value, str) and value:
            path = Path(value)
            return path if path.is_absolute() else Path(input_dir) / path
    return None


def source_text(source, input_dir):
    for key in ("text", "excerpt"):
        if isinstance(source.get(key), str):
            return source[key], True
    path = source_path(source, input_dir)
    if path is not None:
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8"), True
            except (OSError, UnicodeError):
                return "", False
        return "", False
    return "", False


def evidence_term_ids(item):
    values = item.get("term_ids", [item.get("term_id")])
    return [x for x in values if isinstance(x, str) and x]


def validate(case, sources, curation, input_dir):
    errors = []
    warnings = []
    source_map = {}
    for source in sources:
        sid = source.get("source_id")
        if not sid:
            errors.append({"code": "source_missing_id", "source": source})
            continue
        if sid in source_map:
            errors.append({"code": "duplicate_source_id", "source_id": sid})
        source_map[sid] = source

    for source in sources:
        expected = source.get("sha256")
        path = source_path(source, input_dir)
        if expected and path is not None and path.is_file():
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != expected:
                errors.append({"code": "source_sha256_mismatch", "source_id": source.get("source_id"), "expected": expected, "actual": actual})

    doi_groups = {}
    for source in sources:
        doi = norm_doi(source.get("doi", ""))
        if doi:
            doi_groups.setdefault(doi, []).append(source)
    for doi, group in doi_groups.items():
        if len(group) > 1:
            canonical = [s.get("source_id") for s in group if not s.get("canonical_source_id")]
            if len(canonical) != 1:
                errors.append({"code": "ambiguous_source_canonical", "doi": doi, "candidates": canonical})
            for source in group:
                if source.get("canonical_source_id") and source["canonical_source_id"] not in canonical:
                    errors.append({"code": "bad_source_canonical", "source_id": source.get("source_id")})

    evidence_map = {}
    for item in curation.get("evidence", []):
        eid = item.get("evidence_id")
        if not eid:
            errors.append({"code": "evidence_missing_id"})
            continue
        if eid in evidence_map:
            errors.append({"code": "duplicate_evidence_id", "evidence_id": eid})
        evidence_map[eid] = item
        missing = [key for key in EVIDENCE_FIELDS if key not in item or item[key] in (None, "", [])]
        if missing:
            errors.append({"code": "evidence_missing_fields", "evidence_id": eid, "fields": missing})
            continue
        if not evidence_term_ids(item):
            errors.append({"code": "evidence_missing_term_link", "evidence_id": eid})
            continue
        source = source_map.get(item["source_id"])
        if source is None:
            errors.append({"code": "unknown_source", "evidence_id": eid, "source_id": item["source_id"]})
            continue
        if source.get("canonical_source_id"):
            errors.append({"code": "evidence_points_to_duplicate_source", "evidence_id": eid})
        if any(e.get("code") == "source_sha256_mismatch" and e.get("source_id") == item["source_id"] for e in errors):
            errors.append({"code": "source_hash_failed", "evidence_id": eid, "source_id": item["source_id"]})
        text, available = source_text(source, input_dir)
        reading = source.get("reading_status", "read" if available else "unread")
        if reading in READ_BAD or not available:
            errors.append({"code": "source_not_readable", "evidence_id": eid, "reading_status": reading})
        elif norm_text(item["quote"]) not in norm_text(text):
            errors.append({"code": "quote_not_at_source", "evidence_id": eid, "source_id": item["source_id"]})

    term_ids = set()
    surface_seen = {}
    demotions = {}
    for term in curation.get("terms", []):
        tid = term.get("term_id")
        term_errors = []
        if not tid:
            errors.append({"code": "term_missing_id"})
            continue
        if tid in term_ids:
            term_errors.append({"code": "duplicate_term_id"})
        term_ids.add(tid)
        missing = [key for key in TERM_FIELDS if key not in term or term[key] in (None, "", []) and key != "aliases"]
        if missing:
            term_errors.append({"code": "term_missing_fields", "fields": missing})
        if term.get("status") != "collected":
            term_errors.append({"code": "invalid_collected_status"})
        for eid in term.get("evidence_ids", []):
            item = evidence_map.get(eid)
            if item is None:
                term_errors.append({"code": "unknown_evidence", "evidence_id": eid})
            elif tid not in evidence_term_ids(item):
                term_errors.append({"code": "evidence_term_mismatch", "evidence_id": eid})
            causes = [e.get("code") for e in errors if e.get("evidence_id") == eid]
            if causes:
                term_errors.append({"code": "evidence_failed_gate", "evidence_id": eid, "causes": sorted(set(causes))})
        if not term.get("evidence_ids"):
            term_errors.append({"code": "no_evidence"})
        for surface in [term.get("zh", ""), term.get("en", "")] + list(term.get("aliases", [])):
            key = norm_term(surface)
            if key and key in surface_seen and surface_seen[key] != tid:
                term_errors.append({"code": "unmerged_surface_form", "conflicts_with": surface_seen[key], "form": surface})
            elif key:
                surface_seen[key] = tid
        if term_errors:
            demotions[tid] = term_errors
            errors.extend(dict(error, term_id=tid) for error in term_errors)

    for item in curation.get("evidence", []):
        for tid in evidence_term_ids(item):
            if tid not in term_ids and not any(p.get("related_term_id") == tid for p in curation.get("pending", [])):
                warnings.append({"code": "evidence_for_pending_or_unknown_term", "evidence_id": item.get("evidence_id"), "term_id": tid})

    requests = case.get("change_requests", [])
    request_path = case.get("change_requests_path")
    if request_path:
        resolved = Path(input_dir) / request_path
        request_data = load_json(resolved)
        requests = request_data.get("requests", []) if isinstance(request_data, dict) else request_data
    elif (Path(input_dir) / "change-requests.json").is_file():
        request_data = load_json(Path(input_dir) / "change-requests.json")
        requests = request_data.get("requests", []) if isinstance(request_data, dict) else request_data
    expected_requests = [r.get("request_id") for r in requests if isinstance(r, dict) and r.get("request_id")]
    covered_requests = [c.get("request_id") for c in curation.get("changes", []) if c.get("request_id")]
    missing_requests = sorted(set(expected_requests) - set(covered_requests))
    extra_requests = sorted(set(covered_requests) - set(expected_requests))
    if missing_requests:
        errors.append({"code": "uncovered_change_requests", "request_ids": missing_requests})
    if extra_requests:
        errors.append({"code": "unrequested_change_records", "request_ids": extra_requests})
    coverage = {"expected": len(expected_requests), "covered": len(set(expected_requests) & set(covered_requests)), "missing": missing_requests, "extra": extra_requests}
    return {"errors": errors, "warnings": warnings, "demotions": demotions, "change_request_coverage": coverage}


def demote_unsupported(curation, demotions):
    terms = []
    pending = copy.deepcopy(curation.get("pending", []))
    changes = copy.deepcopy(curation.get("changes", []))
    for term in curation.get("terms", []):
        tid = term.get("term_id")
        if tid not in demotions:
            terms.append(copy.deepcopy(term))
            continue
        reasons = demotions[tid]
        pending.append({
            "candidate_id": "PENDING-" + str(tid),
            "related_term_id": tid,
            "zh": term.get("zh", ""),
            "en": term.get("en", ""),
            "subfield": term.get("subfield", ""),
            "reason": "Evidence gate demotion: " + "; ".join(sorted({x["code"] for x in reasons})),
            "reason_details": reasons,
            "missing_evidence": ["A readable source whose verbatim quote and locator support the concept, definition and boundary."],
            "status": "pending"
        })
        changes.append({
            "change_id": "AUTO-DEMOTE-" + str(tid),
            "term_id": tid,
            "action": "demote_to_pending",
            "before": {"status": "collected"},
            "after": {"status": "pending"},
            "reason": reasons,
            "evidence_ids": term.get("evidence_ids", [])
        })
    return terms, pending, changes


def apply_contract(result, case, curation):
    fields, template = contract_fields(case)
    supplied = curation.get("contract", {})
    for key in fields:
        if key in supplied:
            result[key] = supplied[key]
        elif key not in result:
            result[key] = blank_for(template.get(key))
    return result


def finalize(input_dir, work, output):
    input_dir, work, output = Path(input_dir), Path(work), Path(output)
    case_path = case_file(input_dir)
    case = load_json(case_path)
    curation_path = work / "curation.json"
    if not curation_path.is_file():
        raise ValueError("missing /app/work/curation.json; run init and perform semantic curation")
    curation = load_json(curation_path)
    sources = source_records(input_dir) + curation.get("sources", [])
    report = validate(case, sources, curation, input_dir)
    terms, pending, changes = demote_unsupported(curation, report["demotions"])
    failed_eids = {e.get("evidence_id") for e in report["errors"] if e.get("evidence_id")}
    evidence_out = []
    for item in curation.get("evidence", []):
        enriched = copy.deepcopy(item)
        enriched["verification_status"] = "failed_evidence_gate" if item.get("evidence_id") in failed_eids else "passed_quote_at_source"
        evidence_out.append(enriched)
    case_id = case.get("case_id", case.get("id", "unknown"))
    incomplete = bool(curation.get("incomplete", False))
    status = "partial" if incomplete or report["errors"] else "complete"
    output.mkdir(parents=True, exist_ok=True)
    payloads = {
        "terms": {"schema_version": "terms/1.0", "case_id": case_id, "terms": terms},
        "pending": {"schema_version": "pending/1.0", "case_id": case_id, "pending": pending},
        "sources": {"schema_version": "sources/1.0", "case_id": case_id, "sources": sources},
        "evidence": {"schema_version": "evidence/1.0", "case_id": case_id, "evidence": evidence_out},
        "changes": {"schema_version": "changes/1.0", "case_id": case_id, "changes": changes},
    }
    for name, value in payloads.items():
        atomic_json(output / (name + ".json"), value)
    validation = {
        "case_id": case_id,
        "status": status,
        "collected_input": len(curation.get("terms", [])),
        "collected_output": len(terms),
        "pending_output": len(pending),
        "demoted": sorted(report["demotions"]),
        "initial_errors": report["errors"],
        "warnings": report["warnings"],
        "change_request_coverage": report["change_request_coverage"],
        "remaining_collected_errors": 0,
        "quote_rule": "Unicode NFKC and whitespace-normalized verbatim substring in the declared local source card",
        "structural_pass_not_semantic_certification": True
    }
    atomic_json(output / "validation.json", validation)
    execution = curation.get("execution", {})
    run_log = {
        "case_id": case_id,
        "status": status,
        "started_from": str(case_path.name),
        "network": "offline",
        "tools": ["Python 3 standard library", "scripts/evidence_library.py"],
        "execution": execution,
        "events": [
            {"stage": "intake", "result": "case and output_contract read; early partial result written"},
            {"stage": "semantic_curation", "result": "agent-authored curation.json preserved as raw output"},
            {"stage": "evidence_gate", "result": "quote, locator fields, source identity and references checked"},
            {"stage": "finalize", "result": "atomic JSON and summary writes completed"}
        ],
        "unfinished": curation.get("partial_notes", ""),
        "official_c01_c03_run": execution.get("official_c01_c03_run", False),
        "official_dataset_limitation": execution.get("official_dataset_limitation", "")
    }
    atomic_json(output / "run-log.json", run_log)
    summary = (
        "# 术语库运行摘要\n\n"
        f"- 案例：`{case_id}`；状态：**{status}**。\n"
        f"- 正式收录 {len(terms)} 条；待补证 {len(pending)} 条；来源记录 {len(sources)} 条；证据记录 {len(evidence_out)} 条。\n"
        f"- 证据门禁自动降级 {len(report['demotions'])} 条；降级详情见 `pending.json` 与 `changes.json`。\n"
        "- 本次仅使用声明的离线材料；`collected` 是整理者收录状态，不代表独立评审通过。\n"
        "- `validation.json` 证明结构和引文子串检查，不替代概念层面的学术复核。\n"
    )
    coverage = report["change_request_coverage"]
    if coverage["expected"]:
        summary += f"- 变更请求覆盖 {coverage['covered']}/{coverage['expected']}；缺失：{coverage['missing']}。\n"
    if curation.get("partial_notes"):
        summary += "- 未完成：" + str(curation["partial_notes"]) + "\n"
    atomic_text(output / "summary.md", summary)
    result = initial_result(case, status)
    result.update({
        "case_id": case_id,
        "status": status,
        "artifacts": {name: name + ".json" for name in FILES},
        "summary": "summary.md",
        "validation": "validation.json",
        "counts": {"terms": len(terms), "pending": len(pending), "sources": len(sources), "evidence": len(evidence_out)},
        "uncertainties": curation.get("contract", {}).get("uncertainties", []),
        "partial_notes": curation.get("partial_notes", "")
    })
    apply_contract(result, case, curation)
    atomic_json(output / "result.json", result)
    return validation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "check", "finalize"))
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        case = load_json(case_file(args.input))
        Path(args.work).mkdir(parents=True, exist_ok=True)
        Path(args.output).mkdir(parents=True, exist_ok=True)
        if args.command == "init":
            atomic_json(Path(args.output) / "result.json", initial_result(case))
            target = Path(args.work) / "curation.json"
            if not target.exists():
                atomic_json(target, curation_template(case))
            print(json.dumps({"status": "partial", "case_id": case.get("case_id", case.get("id", "unknown")), "curation": str(target)}, ensure_ascii=False))
            return 0
        curation = load_json(Path(args.work) / "curation.json")
        if args.command == "check":
            report = validate(case, source_records(args.input) + curation.get("sources", []), curation, args.input)
            atomic_json(Path(args.work) / "check.json", report)
            print(json.dumps({"errors": len(report["errors"]), "warnings": len(report["warnings"])}, ensure_ascii=False))
            return 1 if report["errors"] else 0
        validation = finalize(args.input, args.work, args.output)
        print(json.dumps({"status": validation["status"], "terms": validation["collected_output"], "pending": validation["pending_output"], "demoted": len(validation["demoted"])}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
