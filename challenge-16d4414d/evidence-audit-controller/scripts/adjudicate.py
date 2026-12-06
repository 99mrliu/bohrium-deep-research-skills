#!/usr/bin/env python3
"""Deterministically gate adversarial adjudications and coverage claims.

Exit 0 means the files are structurally adjudicated (substantive pending is allowed).
Exit 2 means a quality/coverage gate failed; affected candidates remain pending.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from audit_common import (
    AUTHOR_ROLES, COVERAGE_KEYS, COVERAGE_STATES, EVIDENCE_ROLES, FACETS,
    REVISION_ACTIONS, SYNTHETIC_BANNER, VERDICTS, atomic_json, items_from_json,
    load_json, location_for, passage_index, utcnow,
)

GENERIC_REASONS = {
    "证据不足", "替代解释不成立", "已排除", "不存在替代解释", "综合判断",
    "显然", "加强论证", "建议补充证据", "无",
}


def nonempty(value, minimum=1):
    return isinstance(value, str) and len(value.strip()) >= minimum


def exact_in(quote, passage):
    return nonempty(quote) and quote in passage.get("text", "")


def validate_span(span, passages, label):
    errors = []
    if not isinstance(span, dict):
        return [f"{label}_not_object"]
    pid, quote = span.get("passage_id"), span.get("quote")
    if pid not in passages:
        errors.append(f"{label}_passage_not_found")
    elif not exact_in(quote, passages[pid]):
        errors.append(f"{label}_quote_mismatch")
    if span.get("role") not in EVIDENCE_ROLES:
        errors.append(f"{label}_invalid_role")
    if span.get("author_role", "author") not in AUTHOR_ROLES:
        errors.append(f"{label}_invalid_author_role")
    if not nonempty(span.get("relevance"), 8):
        errors.append(f"{label}_missing_relevance")
    return errors


def validate_candidate(candidate, passages):
    errors = []
    verdict = candidate.get("verdict")
    if not nonempty(candidate.get("candidate_id")):
        errors.append("missing_candidate_id")
    if not nonempty(candidate.get("root_cause_id")) or not re.match(r"^[a-z0-9][a-z0-9-]*$", candidate.get("root_cause_id", "")):
        errors.append("invalid_root_cause_id")
    if candidate.get("facet") not in COVERAGE_KEYS:
        errors.append("invalid_facet")
    coverage_facets = candidate.get("coverage_facets", [])
    if not isinstance(coverage_facets, list) or any(f not in COVERAGE_KEYS for f in coverage_facets):
        errors.append("invalid_coverage_facets")
    if not nonempty(candidate.get("type")):
        errors.append("missing_type")
    if not nonempty(candidate.get("allegation"), 12):
        errors.append("missing_allegation")
    if verdict not in VERDICTS:
        errors.append("invalid_verdict")
    if candidate.get("author_role") not in AUTHOR_ROLES:
        errors.append("invalid_author_role")
    if not nonempty(candidate.get("verdict_reason"), 12):
        errors.append("missing_verdict_reason")

    pid, quote = candidate.get("passage_id"), candidate.get("quote")
    passage = passages.get(pid)
    if passage is None:
        errors.append("claim_passage_not_found")
    elif not exact_in(quote, passage):
        errors.append("claim_quote_mismatch")

    context = candidate.get("context")
    if not isinstance(context, dict):
        errors.append("missing_context")
    else:
        if context.get("passage_id") != pid:
            errors.append("context_passage_mismatch")
        if passage is not None and not exact_in(context.get("text"), passage):
            errors.append("context_text_not_in_passage")
        if passage is not None and nonempty(quote) and quote not in context.get("text", ""):
            errors.append("context_omits_claim_quote")
        if not nonempty(context.get("scope_note"), 12):
            errors.append("missing_context_scope_note")

    if not nonempty(candidate.get("innocent_reading"), 12):
        errors.append("missing_innocent_reading")
    check = candidate.get("counterevidence_check")
    if not isinstance(check, dict) or check.get("searched") is not True or not nonempty(check.get("summary"), 12):
        errors.append("missing_counterevidence_check")
    else:
        for cited_pid in check.get("passage_ids", []):
            if cited_pid not in passages:
                errors.append("counterevidence_passage_not_found")
                break

    spans = candidate.get("evidence_spans")
    if not isinstance(spans, list) or not spans:
        errors.append("missing_evidence_spans")
        spans = []
    for index, span in enumerate(spans):
        errors.extend(validate_span(span, passages, f"evidence_{index}"))
    roles = {span.get("role") for span in spans if isinstance(span, dict)}

    if verdict == "confirmed":
        if candidate.get("author_role") != "author":
            errors.append("non_author_role_cannot_confirm_author_defect")
        if "accusation" not in roles or not roles.intersection({"support", "comparison"}):
            errors.append("confirmed_needs_accusation_and_support_or_comparison")
        basis = candidate.get("alternative_rejection_basis")
        if not nonempty(basis, 20) or basis.strip() in GENERIC_REASONS:
            errors.append("missing_specific_alternative_rejection_basis")
        severity = candidate.get("severity")
        if not isinstance(severity, dict):
            errors.append("missing_severity")
        else:
            if severity.get("main_conclusion_impact") not in {"none", "low", "moderate", "high"}:
                errors.append("invalid_main_conclusion_impact")
            if severity.get("reproducibility_impact") not in {"none", "low", "moderate", "high"}:
                errors.append("invalid_reproducibility_impact")
            if severity.get("fixability") not in {"localized", "moderate", "structural"}:
                errors.append("invalid_fixability")
            if not nonempty(severity.get("rationale"), 16):
                errors.append("missing_severity_rationale")
        revision = candidate.get("revision")
        if not isinstance(revision, dict):
            errors.append("missing_revision")
        else:
            action = revision.get("action")
            if action not in REVISION_ACTIONS:
                errors.append("invalid_revision_action")
            target_pid = revision.get("target_passage_id", pid)
            target = passages.get(target_pid)
            if target is None:
                errors.append("revision_target_passage_not_found")
            elif not exact_in(revision.get("target_quote"), target):
                errors.append("revision_target_quote_mismatch")
            if action == "request_evidence":
                if not nonempty(revision.get("required_evidence"), 12):
                    errors.append("missing_required_evidence")
            elif action == "remove":
                if "replacement_text" not in revision or revision.get("replacement_text") != "":
                    errors.append("remove_requires_empty_replacement_text")
            elif not nonempty(revision.get("replacement_text"), 8):
                errors.append("missing_replacement_text")
            if not nonempty(revision.get("completion_test"), 12):
                errors.append("missing_completion_test")
    elif verdict == "rejected":
        if not nonempty(candidate.get("verdict_reason"), 20):
            errors.append("rejected_needs_specific_exoneration")
    elif verdict == "pending":
        requirements = candidate.get("pending_requirements")
        if isinstance(requirements, str):
            requirements = [requirements]
        if not isinstance(requirements, list) or not any(nonempty(x, 8) for x in requirements):
            errors.append("pending_needs_missing_material_or_next_check")
    return errors


def merge_inputs(candidate_value, adjudication_value):
    candidates = items_from_json(candidate_value, "candidates")
    merged = {}
    order = []
    for index, item in enumerate(candidates):
        if not isinstance(item, dict):
            raise ValueError(f"candidate[{index}] 不是 object")
        cid = item.get("candidate_id") or f"candidate-{index + 1:03d}"
        if cid in merged:
            raise ValueError(f"重复 candidate_id: {cid}")
        merged[cid] = dict(item, candidate_id=cid)
        order.append(cid)
    if adjudication_value is not None:
        if isinstance(adjudication_value, dict) and "adjudications" not in adjudication_value:
            adjudications = [dict(value, candidate_id=key) if isinstance(value, dict) else value
                             for key, value in adjudication_value.items()]
        else:
            adjudications = items_from_json(adjudication_value, "adjudications")
        for index, adj in enumerate(adjudications):
            if not isinstance(adj, dict) or not adj.get("candidate_id"):
                raise ValueError(f"adjudication[{index}] 缺 candidate_id")
            cid = adj["candidate_id"]
            if cid not in merged:
                raise ValueError(f"adjudication 指向未知 candidate_id: {cid}")
            merged[cid].update(adj)
    return [merged[cid] for cid in order]


def load_passages(path):
    passages = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError(f"passages.jsonl 第 {line_number} 行不是 object")
                passages.append(value)
    return passages


def normalize_coverage(raw, candidates, passages):
    if isinstance(raw, dict) and isinstance(raw.get("coverage"), dict):
        raw = raw["coverage"]
    if not isinstance(raw, dict):
        raw = {}
    errors = []
    normalized = {}
    for facet in COVERAGE_KEYS:
        entry = raw.get(facet)
        if not isinstance(entry, dict):
            entry = {"status": "not_checked", "note": "覆盖文件未登记此分面。"}
            errors.append(f"{facet}:missing_coverage_entry")
        entry = dict(entry)
        status = entry.get("status", "not_checked")
        if status not in COVERAGE_STATES:
            status = "not_checked"
            errors.append(f"{facet}:invalid_status")
        entry["status"] = status
        entry["note"] = entry.get("note") or entry.get("notes") or ""
        entry["passage_ids"] = entry.get("passage_ids") or []
        entry["candidate_ids"] = entry.get("candidate_ids") or []
        if not isinstance(entry["passage_ids"], list):
            entry["passage_ids"] = []
            errors.append(f"{facet}:invalid_passage_ids")
        if not isinstance(entry["candidate_ids"], list):
            entry["candidate_ids"] = []
            errors.append(f"{facet}:invalid_candidate_ids")
        if any(not isinstance(pid, str) for pid in entry["passage_ids"]):
            entry["passage_ids"] = [pid for pid in entry["passage_ids"] if isinstance(pid, str)]
            errors.append(f"{facet}:non_string_passage_id")
        if any(not isinstance(cid, str) for cid in entry["candidate_ids"]):
            entry["candidate_ids"] = [cid for cid in entry["candidate_ids"] if isinstance(cid, str)]
            errors.append(f"{facet}:non_string_candidate_id")
        related = [c for c in candidates if c.get("facet") == facet or facet in (c.get("coverage_facets") if isinstance(c.get("coverage_facets"), list) else [])]
        confirmed = [c["candidate_id"] for c in related if c.get("verdict") == "confirmed"]
        pending = [c["candidate_id"] for c in related if c.get("verdict") == "pending"]
        for cid in confirmed:
            if cid not in entry["candidate_ids"]:
                entry["candidate_ids"].append(cid)
        if confirmed and status != "issues":
            errors.append(f"{facet}:confirmed_findings_require_issues")
        if not confirmed and status == "issues":
            errors.append(f"{facet}:issues_without_confirmed_candidate")
        if pending and not confirmed and status != "pending":
            errors.append(f"{facet}:pending_candidates_require_pending")
        if not pending and status == "pending" and not nonempty(entry["note"], 12):
            errors.append(f"{facet}:pending_needs_specific_note")
        if status in {"pass", "issues"}:
            for c in related:
                spans = c.get("evidence_spans") if isinstance(c.get("evidence_spans"), list) else []
                for pid in [c.get("passage_id")] + [s.get("passage_id") for s in spans if isinstance(s, dict)]:
                    if pid in passages and pid not in entry["passage_ids"]:
                        entry["passage_ids"].append(pid)
            if not entry["passage_ids"]:
                errors.append(f"{facet}:completed_coverage_needs_passage_ids")
            if not nonempty(entry["note"], 12):
                errors.append(f"{facet}:completed_coverage_needs_note")
        if status == "not_checked":
            errors.append(f"{facet}:not_checked")
        for pid in entry["passage_ids"]:
            if pid not in passages:
                errors.append(f"{facet}:unknown_passage_id")
                break
        for cid in entry["candidate_ids"]:
            if cid not in {c.get("candidate_id") for c in candidates}:
                errors.append(f"{facet}:unknown_candidate_id")
                break
        if facet == "cross_section" and status in {"pass", "issues"}:
            sections = {passages[pid].get("section") for pid in entry["passage_ids"] if pid in passages}
            sources = {passages[pid].get("source") for pid in entry["passage_ids"] if pid in passages}
            if len(sections) < 2 and len(sources) < 2:
                errors.append("cross_section:needs_at_least_two_sections_or_sources")
        normalized[facet] = entry
    return normalized, errors


def normalize_document_review(raw, passages):
    value = raw.get("document_review") if isinstance(raw, dict) else None
    if not isinstance(value, dict):
        return {"status": "not_checked", "read_passage_ids": [],
                "note": "未登记逐段通读状态。"}, ["document_review:missing_entry"]
    entry = dict(value)
    status = entry.get("status", "not_checked")
    if status not in {"pass", "pending", "not_checked"}:
        status = "not_checked"
        errors = ["document_review:invalid_status"]
    else:
        errors = []
    entry["status"] = status
    entry["read_passage_ids"] = entry.get("read_passage_ids") or []
    entry["note"] = entry.get("note") or ""
    if not isinstance(entry["read_passage_ids"], list):
        entry["read_passage_ids"] = []
        errors.append("document_review:invalid_read_passage_ids")
    if any(not isinstance(pid, str) for pid in entry["read_passage_ids"]):
        errors.append("document_review:non_string_passage_id")
        entry["read_passage_ids"] = [pid for pid in entry["read_passage_ids"] if isinstance(pid, str)]
    all_ids = {p.get("passage_id") for p in passages}
    read_ids = set(entry["read_passage_ids"])
    if not read_ids.issubset(all_ids):
        errors.append("document_review:unknown_passage_id")
    entry["total_passages"] = len(all_ids)
    entry["read_passages"] = len(read_ids.intersection(all_ids))
    if status == "pass" and not all_ids:
        errors.append("document_review:no_passages_available")
    if status == "pass" and read_ids != all_ids:
        errors.append("document_review:pass_requires_every_passage")
    if status == "not_checked":
        errors.append("document_review:not_checked")
    if status in {"pass", "pending"} and not nonempty(entry["note"], 12):
        errors.append("document_review:needs_note")
    return entry, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--candidates")
    parser.add_argument("--adjudications")
    parser.add_argument("--coverage")
    args = parser.parse_args()
    work = Path(args.work)
    candidate_path = Path(args.candidates) if args.candidates else work / "candidates.json"
    adjudication_path = Path(args.adjudications) if args.adjudications else work / "adjudications.json"
    coverage_path = Path(args.coverage) if args.coverage else work / "coverage.json"
    global_errors = []
    try:
        passages = load_passages(work / "passages.jsonl")
        index = passage_index(passages)
        adjudication_value = None
        if adjudication_path.exists():
            adjudication_value = load_json(adjudication_path)
        elif args.adjudications:
            raise FileNotFoundError(f"指定裁决文件不存在：{adjudication_path}")
        candidates = merge_inputs(load_json(candidate_path), adjudication_value)
    except Exception as exc:
        global_errors.append(f"input_error:{type(exc).__name__}:{exc}")
        candidates, passages, index = [], [], {}

    all_checks = []
    for candidate in candidates:
        original = candidate.get("verdict")
        if isinstance(candidate.get("pending_requirements"), str):
            candidate["pending_requirements"] = [candidate["pending_requirements"]]
        try:
            errors = validate_candidate(candidate, index)
        except Exception as exc:
            errors = [f"validation_exception:{type(exc).__name__}"]
        checks = [{"code": code, "fatal": True} for code in errors]
        if errors:
            candidate["original_verdict"] = original
            candidate["verdict"] = "pending"
            candidate["quality_gate_decision"] = "auto_pending"
            candidate["quality_gate_reasons"] = errors
            requirements = candidate.get("pending_requirements", [])
            if isinstance(requirements, str):
                requirements = [requirements]
            if not isinstance(requirements, list):
                requirements = []
            candidate["pending_requirements"] = list(requirements) + [
                "修复质量门后重新裁决：" + ", ".join(errors)
            ]
            candidate["verdict_reason"] = "质量门未通过，不能按原裁决交付：" + ", ".join(errors)
        else:
            candidate["quality_gate_decision"] = "accepted"
            candidate["quality_gate_reasons"] = []
        candidate["quality_checks"] = checks
        if candidate.get("passage_id") in index:
            candidate["location"] = location_for(index[candidate["passage_id"]])
        all_checks.extend({"candidate_id": candidate.get("candidate_id"), **check} for check in checks)

    # Deterministic root-cause de-duplication after all candidates pass their own gates.
    groups = {}
    for candidate in candidates:
        if candidate.get("verdict") == "confirmed":
            groups.setdefault(candidate.get("root_cause_id"), []).append(candidate)
    duplicates = []
    for root_id, group in groups.items():
        group.sort(key=lambda c: c.get("candidate_id", ""))
        keeper = group[0]
        for duplicate in group[1:]:
            duplicate["original_verdict"] = "confirmed"
            duplicate["verdict"] = "rejected"
            duplicate["quality_gate_decision"] = "deduplicated"
            duplicate["duplicate_of"] = keeper["candidate_id"]
            duplicate["verdict_reason"] = f"与 {keeper['candidate_id']} 具有同一 root_cause_id={root_id}；保留审计记录但不重复进入 findings。"
            duplicate["quality_checks"].append({"code": "duplicate_root_cause", "fatal": False})
            duplicates.append(duplicate["candidate_id"])

    try:
        coverage_value = load_json(coverage_path)
    except Exception as exc:
        global_errors.append(f"coverage_input_error:{type(exc).__name__}:{exc}")
        coverage_value = {}
    coverage, coverage_errors = normalize_coverage(coverage_value, candidates, index)
    global_errors.extend(coverage_errors)
    document_review, document_errors = normalize_document_review(coverage_value, passages)
    global_errors.extend(document_errors)
    context = load_json(work / "case_context.json", default={})
    synthetic = bool(context.get("synthetic_example"))
    # all_checks already contains every fatal candidate check.
    fatal_count = len(all_checks) + len(global_errors)
    summary = {
        "candidate_count": len(candidates),
        "confirmed": sum(c.get("verdict") == "confirmed" for c in candidates),
        "rejected": sum(c.get("verdict") == "rejected" for c in candidates),
        "pending": sum(c.get("verdict") == "pending" for c in candidates),
        "deduplicated": duplicates,
        "quality_failure_count": fatal_count,
        "quality_failures": all_checks,
        "coverage_failures": global_errors,
        "gate_passed": fatal_count == 0,
        "created_at": utcnow(),
    }
    if synthetic:
        summary["synthetic_example"] = True
        summary["disclaimer"] = SYNTHETIC_BANNER
    atomic_json(work / "gated_adjudications.json", {
        "candidates": candidates, "synthetic_example": synthetic,
        "disclaimer": SYNTHETIC_BANNER if synthetic else None,
    })
    atomic_json(work / "coverage.json", {
        "summary": coverage_value.get("summary", "") if isinstance(coverage_value, dict) else "",
        "document_review": document_review, "coverage": coverage,
        "synthetic_example": synthetic,
        "disclaimer": SYNTHETIC_BANNER if synthetic else None,
    })
    atomic_json(work / "gate_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if fatal_count == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
