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

SCHEMA_VERSION = "2.1"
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


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _citation_indices(value):
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(index, int) and not isinstance(index, bool) and index >= 0 for index in value)
    )


def _valid_source(check):
    return {
        "evidence_id": check.get("evidence_id"),
        "quote": check.get("quote"),
        "path": check.get("path"),
        "sha256": check.get("indexed_sha256"),
        "locator": copy.deepcopy(check.get("locator")),
        "char_start": check.get("char_start"),
        "char_end": check.get("char_end"),
    }


def _normalized_question(value):
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def declared_questions(case_context):
    """Read only explicit question declarations, never infer them from prose."""
    case_data = case_context.get("metadata") if isinstance(case_context, dict) else None
    if not isinstance(case_data, dict):
        case_data = case_context if isinstance(case_context, dict) else {}
    containers = [("case.json", case_data)]
    for key in ("metadata", "task", "workorder", "input"):
        nested = case_data.get(key)
        if isinstance(nested, dict):
            containers.append(("case.json/" + key, nested))
    specs = []
    seen = set()
    for source, container in containers:
        for key in ("questions", "requested_questions", "queries"):
            raw = container.get(key)
            if isinstance(raw, dict):
                items = []
                for question_id, value in raw.items():
                    if isinstance(value, dict):
                        item = dict(value)
                        item.setdefault("id", str(question_id))
                    else:
                        item = {"id": str(question_id), "question": value}
                    items.append(item)
            elif isinstance(raw, list):
                items = raw
            else:
                continue
            for position, item in enumerate(items):
                if isinstance(item, str):
                    item = {"question": item}
                if not isinstance(item, dict):
                    continue
                question = item.get("question", item.get("text", item.get("query")))
                if not _nonblank(question):
                    continue
                question_id = item.get("id", item.get("question_id"))
                identity = (str(question_id) if question_id is not None else None, _normalized_question(question))
                if identity in seen:
                    continue
                seen.add(identity)
                specs.append({
                    "id": str(question_id) if question_id is not None else None,
                    "question": question,
                    "source": source + "/" + key + "/" + str(position),
                })
    return specs


def audit_question_coverage(index, answers, issues):
    specs = declared_questions(index.get("case", {}))
    entries = []
    for spec in specs:
        matches = []
        for answer_index, answer in enumerate(answers):
            if not isinstance(answer, dict):
                continue
            answer_ids = answer.get("question_ids")
            if not isinstance(answer_ids, list):
                answer_ids = [answer.get("question_id")] if answer.get("question_id") is not None else []
            id_match = spec["id"] is not None and spec["id"] in [str(item) for item in answer_ids]
            text_match = _normalized_question(answer.get("question")) == _normalized_question(spec["question"])
            if id_match or text_match:
                matches.append(answer_index)
        if not matches:
            issues.append(issue(
                "requested_question_missing",
                "a question explicitly declared by the case has no corresponding answer",
                question_id=spec["id"], question=spec["question"], source=spec["source"],
            ))
        entries.append({**copy.deepcopy(spec), "answer_indices": matches, "status": "answered" if matches else "missing"})

    known_ids = {spec["id"] for spec in specs if spec["id"] is not None}
    for answer_index, answer in enumerate(answers):
        if not isinstance(answer, dict):
            continue
        raw_ids = answer.get("question_ids")
        if not isinstance(raw_ids, list):
            raw_ids = [answer.get("question_id")] if answer.get("question_id") is not None else []
        for question_id in raw_ids:
            if str(question_id) not in known_ids:
                issues.append(issue(
                    "answer_question_id_unknown",
                    "answer refers to a question id not declared by the case",
                    answer_index=answer_index, question_id=question_id,
                ))
    return {
        "status": "checked" if specs else "not_declared",
        "declared_question_count": len(specs),
        "answered_question_count": sum(1 for item in entries if item["status"] == "answered"),
        "missing_question_count": sum(1 for item in entries if item["status"] == "missing"),
        "questions": entries,
        "note": "Only explicit case question declarations are checked; free-text task prose is not guessed or parsed.",
    }


def audit_claim_links(answers, checks, issues):
    """Enforce explicit claim -> citation -> source backlinks when claims exist."""
    checks_by_answer = {}
    for check in checks:
        if check.get("answer_index") is not None:
            checks_by_answer.setdefault(check["answer_index"], []).append(check)
    links = []
    for answer_index, answer in enumerate(answers):
        if not isinstance(answer, dict):
            continue
        citations = answer.get("citations") if isinstance(answer.get("citations"), list) else []
        claims = answer.get("claims")
        has_claim_ids = any(
            isinstance(citation, dict) and "claim_ids" in citation for citation in citations
        )
        if claims is None:
            if has_claim_ids:
                issues.append(issue("claim_ids_without_claims", "citations refer to claims but answer.claims is absent", answer_index=answer_index))
            continue
        if not isinstance(claims, list) or not claims:
            issues.append(issue("claims_not_nonempty_list", "answer.claims must be a non-empty list when present", answer_index=answer_index))
            continue
        claim_by_id = {}
        for claim_index, claim in enumerate(claims):
            if not isinstance(claim, dict) or not _nonblank(claim.get("id")) or not _nonblank(claim.get("text")):
                issues.append(issue("claim_invalid", "each claim needs a non-empty id and text", answer_index=answer_index, claim_index=claim_index))
                continue
            claim_id = claim["id"]
            if claim_id in claim_by_id:
                issues.append(issue("claim_id_duplicate", "duplicate claim id within answer", answer_index=answer_index, claim_id=claim_id))
                continue
            if not _citation_indices(claim.get("citation_indices")):
                issues.append(issue("claim_citation_indices_invalid", "claim.citation_indices must be a non-empty list of non-negative integers", answer_index=answer_index, claim_id=claim_id))
                continue
            if any(index >= len(citations) for index in claim["citation_indices"]):
                issues.append(issue("claim_citation_index_out_of_range", "claim cites a citation index that does not exist", answer_index=answer_index, claim_id=claim_id))
                continue
            claim_by_id[claim_id] = claim

        mapped = {claim_id: set(claim["citation_indices"]) for claim_id, claim in claim_by_id.items()}
        for citation_index, citation in enumerate(citations):
            if not isinstance(citation, dict):
                continue
            if "claim_ids" not in citation:
                if not any(citation_index in indices for indices in mapped.values()):
                    issues.append(issue("citation_without_claim", "citation is not mapped to any declared claim", answer_index=answer_index, citation_index=citation_index))
                continue
            claim_ids = citation["claim_ids"]
            if not isinstance(claim_ids, list) or not claim_ids or not all(_nonblank(item) for item in claim_ids):
                issues.append(issue("citation_claim_ids_invalid", "citation.claim_ids must be a non-empty list of claim ids", answer_index=answer_index, citation_index=citation_index))
                continue
            if len(set(claim_ids)) != len(claim_ids):
                issues.append(issue("citation_claim_ids_duplicate", "citation.claim_ids contains duplicates", answer_index=answer_index, citation_index=citation_index))
            for claim_id in claim_ids:
                if claim_id not in mapped:
                    issues.append(issue("citation_claim_id_unknown", "citation refers to an unknown claim id", answer_index=answer_index, citation_index=citation_index, claim_id=claim_id))
                else:
                    mapped[claim_id].add(citation_index)
        answer_checks = {check["citation_index"]: check for check in checks_by_answer.get(answer_index, [])}
        for claim_id, claim in claim_by_id.items():
            expected = set(claim["citation_indices"])
            declared = {
                index for index, citation in enumerate(citations)
                if isinstance(citation, dict) and isinstance(citation.get("claim_ids"), list) and claim_id in citation["claim_ids"]
            }
            if declared and declared != expected:
                issues.append(issue("claim_citation_mapping_mismatch", "claim.citation_indices and citation.claim_ids disagree", answer_index=answer_index, claim_id=claim_id))
            valid_sources = [
                _valid_source(answer_checks[index]) for index in sorted(mapped[claim_id])
                if index in answer_checks and answer_checks[index].get("valid")
            ]
            if not valid_sources:
                issues.append(issue("claim_without_valid_source", "claim has no citation that passed exact quote/locator/hash checks", answer_index=answer_index, claim_id=claim_id))
            links.append({
                "answer_index": answer_index,
                "claim_id": claim_id,
                "claim_text": claim["text"],
                "citation_indices": sorted(mapped[claim_id]),
                "sources": valid_sources,
            })
    return links


def audit_conflicts(answers, checks, issues, draft_uncertainty):
    checks_by_answer = {}
    for check in checks:
        if check.get("answer_index") is not None:
            checks_by_answer.setdefault(check["answer_index"], []).append(check)
    report = []
    for answer_index, answer in enumerate(answers):
        if not isinstance(answer, dict) or "conflicts" not in answer:
            continue
        conflicts = answer["conflicts"]
        if not isinstance(conflicts, list) or not conflicts:
            issues.append(issue("conflicts_not_nonempty_list", "answer.conflicts must be a non-empty list when present", answer_index=answer_index))
            continue
        seen_ids = set()
        for conflict_index, conflict in enumerate(conflicts):
            if not isinstance(conflict, dict) or not _nonblank(conflict.get("id")) or not _nonblank(conflict.get("topic")):
                issues.append(issue("conflict_invalid", "each conflict needs a non-empty id and topic", answer_index=answer_index, conflict_index=conflict_index))
                continue
            conflict_id = conflict["id"]
            if conflict_id in seen_ids:
                issues.append(issue("conflict_id_duplicate", "duplicate conflict id within answer", answer_index=answer_index, conflict_id=conflict_id))
            seen_ids.add(conflict_id)
            sides = conflict.get("sides")
            if not isinstance(sides, list) or len(sides) < 2:
                issues.append(issue("conflict_sides_invalid", "a conflict needs at least two cited sides", answer_index=answer_index, conflict_id=conflict_id))
                continue
            side_ids = set()
            side_reports = []
            answer_checks = {check["citation_index"]: check for check in checks_by_answer.get(answer_index, [])}
            citations = answer.get("citations") if isinstance(answer.get("citations"), list) else []
            for side_index, side in enumerate(sides):
                if not isinstance(side, dict) or not _nonblank(side.get("id")) or not _nonblank(side.get("text")):
                    issues.append(issue("conflict_side_invalid", "each conflict side needs a non-empty id and text", answer_index=answer_index, conflict_id=conflict_id, side_index=side_index))
                    continue
                side_id = side["id"]
                if side_id in side_ids:
                    issues.append(issue("conflict_side_id_duplicate", "duplicate conflict side id", answer_index=answer_index, conflict_id=conflict_id, side_id=side_id))
                side_ids.add(side_id)
                indices = side.get("citation_indices")
                if not _citation_indices(indices) or any(index >= len(citations) for index in indices):
                    issues.append(issue("conflict_side_citations_invalid", "conflict side needs valid citation_indices", answer_index=answer_index, conflict_id=conflict_id, side_id=side_id))
                    continue
                sources = [
                    _valid_source(answer_checks[index]) for index in sorted(set(indices))
                    if index in answer_checks and answer_checks[index].get("valid")
                ]
                if not sources:
                    issues.append(issue("conflict_side_without_valid_source", "conflict side has no valid cited source", answer_index=answer_index, conflict_id=conflict_id, side_id=side_id))
                side_reports.append({"side_id": side_id, "text": side["text"], "citation_indices": sorted(set(indices)), "sources": sources})
            resolution = conflict.get("resolution")
            if not isinstance(resolution, dict) or resolution.get("status") not in ("resolved", "unresolved"):
                issues.append(issue("conflict_resolution_invalid", "conflict.resolution.status must be resolved or unresolved", answer_index=answer_index, conflict_id=conflict_id))
                continue
            selected = None
            rule_sources = []
            if resolution["status"] == "resolved":
                selected = resolution.get("selected_side_id")
                rule_indices = resolution.get("rule_citation_indices")
                if not _citation_indices(rule_indices) or any(index >= len(citations) for index in rule_indices):
                    issues.append(issue("conflict_resolution_rule_citations_invalid", "resolved conflicts need valid rule_citation_indices for the authority", answer_index=answer_index, conflict_id=conflict_id))
                else:
                    rule_sources = [
                        _valid_source(answer_checks[index]) for index in sorted(set(rule_indices))
                        if index in answer_checks and answer_checks[index].get("valid")
                    ]
                    if not rule_sources:
                        issues.append(issue("conflict_resolution_rule_without_valid_source", "conflict resolution rule has no valid cited authority", answer_index=answer_index, conflict_id=conflict_id))
                if selected not in side_ids or not _nonblank(resolution.get("rule")):
                    issues.append(issue("conflict_resolution_unsupported", "resolved conflicts need an explicit rule and an existing selected_side_id", answer_index=answer_index, conflict_id=conflict_id))
            else:
                if not (_nonblank(resolution.get("reason")) or _nonblank(resolution.get("uncertainty"))):
                    issues.append(issue(
                        "unresolved_conflict_reason_missing",
                        "an unresolved conflict needs a conflict-specific reason or uncertainty; unrelated global text is insufficient",
                        answer_index=answer_index, conflict_id=conflict_id,
                    ))
                answer_uncertainty = answer.get("uncertainty")
                uncertainty = answer_uncertainty if isinstance(answer_uncertainty, list) else []
                if not any(_nonblank(item) for item in uncertainty) and not any(_nonblank(item) for item in draft_uncertainty):
                    issues.append(issue("unresolved_conflict_uncertainty_missing", "unresolved conflicts require an explicit uncertainty statement", answer_index=answer_index, conflict_id=conflict_id))
            report.append({
                "answer_index": answer_index,
                "conflict_id": conflict_id,
                "topic": conflict["topic"],
                "sides": side_reports,
                "resolution": copy.deepcopy(resolution),
                "rule_sources": rule_sources,
            })
    return report


def coverage_report(index, checks, answers, claim_links, conflicts, question_coverage):
    cited_ids = {check.get("evidence_id") for check in checks if check.get("valid")}
    units_by_path = {}
    for unit in index.get("units", []):
        if isinstance(unit, dict):
            units_by_path.setdefault(unit.get("path"), []).append(unit)
    files = []
    for item in index.get("inventory", []):
        if not isinstance(item, dict) or item.get("kind") != "file":
            continue
        units = units_by_path.get(item.get("path"), [])
        cited_units = sum(1 for unit in units if unit.get("evidence_id") in cited_ids)
        files.append({
            "path": item.get("path"),
            "type": item.get("type"),
            "sha256": item.get("sha256"),
            "read_status": item.get("read_status"),
            "extraction_status": item.get("extraction_status"),
            "evidence_units": len(units),
            "cited_units": cited_units,
            "cited": cited_units > 0,
        })
    checks_by_answer = {}
    for check in checks:
        if check.get("answer_index") is not None:
            checks_by_answer.setdefault(check["answer_index"], []).append(check)
    claims_by_answer = {}
    for link in claim_links:
        claims_by_answer.setdefault(link["answer_index"], []).append(link)
    conflicts_by_answer = {}
    for conflict in conflicts:
        conflicts_by_answer.setdefault(conflict["answer_index"], []).append(conflict)
    answer_reports = []
    for answer_index, answer in enumerate(answers):
        if not isinstance(answer, dict):
            continue
        answer_checks = checks_by_answer.get(answer_index, [])
        answer_claims = claims_by_answer.get(answer_index, [])
        answer_conflicts = conflicts_by_answer.get(answer_index, [])
        answer_reports.append({
            "answer_index": answer_index,
            "question_id": answer.get("question_id", answer.get("question_ids")),
            "question": answer.get("question"),
            "status": answer.get("status", answer.get("answer_status", "evidence" if answer_checks else "unspecified")),
            "citation_count": len(answer_checks),
            "valid_citation_count": sum(1 for check in answer_checks if check.get("valid")),
            "claim_count": len(answer_claims),
            "claims_with_valid_source": sum(1 for claim in answer_claims if claim.get("sources")),
            "source_paths": sorted({check.get("path") for check in answer_checks if check.get("valid") and check.get("path")}),
            "conflict_count": len(answer_conflicts),
            "unresolved_conflict_count": sum(1 for conflict in answer_conflicts if conflict["resolution"].get("status") == "unresolved"),
            "evidence_gap_recorded": isinstance(answer.get("evidence_gap"), dict),
        })
    directories = [
        {"path": item.get("path"), "permissions": item.get("permissions"), "read_status": item.get("read_status")}
        for item in index.get("inventory", []) if isinstance(item, dict) and item.get("kind") == "directory"
    ]
    return {
        "files": files,
        "file_count": len(files),
        "cited_file_count": sum(1 for item in files if item["cited"]),
        "uncited_file_count": sum(1 for item in files if not item["cited"]),
        "evidence_units": len(index.get("units", [])),
        "cited_evidence_units": len(cited_ids),
        "answers": len(answers),
        "claims": len(claim_links),
        "claims_with_valid_source": sum(1 for item in claim_links if item["sources"]),
        "conflicts": len(conflicts),
        "unresolved_conflicts": sum(1 for item in conflicts if item["resolution"].get("status") == "unresolved"),
        "directories": directories,
        "directory_count": len(directories),
        "answer_coverage": answer_reports,
        "answer_count": len(answer_reports),
        "answers_without_valid_citation": sum(1 for item in answer_reports if item["status"] not in NO_EVIDENCE_STATUSES and item["valid_citation_count"] == 0),
        "question_coverage": question_coverage,
        "note": "Uncited files can be irrelevant or out of scope; this report exposes coverage but does not infer omission.",
    }


def audit_case_metadata_refs(index, draft, issues):
    refs = draft.get("case_metadata_refs")
    if refs is None:
        return []
    if not isinstance(refs, list):
        issues.append(issue("case_metadata_refs_not_list", "case_metadata_refs must be a list when present"))
        return []
    metadata = index.get("case", {}).get("metadata")
    report = []
    for ref_index, ref in enumerate(refs):
        check = {"index": ref_index, "valid": False, "errors": []}
        if not isinstance(ref, dict):
            check["errors"].append(issue("case_metadata_ref_invalid", "metadata reference must be an object"))
            report.append(check)
            continue
        pointer = ref.get("pointer")
        quote = ref.get("quote")
        check.update({"path": ref.get("path"), "pointer": pointer, "quote": quote})
        if ref.get("path") != "case.json":
            check["errors"].append(issue("case_metadata_ref_path_invalid", "metadata reference path must be case.json"))
        if not isinstance(pointer, str) or (pointer and not pointer.startswith("/")):
            check["errors"].append(issue("case_metadata_ref_pointer_invalid", "metadata pointer must be an RFC 6901 string"))
        elif not _nonblank(quote):
            check["errors"].append(issue("case_metadata_ref_quote_missing", "metadata reference quote must be non-blank text"))
        else:
            value = metadata
            try:
                for raw_token in pointer.split("/")[1:] if pointer else []:
                    token = raw_token.replace("~1", "/").replace("~0", "~")
                    if isinstance(value, list):
                        value = value[int(token)]
                    elif isinstance(value, dict):
                        value = value[token]
                    else:
                        raise KeyError(token)
            except (KeyError, IndexError, TypeError, ValueError):
                check["errors"].append(issue("case_metadata_ref_pointer_unknown", "metadata pointer does not resolve"))
            else:
                source_text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
                check["source_value"] = value
                check["quote_exact"] = quote == source_text
                if quote != source_text:
                    check["errors"].append(issue("case_metadata_ref_quote_mismatch", "metadata quote must exactly equal the referenced scalar value"))
        check["valid"] = not check["errors"]
        if not check["valid"]:
            issues.extend(check["errors"])
        report.append(check)
    return report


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
        if not _nonblank(answer.get("question")):
            issues.append(issue("answer_question_missing", "each answer must retain the question text", answer_index=answer_index))
        if not _nonblank(answer.get("answer")):
            issues.append(issue("answer_text_missing", "each answer must contain non-blank answer text", answer_index=answer_index))
        citations = answer.get("citations")
        if not isinstance(citations, list):
            issues.append(
                issue("citations_not_list", "answer citations must be a list", answer_index=answer_index)
            )
            continue
        answer_status = answer.get("status", answer.get("answer_status"))
        if not citations and answer_status in NO_EVIDENCE_STATUSES:
            gap = answer.get("evidence_gap")
            missing = gap.get("missing") if isinstance(gap, dict) else answer.get("missing")
            searched = gap.get("searched") if isinstance(gap, dict) else answer.get("searched", answer.get("searches"))
            if not (
                (isinstance(missing, str) and missing.strip())
                or (isinstance(missing, list) and any(_nonblank(item) for item in missing))
            ):
                issues.append(
                    issue(
                        "missing_evidence_explanation",
                        "a no-evidence answer must explain what material or field is missing",
                        answer_index=answer_index,
                    )
                )
            if not (
                (isinstance(searched, str) and searched.strip())
                or (isinstance(searched, list) and any(_nonblank(item) for item in searched))
            ):
                issues.append(
                    issue(
                        "missing_search_scope",
                        "a no-evidence answer must record the searched scope or empty-search records",
                        answer_index=answer_index,
                    )
                )
            abstained_answers += 1
            continue
        if citations and answer_status in NO_EVIDENCE_STATUSES:
            issues.append(issue("conflicting_answer_status", "a no-evidence answer cannot also carry citations", answer_index=answer_index))
        if not citations:
            issues.append(
                issue(
                    "missing_citations",
                    "an evidence-supported answer must have citations; a no-evidence answer needs an explicit status and evidence_gap",
                    answer_index=answer_index,
                )
            )
            continue
        if answer_status not in NO_EVIDENCE_STATUSES and not (
            isinstance(answer.get("claims"), list) and answer.get("claims")
        ):
            issues.append(issue(
                "answer_claims_missing",
                "an evidence-supported answer must declare claims for claim-to-source backlinks",
                answer_index=answer_index,
            ))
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
            elif not quote.strip():
                check["errors"].append(issue("quote_blank", "quote must contain non-whitespace text"))
            else:
                check["quote_exact"] = quote in unit.get("text", "")
                if not check["quote_exact"]:
                    check["errors"].append(
                        issue("quote_mismatch", "quote is not an exact substring of the indexed evidence unit")
                    )
                else:
                    text = unit.get("text", "")
                    start = text.find(quote)
                    check["char_start"] = start
                    check["char_end"] = start + len(quote)
                    check["quote_occurrences"] = text.count(quote)
                    supplied_start = citation.get("char_start")
                    supplied_end = citation.get("char_end")
                    if supplied_start is not None or supplied_end is not None:
                        if supplied_start != check["char_start"] or supplied_end != check["char_end"]:
                            check["errors"].append(issue("quote_span_mismatch", "supplied char_start/char_end do not match the exact quote span"))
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
    draft_uncertainty = draft.get("uncertainty") if isinstance(draft.get("uncertainty"), list) else []
    claim_links = audit_claim_links(answers, checks, issues)
    conflicts = audit_conflicts(answers, checks, issues, draft_uncertainty)
    metadata_refs = audit_case_metadata_refs(index, draft, issues)
    question_coverage = audit_question_coverage(index, answers, issues)
    coverage = coverage_report(index, checks, answers, claim_links, conflicts, question_coverage)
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
            "claims": len(claim_links),
            "claims_with_valid_source": sum(1 for item in claim_links if item["sources"]),
            "conflicts": len(conflicts),
            "unresolved_conflicts": sum(1 for item in conflicts if item["resolution"].get("status") == "unresolved"),
            "case_metadata_refs": len(metadata_refs),
            "structural_issues": len(issues),
        },
        "issues": issues,
        "citation_checks": checks,
        "claim_source_links": claim_links,
        "conflict_report": conflicts,
        "coverage_report": coverage,
        "question_coverage_report": question_coverage,
        "case_metadata_ref_report": metadata_refs,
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
                if check.get("char_start") is not None:
                    citation["char_start"] = check["char_start"]
                    citation["char_end"] = check["char_end"]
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
                "char_start": check.get("char_start"),
                "char_end": check.get("char_end"),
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
    result["claim_source_links"] = report.get("claim_source_links", [])
    result["conflict_report"] = report.get("conflict_report", [])
    result["coverage_report"] = report.get("coverage_report", {})
    result["question_coverage_report"] = report.get("question_coverage_report", {})
    result["case_metadata_ref_report"] = report.get("case_metadata_ref_report", [])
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
