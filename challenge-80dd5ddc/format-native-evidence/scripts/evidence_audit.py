#!/usr/bin/env python3
"""Bootstrap, audit and finalize native-evidence answer results.

Audit checks exact quote containment, evidence identity, native locators and
current source hashes. It deliberately does not claim semantic entailment.
Standard library only; no network access is used.
"""

import argparse
import copy
import hashlib
import json
import os
import sys
from pathlib import Path

SCHEMA_VERSION = "1.0"
NO_EVIDENCE_STATUSES = {"no_evidence", "insufficient_evidence", "unanswerable", "abstained"}


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(str(temporary), str(path))


def read_json(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    value = json.loads(raw.decode("utf-8"))
    return value, hashlib.sha256(raw).hexdigest()


def load_case(path):
    value, _ = read_json(path)
    if not isinstance(value, dict):
        raise ValueError("case.json must contain an object")
    return value


def case_identifier(case):
    return case.get("case_id", case.get("id"))


def _field_from_item(item, issues, location):
    if isinstance(item, str) and item:
        return [item]
    if isinstance(item, dict):
        for key in ("name", "field", "key", "id"):
            value = item.get(key)
            if isinstance(value, str) and value:
                return [value]
        if len(item) == 1:
            key = next(iter(item))
            if isinstance(key, str) and key:
                return [key]
        issues.append({"code": "output_contract_item_unrecognized", "location": location})
        return []
    if isinstance(item, list):
        return _contract_fields(item, issues, location)
    issues.append({"code": "output_contract_item_unrecognized", "location": location})
    return []


def _contract_fields(contract, issues, location="output_contract"):
    fields = []
    if isinstance(contract, dict):
        if "fields" in contract:
            nested = contract["fields"]
            if isinstance(nested, dict):
                fields.extend(str(key) for key in nested if isinstance(key, str) and key)
            elif isinstance(nested, list):
                for index, item in enumerate(nested):
                    fields.extend(_field_from_item(item, issues, "%s.fields[%d]" % (location, index)))
            else:
                issues.append({"code": "output_contract_fields_invalid", "location": location + ".fields"})
        else:
            fields.extend(str(key) for key in contract if isinstance(key, str) and key)
    elif isinstance(contract, list):
        for index, item in enumerate(contract):
            fields.extend(_field_from_item(item, issues, "%s[%d]" % (location, index)))
    else:
        issues.append({"code": "output_contract_missing_or_invalid", "location": location})
    return fields


def contract_fields(contract):
    issues = []
    ordered = []
    for field in _contract_fields(contract, issues):
        if field not in ordered:
            ordered.append(field)
    if "case_id" not in ordered:
        ordered.insert(0, "case_id")
    return ordered, issues


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return copy.deepcopy(value)
    return [copy.deepcopy(value)]


def has_gap_content(value):
    """Require meaningful gap content, not merely a non-empty container."""
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(has_gap_content(item) for item in value)
    if isinstance(value, dict):
        return any(has_gap_content(item) for item in value.values())
    return False


def skeleton(case, reason):
    fields, contract_issues = contract_fields(case.get("output_contract"))
    result = {field: None for field in fields}
    result["case_id"] = case_identifier(case)
    result["status"] = "partial"
    result["sources"] = []
    result["uncertainty"] = ["结果尚未完成；仅已建立部分结果骨架。"]
    result["errors"] = contract_issues
    result["change_records"] = [{"action": "bootstrap", "detail": reason}]
    return result


def bootstrap(case_path, output_path, reason):
    errors = []
    try:
        case = load_case(case_path)
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
        case = {}
        errors.append({"code": "case_metadata_error", "message": str(exc)})
    result = skeleton(case, reason)
    result["errors"].extend(errors)
    write_json(output_path, result)
    return 2 if errors else 0


def issue(code, message, **extra):
    value = {"code": code, "message": message}
    value.update(extra)
    return value


def current_source_state(root, relative_path, cache):
    if relative_path in cache:
        return cache[relative_path]
    state = {"current_sha256": None, "error": None}
    try:
        rel = Path(relative_path)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("indexed path is not a safe relative path")
        root_real = root.resolve()
        candidate = root / rel
        if candidate.is_symlink():
            raise ValueError("source is now a symlink; indexed regular file cannot be verified")
        resolved = candidate.resolve()
        if resolved != root_real and root_real not in resolved.parents:
            raise ValueError("source resolves outside the indexed input root")
        digest = hashlib.sha256()
        with open(candidate, "rb") as handle:
            while True:
                block = handle.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
        state["current_sha256"] = digest.hexdigest()
    except (OSError, ValueError) as exc:
        state["error"] = str(exc)
    cache[relative_path] = state
    return state


def validate_index(index):
    if not isinstance(index, dict):
        raise ValueError("index must contain an object")
    if not isinstance(index.get("units"), list) or not isinstance(index.get("inventory"), list):
        raise ValueError("index must contain units and inventory lists")
    if not isinstance(index.get("input_root"), str):
        raise ValueError("index must contain input_root")


def audit_draft(index, draft, index_sha256=None):
    validate_index(index)
    if not isinstance(draft, dict):
        raise ValueError("draft result must contain an object")
    evidence = {}
    duplicate_ids = set()
    for unit in index["units"]:
        if not isinstance(unit, dict) or not isinstance(unit.get("evidence_id"), str):
            continue
        evidence_id = unit["evidence_id"]
        if evidence_id in evidence:
            duplicate_ids.add(evidence_id)
        evidence[evidence_id] = unit

    issues = []
    checks = []
    source_cache = {}
    root = Path(index["input_root"])
    answers = draft.get("answers")
    if answers is not None and not isinstance(answers, list):
        issues.append(issue("answers_not_list", "draft.answers must be a list when present"))
        answers = []
    if answers is None:
        answers = []

    groups = []
    abstained_answers = 0
    for answer_index, answer in enumerate(answers):
        if not isinstance(answer, dict):
            issues.append(
                issue("answer_not_object", "answer must be an object", answer_index=answer_index)
            )
            continue
        citations = answer.get("citations")
        if not isinstance(citations, list):
            issues.append(
                issue("citations_not_list", "answer citations must be a list", answer_index=answer_index)
            )
            continue
        answer_status = answer.get("status", answer.get("answer_status"))
        if citations and answer_status in NO_EVIDENCE_STATUSES:
            issues.append(
                issue(
                    "conflicting_answer_status",
                    "a no-evidence answer cannot simultaneously contain citations",
                    answer_index=answer_index,
                )
            )
        if not citations and answer_status in NO_EVIDENCE_STATUSES:
            gap = answer.get("evidence_gap")
            missing = gap.get("missing") if isinstance(gap, dict) else answer.get("missing")
            searched = gap.get("searched") if isinstance(gap, dict) else answer.get("searched", answer.get("searches"))
            if not has_gap_content(missing):
                issues.append(
                    issue(
                        "missing_evidence_explanation",
                        "a no-evidence answer must explain what material or field is missing",
                        answer_index=answer_index,
                    )
                )
            if not has_gap_content(searched):
                issues.append(
                    issue(
                        "missing_search_scope",
                        "a no-evidence answer must record the searched scope or empty-search records",
                        answer_index=answer_index,
                    )
                )
            abstained_answers += 1
            continue
        if not citations:
            issues.append(
                issue(
                    "missing_citations",
                    "an evidence-supported answer must have citations; a no-evidence answer needs an explicit status and evidence_gap",
                    answer_index=answer_index,
                )
            )
            continue
        groups.append((answer_index, citations))
    if "citations" in draft:
        if isinstance(draft["citations"], list):
            groups.append((None, draft["citations"]))
        else:
            issues.append(issue("citations_not_list", "top-level citations must be a list"))
    if not groups and not abstained_answers and not issues:
        issues.append(issue("nothing_to_audit", "draft has neither answers nor top-level citations"))

    for answer_index, citations in groups:
        for citation_index, citation in enumerate(citations):
            location = (
                "answers[%d].citations[%d]" % (answer_index, citation_index)
                if answer_index is not None
                else "citations[%d]" % citation_index
            )
            check = {
                "answer_index": answer_index,
                "citation_index": citation_index,
                "location": location,
                "evidence_id": citation.get("evidence_id") if isinstance(citation, dict) else None,
                "valid": False,
                "quote_exact": False,
                "locator_status": "missing",
                "stale": None,
                "errors": [],
            }
            if not isinstance(citation, dict):
                check["errors"].append(issue("citation_not_object", "citation must be an object"))
                checks.append(check)
                continue
            check["quote"] = citation.get("quote")
            evidence_id = citation.get("evidence_id")
            quote = citation.get("quote")
            if not isinstance(evidence_id, str) or not evidence_id:
                check["errors"].append(issue("evidence_id_missing", "evidence_id must be a non-empty string"))
                checks.append(check)
                continue
            if evidence_id in duplicate_ids:
                check["errors"].append(issue("evidence_id_ambiguous", "evidence_id occurs more than once in the index"))
                checks.append(check)
                continue
            unit = evidence.get(evidence_id)
            if unit is None:
                check["errors"].append(issue("evidence_id_unknown", "evidence_id is not present in the index"))
                checks.append(check)
                continue
            check["path"] = unit.get("path")
            check["indexed_sha256"] = unit.get("sha256")
            check["locator"] = copy.deepcopy(unit.get("locator"))
            if not isinstance(quote, str) or quote == "":
                check["errors"].append(issue("quote_missing", "quote must be a non-empty exact substring"))
            elif quote.strip() == "":
                check["errors"].append(
                    issue(
                        "quote_blank",
                        "quote contains only whitespace and is not independently reviewable evidence",
                    )
                )
            else:
                check["quote_exact"] = quote in unit.get("text", "")
                if not check["quote_exact"]:
                    check["errors"].append(
                        issue("quote_mismatch", "quote is not an exact substring of the indexed evidence unit")
                    )
            supplied_locator = citation.get("locator")
            if supplied_locator is None:
                check["locator_status"] = "attached"
            elif supplied_locator == unit.get("locator"):
                check["locator_status"] = "matched"
            else:
                check["locator_status"] = "mismatched"
                check["errors"].append(
                    issue("locator_mismatch", "supplied locator differs from the indexed native locator")
                )
            if "path" in citation and citation["path"] != unit.get("path"):
                check["errors"].append(issue("path_mismatch", "supplied path differs from the evidence unit"))
            if "sha256" in citation and citation["sha256"] != unit.get("sha256"):
                check["errors"].append(issue("sha256_mismatch", "supplied hash differs from the evidence unit"))

            state = current_source_state(root, unit.get("path", ""), source_cache)
            check["current_sha256"] = state["current_sha256"]
            if state["error"]:
                check["stale"] = True
                check["errors"].append(
                    issue("source_unavailable", "current source cannot be hash-verified: " + state["error"])
                )
            elif state["current_sha256"] != unit.get("sha256"):
                check["stale"] = True
                check["errors"].append(
                    issue("stale_evidence", "current source SHA-256 differs from the indexed evidence SHA-256")
                )
            else:
                check["stale"] = False
            check["valid"] = not check["errors"]
            checks.append(check)

    issues.extend(
        issue("duplicate_evidence_id", "index contains duplicate evidence_id: " + evidence_id)
        for evidence_id in sorted(duplicate_ids)
    )
    invalid_count = sum(1 for check in checks if not check["valid"])
    stale_count = sum(1 for check in checks if check["stale"] is True)
    status = "pass" if not issues and invalid_count == 0 and (checks or abstained_answers) else "fail"
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "index_sha256": index_sha256,
        "index_status": index.get("status"),
        "case_id": index.get("case", {}).get("case_id"),
        "semantic_entailment": {
            "checked": False,
            "statement": "Exact substring and locator/hash checks do not prove that evidence semantically entails an answer.",
        },
        "summary": {
            "answers": len(answers),
            "abstained_answers": abstained_answers,
            "citation_checks": len(checks),
            "valid_citations": sum(1 for check in checks if check["valid"]),
            "invalid_citations": invalid_count,
            "stale_citations": stale_count,
            "structural_issues": len(issues),
        },
        "issues": issues,
        "citation_checks": checks,
    }


def attach_locators(draft, report):
    result = copy.deepcopy(draft)
    answers = result.get("answers")
    if not isinstance(answers, list):
        answers = []
    for check in report["citation_checks"]:
        if "locator" not in check:
            continue
        answer_index = check["answer_index"]
        citation_index = check["citation_index"]
        try:
            if answer_index is None:
                citation = result["citations"][citation_index]
            else:
                citation = answers[answer_index]["citations"][citation_index]
            if isinstance(citation, dict):
                citation["locator"] = copy.deepcopy(check["locator"])
                citation["path"] = check.get("path")
                citation["sha256"] = check.get("indexed_sha256")
        except (KeyError, IndexError, TypeError):
            continue
    return result


def verified_sources(report):
    sources = []
    seen = set()
    for check in report["citation_checks"]:
        if not check["valid"]:
            continue
        identity = (check.get("evidence_id"), check.get("quote"))
        if identity in seen:
            continue
        seen.add(identity)
        sources.append(
            {
                "evidence_id": check.get("evidence_id"),
                "quote": check.get("quote"),
                "path": check.get("path"),
                "sha256": check.get("indexed_sha256"),
                "locator": copy.deepcopy(check.get("locator")),
            }
        )
    return sources


def finalize(index, draft, index_sha256, draft_load_error=None):
    report = audit_draft(index, draft, index_sha256)
    result = attach_locators(draft, report)
    fields, contract_issues = contract_fields(index.get("case", {}).get("output_contract"))
    sources = verified_sources(report)
    result["sources"] = sources
    result["verified_sources"] = sources
    result["evidence_audit"] = report
    result["evidence_index"] = {
        "sha256": index_sha256,
        "status": index.get("status"),
        "evidence_units": index.get("stats", {}).get("evidence_units"),
        "errors": index.get("errors", []),
    }
    result["case_id"] = index.get("case", {}).get("case_id")
    if result["case_id"] is None:
        result["case_id"] = draft.get("case_id")
    result["errors"] = as_list(result.get("errors"))
    result["uncertainty"] = as_list(result.get("uncertainty"))
    result["change_records"] = as_list(result.get("change_records"))
    result["status"] = result.get("status", "complete")

    final_issues = []
    final_issues.extend(contract_issues)
    if draft_load_error:
        final_issues.append(issue("draft_load_error", draft_load_error))
    if report["status"] != "pass":
        final_issues.append(
            issue(
                "citation_audit_failed",
                "one or more citations are invalid, stale, missing, or structurally absent",
            )
        )
    for field in fields:
        if field not in result or result[field] is None:
            final_issues.append(issue("missing_output_field", "required output_contract field is missing or null", field=field))
    if result.get("case_id") is None:
        final_issues.append(issue("missing_case_id", "case_id is unavailable"))
    if result.get("status") in ("partial", "error", "failed"):
        final_issues.append(issue("draft_not_complete", "draft status was not complete"))
    if result["errors"]:
        final_issues.append(issue("draft_errors_present", "draft contains one or more recorded errors"))

    stats = index.get("stats", {})
    if not isinstance(stats, dict) or stats.get("evidence_units", 0) == 0:
        final_issues.append(issue("empty_evidence_index", "the index contains no evidence units"))
    unhealthy = []
    for item in index.get("inventory", []):
        if item.get("kind") != "file":
            continue
        if item.get("read_status") != "ok" or item.get("extraction_status") in (
            "error",
            "partial",
            "empty",
            "not_attempted",
        ):
            unhealthy.append(
                {
                    "path": item.get("path"),
                    "read_status": item.get("read_status"),
                    "extraction_status": item.get("extraction_status"),
                }
            )
    if unhealthy:
        final_issues.append(
            issue(
                "required_evidence_unavailable",
                "one or more supported material files are empty, unreadable, or incompletely extracted",
                files=unhealthy,
            )
        )
    if index.get("errors"):
        final_issues.append(
            issue("index_errors_present", "indexing recorded errors", count=len(index["errors"]))
        )

    # Ensure every original contract key exists before adding operational status.
    for field in fields:
        result.setdefault(field, None)
    result["status"] = "partial" if final_issues else "complete"
    result["finalization_issues"] = final_issues
    result["uncertainty"].append(
        "引文审计只验证原文精确子串、原生定位与 SHA-256，不证明语义蕴含；结论仍需人工判断。"
    )
    result["change_records"].append(
        {
            "action": "finalize",
            "status": result["status"],
            "issue_codes": [item["code"] for item in final_issues],
        }
    )
    return result, report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Bootstrap, exactly audit, or finalize a native-evidence result."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    boot = subparsers.add_parser("bootstrap", help="write an early honest partial result skeleton")
    boot.add_argument("--case", required=True, help="/input/case.json")
    boot.add_argument("--output", required=True, help="/app/output/result.json")
    boot.add_argument("--reason", default="初始化；索引、回答和审计尚未完成。")

    audit_parser = subparsers.add_parser("audit", help="audit exact quotes, locators and current hashes")
    audit_parser.add_argument("--index", required=True)
    audit_parser.add_argument("--draft", required=True)
    audit_parser.add_argument("--report", required=True)

    final = subparsers.add_parser("finalize", help="preserve output fields and write complete/partial result")
    final.add_argument("--index", required=True)
    final.add_argument("--draft", required=True)
    final.add_argument("--output", required=True)
    final.add_argument("--audit-report", help="optionally also write the full audit report separately")

    args = parser.parse_args(argv)
    if args.command == "bootstrap":
        try:
            return bootstrap(args.case, args.output, args.reason)
        except OSError as exc:
            print("evidence_audit bootstrap: fatal: " + str(exc), file=sys.stderr)
            return 2

    if args.command == "audit":
        try:
            index, index_sha = read_json(args.index)
            draft, _ = read_json(args.draft)
            report = audit_draft(index, draft, index_sha)
            write_json(args.report, report)
        except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
            print("evidence_audit audit: fatal: " + str(exc), file=sys.stderr)
            return 2
        print(
            "evidence_audit: status=%s citations=%d invalid=%d stale=%d report=%s"
            % (
                report["status"],
                report["summary"]["citation_checks"],
                report["summary"]["invalid_citations"],
                report["summary"]["stale_citations"],
                args.report,
            )
        )
        return 0 if report["status"] == "pass" else 1

    # Finalization attempts to preserve a useful partial output even on draft failure.
    try:
        index, index_sha = read_json(args.index)
        validate_index(index)
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
        fallback = {
            "case_id": None,
            "status": "partial",
            "sources": [],
            "uncertainty": ["无法读取有效索引；原始 output_contract 字段无法恢复。"],
            "errors": [{"code": "index_load_error", "message": str(exc)}],
            "change_records": [{"action": "finalize", "status": "partial"}],
        }
        try:
            write_json(args.output, fallback)
        except OSError as output_exc:
            print("evidence_audit finalize: fatal: " + str(output_exc), file=sys.stderr)
            return 2
        print("evidence_audit finalize: fatal: " + str(exc), file=sys.stderr)
        return 2
    draft_load_error = None
    try:
        draft, _ = read_json(args.draft)
        if not isinstance(draft, dict):
            raise ValueError("draft result must contain an object")
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
        draft_load_error = str(exc)
        draft = skeleton(index.get("case", {}), "草稿读取失败；保留部分结果。")
    try:
        result, report = finalize(index, draft, index_sha, draft_load_error)
        if args.audit_report:
            write_json(args.audit_report, report)
        write_json(args.output, result)
    except (OSError, ValueError) as exc:
        print("evidence_audit finalize: fatal: " + str(exc), file=sys.stderr)
        return 2
    print(
        "evidence_audit finalize: status=%s issues=%d output=%s"
        % (result["status"], len(result["finalization_issues"]), args.output)
    )
    if draft_load_error:
        return 2
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
