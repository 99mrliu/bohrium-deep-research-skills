#!/usr/bin/env python3
"""Audit source-bound literature search quality, screening, and omissions.

The tool executes no network requests. It consumes retained search-run responses,
uses declared scope rules, and emits a reproducible screening/coverage account.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path


def read_json(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pick(data, *names, default=None):
    for name in names:
        value = data.get(name)
        if value not in (None, "", []):
            return value
    return default


def norm_text(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def compact_title(value):
    if isinstance(value, list):
        value = value[0] if value else ""
    return "".join(character for character in norm_text(value) if character.isalnum())


def norm_doi(value):
    if not value:
        return None
    text = norm_text(value)
    text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text)
    match = re.search(r"10\.\d{4,9}/[^\s]+", text)
    return match.group(0).rstrip(".,;)])") if match else None


def term_matches(term, text):
    """Match normalized terms on lexical boundaries, not arbitrary substrings."""
    needle = norm_text(term)
    if not needle:
        return False
    return re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", text) is not None


def raw_candidates(run):
    if isinstance(run.get("candidates"), list):
        return run["candidates"]
    response = run.get("response", run)
    if isinstance(response, dict) and isinstance(response.get("message"), dict):
        response = response["message"]
    if isinstance(response, dict):
        if isinstance(response.get("items"), list):
            return response["items"]
        if isinstance(response.get("resultList"), dict):
            return response["resultList"].get("result", [])
        if isinstance(response.get("results"), list):
            return response["results"]
    return []


def candidate_entries(run):
    """Return (source index, candidate, pointer relative to the run object)."""
    if isinstance(run.get("candidates"), list):
        return [(index, item, f"/candidates/{index}") for index, item in enumerate(run["candidates"])]
    response = run.get("response", run)
    if isinstance(response, dict) and isinstance(response.get("message"), dict):
        items = response["message"].get("items", [])
        return [(index, item, f"/response/message/items/{index}") for index, item in enumerate(items)] if isinstance(items, list) else []
    if isinstance(response, dict):
        for key in ("items", "results"):
            if isinstance(response.get(key), list):
                return [(index, item, f"/response/{key}/{index}") for index, item in enumerate(response[key])]
        if isinstance(response.get("resultList"), dict) and isinstance(response["resultList"].get("result"), list):
            return [(index, item, f"/response/resultList/result/{index}") for index, item in enumerate(response["resultList"]["result"])]
    return []


def load_runs(path):
    payload = read_json(path)
    if isinstance(payload, list):
        runs = payload
    elif isinstance(payload.get("runs"), list):
        runs = payload["runs"]
    else:
        runs = [payload]
    normalized = []
    root_pointer = "" if isinstance(payload, list) else "/runs"
    for index, run in enumerate(runs):
        if not isinstance(run, dict):
            continue
        copied = dict(run)
        copied["_path"] = str(path)
        copied["_pointer"] = f"{path}#{root_pointer}/{index}"
        copied["run_id"] = str(pick(copied, "run_id", "id", default=f"run-{index + 1}"))
        normalized.append(copied)
    return normalized


def extract_facets(scope):
    facets = []
    raw_facets = scope.get("facets", [])
    if isinstance(raw_facets, dict):
        raw_facets = [{"id": key, "terms": value} for key, value in raw_facets.items()]
    for index, facet in enumerate(raw_facets):
        if isinstance(facet, str):
            facets.append({"id": f"facet-{index + 1}", "label": facet, "terms": [facet], "required": True})
        elif isinstance(facet, dict):
            terms = pick(facet, "terms", "include", "synonyms", default=[])
            if isinstance(terms, str):
                terms = [terms]
            facets.append({"id": str(pick(facet, "id", "name", default=f"facet-{index + 1}")), "label": str(pick(facet, "label", "name", default=f"Facet {index + 1}")), "terms": [str(term) for term in terms], "required": facet.get("required", True)})
    if not facets:
        terms = pick(scope, "include_all", "required_terms", default=[])
        if isinstance(terms, str):
            terms = [terms]
        facets = [{"id": f"facet-{index + 1}", "label": term, "terms": [term], "required": True} for index, term in enumerate(terms)]
    return facets


def screening_decision(candidate, facets, exclusions, scope):
    supplied = candidate.get("screening")
    if isinstance(supplied, dict) and supplied.get("decision") in {"include", "exclude", "review"} and norm_text(supplied.get("rationale")):
        return {"decision": supplied["decision"], "criterion_ids": supplied.get("criterion_ids") or ["supplied_assessment"], "rationale": str(supplied["rationale"]), "matched_facets": supplied.get("matched_facets", []), "evidence_fields": supplied.get("evidence_fields") or ["supplied_assessment"], "origin": "supplied_assessment"}
    title = candidate.get("title", "")
    if isinstance(title, list):
        title = title[0] if title else ""
    abstract = candidate.get("abstract", "") or candidate.get("abstractText", "")
    keywords = candidate.get("keywords", [])
    if isinstance(keywords, list):
        keywords = " ".join(str(item.get("value", item)) if isinstance(item, dict) else str(item) for item in keywords)
    fields = {"title": norm_text(title), "abstract": norm_text(abstract), "keywords": norm_text(keywords)}
    haystack = " ".join(fields.values())
    matched_exclusions = [term for term in exclusions if term_matches(term, haystack)]
    if matched_exclusions:
        return {"decision": "exclude", "criterion_ids": ["EXPLICIT_EXCLUSION"], "rationale": "Explicit exclusion term(s) present: " + ", ".join(matched_exclusions), "matched_facets": [], "evidence_fields": [name for name, text in fields.items() if any(norm_text(term) in text for term in matched_exclusions)], "origin": "declared_rule"}
    matched = []
    missing = []
    matched_fields = set()
    for facet in facets:
        hits = [term for term in facet["terms"] if term_matches(term, haystack)]
        if hits:
            matched.append({"facet_id": facet["id"], "terms": hits})
            matched_fields.update(name for name, text in fields.items() if any(term_matches(term, text) for term in hits))
        elif facet["required"]:
            missing.append(facet["id"])
    available_text = bool(norm_text(title) or norm_text(abstract) or norm_text(keywords))
    if not available_text:
        return {"decision": "review", "criterion_ids": ["METADATA_MISSING"], "rationale": "No title, abstract, or keywords are available for relevance screening.", "matched_facets": [], "evidence_fields": [], "origin": "conservative_fallback"}
    if not facets:
        return {"decision": "review", "criterion_ids": ["SCOPE_UNDECLARED"], "rationale": "No explicit inclusion facets or case-supplied decision; relevance is not guessed.", "matched_facets": [], "evidence_fields": sorted(matched_fields), "origin": "conservative_fallback"}
    if missing:
        if not abstract and scope.get("abstract_required_for_exclusion", True):
            return {"decision": "review", "criterion_ids": ["ABSTRACT_REQUIRED", "FACET_UNVERIFIED"], "rationale": "Required facet(s) not verified and abstract is unavailable: " + ", ".join(missing), "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "conservative_fallback"}
        return {"decision": "exclude", "criterion_ids": ["REQUIRED_FACET_ABSENT"], "rationale": "Required facet(s) absent from declared searchable text: " + ", ".join(missing), "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "declared_rule"}
    if not matched and scope.get("include_any"):
        include_any = scope["include_any"] if isinstance(scope["include_any"], list) else [scope["include_any"]]
        if not any(norm_text(term) in haystack for term in include_any):
            return {"decision": "review", "criterion_ids": ["INCLUDE_ANY_UNVERIFIED"], "rationale": "No declared include-any term was verified.", "matched_facets": [], "evidence_fields": [], "origin": "conservative_fallback"}
    if not abstract and scope.get("abstract_required_for_inclusion", False):
        return {"decision": "review", "criterion_ids": ["ABSTRACT_REQUIRED_FOR_INCLUSION"], "rationale": "Title/keyword facets matched, but this case requires abstract evidence for inclusion.", "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "conservative_fallback"}
    criterion_ids = [item["facet_id"] for item in matched]
    return {"decision": "include", "criterion_ids": criterion_ids, "rationale": "All required declared facets matched in retained source text.", "matched_facets": matched, "evidence_fields": sorted(matched_fields), "origin": "declared_rule"}


def required_contract_fields(contract):
    if isinstance(contract, list):
        return [entry if isinstance(entry, str) else entry.get("name") for entry in contract if isinstance(entry, str) or isinstance(entry, dict)]
    if not isinstance(contract, dict):
        return []
    names = []
    for key in ("required", "fields"):
        value = contract.get(key)
        if isinstance(value, list):
            names.extend(entry if isinstance(entry, str) else entry.get("name") for entry in value if isinstance(entry, (str, dict)))
    if isinstance(contract.get("properties"), dict):
        names.extend(contract["properties"].keys())
    if not names:
        names.extend(key for key in contract if not key.startswith("$"))
    return list(dict.fromkeys(name for name in names if name))


def satisfy_contract(result, contract, limitations):
    for name in required_contract_fields(contract):
        if name in result:
            continue
        token = name.lower()
        mapping = {"query": "research_question", "candidate": "candidates", "result": "included", "screen": "screening_log", "rank": "ranking_method", "source": "sources", "evidence": "replay", "coverage": "coverage", "omission": "omissions", "uncertain": "uncertainty", "limitation": "uncertainty", "change": "change_records", "count": "counts", "metric": "quality_comparison", "artifact": "artifacts", "status": "status"}
        target = next((value for key, value in mapping.items() if key in token), None)
        if target and target in result:
            result[name] = result[target]
        elif "case" in token and "id" in token:
            result[name] = result["case_id"]
        else:
            result[name] = [] if token.endswith("s") else None
            limitations.append(f"Output-contract field {name!r} lacks a supported value; left empty rather than inferred.")


def baseline_match(row, previous_records):
    """Prefer DOI; title-only fallback cannot override conflicting explicit DOIs."""
    if any(row["doi"] and item["doi"] == row["doi"] for item in previous_records):
        return "seen_in_previous", "doi"
    if row["title"] and any(item["title"] == row["title"] and not item["doi"] for item in previous_records):
        return "seen_in_previous", "normalized_title_without_previous_doi"
    return "not_in_previous", "no_matching_identity"


def execute(args):
    case_path = Path(args.case).resolve()
    out_dir = Path(args.output).resolve()
    work_dir = Path(args.work).resolve() if args.work else out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    case = read_json(case_path)
    def display_path(path):
        if args.relative_paths:
            try:
                return str(Path(path).resolve().relative_to(case_path.parent))
            except ValueError:
                return str(path)
        return str(path)
    case_id = str(pick(case, "case_id", "id", default=case_path.parent.name))
    limitations = []
    question = str(pick(case, "research_question", "question", "query", default=""))
    scope = pick(case, "scope", "search_scope", "subscription", default={})
    window = pick(case, "window", "time_window", default={})
    scaffold = {"case_id": case_id, "status": "partial", "candidates": [], "sources": [], "uncertainty": ["Search audit has not completed."], "change_records": []}
    satisfy_contract(scaffold, case.get("output_contract", {}), scaffold["uncertainty"])
    save_json(out_dir / "result.json", scaffold)
    run_value = args.runs or pick(case, "search_runs", "run_files", "sources")
    if isinstance(run_value, (str, Path)):
        run_value = [run_value]
    run_paths = []
    for value in run_value or []:
        value = pick(value, "path", "file") if isinstance(value, dict) else value
        if value:
            path = Path(value)
            run_paths.append((case_path.parent / path).resolve() if not path.is_absolute() else path.resolve())
    if not run_paths:
        raise ValueError("No retained search-run response declared; a successful empty search cannot be inferred.")
    runs = []
    sources = []
    for path in run_paths:
        try:
            loaded = load_runs(path)
            for run in loaded:
                run["_path"] = display_path(path)
                run["_pointer"] = run["_pointer"].replace(str(path), display_path(path), 1)
            runs.extend(loaded)
            sources.append({"path": display_path(path), "sha256": digest_file(path), "run_count": len(loaded), "status": "read"})
        except (OSError, json.JSONDecodeError) as error:
            sources.append({"path": display_path(path), "status": "failed", "error": str(error)})
            limitations.append(f"Unreadable search-run file {path}: {error}")
    facets = extract_facets(scope)
    exclusion_terms = pick(scope, "exclude_terms", "exclusions", default=[])
    if isinstance(exclusion_terms, str):
        exclusion_terms = [exclusion_terms]

    previous_value = args.previous or pick(case, "previous_snapshot", "baseline_snapshot")
    previous_records = []
    previous_status = "not_supplied"
    if previous_value:
        previous_path = Path(previous_value)
        previous_path = (case_path.parent / previous_path).resolve() if not previous_path.is_absolute() else previous_path.resolve()
        try:
            previous_payload = read_json(previous_path)
            if isinstance(previous_payload, dict):
                previous_payload = pick(previous_payload, "items", "records", "results", default=[])
            for item in previous_payload if isinstance(previous_payload, list) else []:
                if not isinstance(item, dict):
                    continue
                doi = norm_doi(pick(item, "doi", "DOI"))
                title = compact_title(item.get("title"))
                previous_records.append({"doi": doi, "title": title})
            previous_status = "loaded"
            sources.append({"path": display_path(previous_path), "sha256": digest_file(previous_path), "role": "previous_snapshot", "status": "read"})
        except (OSError, json.JSONDecodeError) as error:
            previous_status = "failed"
            limitations.append(f"Previous snapshot could not be read: {error}")

    candidate_rows = []
    coverage = []
    executed_sources = set()
    executed_families = set()
    for run in runs:
        source = str(pick(run, "source", "database", default="undeclared_source"))
        family = str(pick(run, "query_family", "family", default="undeclared_family"))
        status = str(pick(run, "status", default="success" if raw_candidates(run) else "unknown"))
        query = pick(run, "query", "query_string", "request")
        if status == "success":
            executed_sources.add(source)
            executed_families.add(family)
        if status != "success":
            limitations.append(f"Run {run['run_id']} ({source}) was {status}; its result set is not claimed complete.")
        run_window = pick(run, "window", "time_window", default={})
        if window and run_window and run_window != window:
            limitations.append(f"Run {run['run_id']} window differs from case window; delayed/boundary coverage needs review.")
        candidates = raw_candidates(run)
        coverage.append({"run_id": run["run_id"], "source": source, "query_family": family, "query": query, "status": status, "candidate_count": len(candidates), "window": run_window or window, "response_locator": run["_pointer"], "error": run.get("error")})
        for source_index, candidate, relative_pointer in candidate_entries(run):
            if not isinstance(candidate, dict):
                continue
            title = candidate.get("title", "")
            if isinstance(title, list):
                title = title[0] if title else ""
            doi = norm_doi(pick(candidate, "doi", "DOI"))
            candidate_rows.append({"candidate": candidate, "title": str(title), "doi": doi, "run_id": run["run_id"], "source": source, "query": query, "query_family": family, "locator": f"{run['_pointer']}{relative_pointer}", "screening": screening_decision(candidate, facets, exclusion_terms, scope)})

    # Exact DOI/title grouping only reduces duplicate screening; it does not assert a version relationship.
    seen_units = {}
    reviewed = []
    duplicate_count = 0
    for row in candidate_rows:
        exact_key = "doi:" + row["doi"] if row["doi"] else "title:" + compact_title(row["title"]) if row["title"] else row["locator"]
        row["exact_review_key"] = exact_key
        row["baseline_membership"] = "unknown"
        row["baseline_match_basis"] = "previous_snapshot_unavailable"
        if previous_status == "loaded":
            row["baseline_membership"], row["baseline_match_basis"] = baseline_match(row, previous_records)
        if exact_key in seen_units:
            duplicate_count += 1
            row["duplicate_of"] = seen_units[exact_key]
            row["screening"]["review_action"] = "exact_duplicate_linked_not_double_counted"
        else:
            seen_units[exact_key] = row["locator"]
            row["duplicate_of"] = None
            reviewed.append(row)

    def rank_key(row):
        matched_count = len(row["screening"].get("matched_facets", []))
        metadata_count = sum(bool(row["candidate"].get(key)) for key in ("title", "abstract", "doi", "DOI"))
        return (row["screening"]["decision"] == "include", matched_count, metadata_count, row["title"])

    included = sorted((row for row in reviewed if row["screening"]["decision"] == "include"), key=rank_key, reverse=True)
    excluded = [row for row in reviewed if row["screening"]["decision"] == "exclude"]
    needs_review = [row for row in reviewed if row["screening"]["decision"] == "review"]

    known_items = pick(case, "known_items", "recall_probes", default=[])
    probes = []
    candidate_dois = {row["doi"] for row in candidate_rows if row["doi"]}
    candidate_titles = {compact_title(row["title"]) for row in candidate_rows if row["title"]}
    for probe in known_items:
        if not isinstance(probe, dict):
            continue
        doi = norm_doi(pick(probe, "doi", "DOI"))
        title = compact_title(probe.get("title"))
        doi_match = bool(doi and doi in candidate_dois)
        title_rows = [row for row in candidate_rows if title and compact_title(row["title"]) == title]
        title_match = bool(title_rows) and (not doi or any(not row["doi"] for row in title_rows))
        found = doi_match or title_match
        probes.append({"id": pick(probe, "id", "doi", "title"), "found_in_retained_candidates": found, "match_basis": "DOI" if doi and doi in candidate_dois else "normalized_title" if title and title in candidate_titles else None})
        if not found:
            limitations.append(f"Known-item probe {pick(probe, 'id', 'doi', 'title')} was not found; inspect query/source coverage without claiming global absence.")

    expected_sources = set(pick(scope, "expected_sources", "sources", default=[]))
    expected_families = set(pick(scope, "query_families", "expected_query_families", default=[]))
    for source in sorted(expected_sources - executed_sources):
        limitations.append(f"Expected source {source} has no successful retained run.")
    for family in sorted(expected_families - executed_families):
        limitations.append(f"Expected query family {family} has no successful retained run.")
    if previous_status != "loaded":
        limitations.append("Previous snapshot was not available; 'not previously seen' cannot be asserted.")
    if any(row["screening"]["decision"] == "review" for row in reviewed):
        limitations.append("Some records require relevance review because metadata or scope evidence is insufficient.")

    comparison = {"status": "not_estimated", "reason": "No verified same-window/source/budget baseline was supplied.", "current": {"unique_candidates": len(reviewed), "included": len(included), "exact_duplicate_candidates": duplicate_count, "successful_runs": sum(item["status"] == "success" for item in coverage), "known_item_recall": sum(item["found_in_retained_candidates"] for item in probes) / len(probes) if probes else None}}
    baseline = case.get("baseline_metrics")
    if isinstance(baseline, dict) and baseline.get("same_window_source_budget_verified") is True:
        comparison = {"status": "computed", "design": "Case-declared baseline with verified same window, sources, and budget", "current": comparison["current"], "baseline": baseline.get("metrics", {}), "delta": {key: comparison["current"].get(key) - value for key, value in baseline.get("metrics", {}).items() if isinstance(value, (int, float)) and isinstance(comparison["current"].get(key), (int, float))}}

    counts = Counter(row["screening"]["decision"] for row in reviewed)
    counts.update({"raw_candidates": len(candidate_rows), "unique_review_units": len(reviewed), "exact_duplicate_candidates": duplicate_count, "runs": len(runs), "known_items_found": sum(item["found_in_retained_candidates"] for item in probes), "known_items_total": len(probes)})
    result = {
        "case_id": case_id,
        "research_question": question,
        "window": window,
        "scope": {"facets": facets, "exclusions": exclusion_terms, "raw": scope},
        "candidates": candidate_rows,
        "included": included,
        "excluded": excluded,
        "needs_review": needs_review,
        "incremental_results": [{"locator": row["locator"], "exact_review_key": row["exact_review_key"], "baseline_membership": row["baseline_membership"], "baseline_match_basis": row["baseline_match_basis"]} for row in reviewed],
        "screening_log": [{"locator": row["locator"], **row["screening"]} for row in candidate_rows],
        "ranking_method": "Included first; then matched required-facet count, available metadata count, and title. This is relevance transparency, not scientific-quality scoring.",
        "coverage": coverage,
        "known_item_probes": probes,
        "omissions": list(dict.fromkeys(limitations)),
        "quality_comparison": comparison,
        "counts": dict(sorted(counts.items())),
        "status": "partial" if limitations else "complete",
        "sources": sources,
        "uncertainty": list(dict.fromkeys(limitations)),
        "change_records": [{"type": "exact_duplicate_link", "duplicate": row["locator"], "canonical": row["duplicate_of"]} for row in candidate_rows if row["duplicate_of"]] + [{"type": "supplied_screening_assessment", "locator": row["locator"], "decision": row["screening"]["decision"], "rationale": row["screening"]["rationale"]} for row in candidate_rows if row["screening"].get("origin") == "supplied_assessment"],
        "artifacts": ["result.json", "screening.csv", "coverage.md", "replay.json"],
    }
    replay = {"case_id": case_id, "input_case": {"path": display_path(case_path), "sha256": digest_file(case_path)}, "search_runs": coverage, "scope": result["scope"], "previous_snapshot_status": previous_status, "algorithm_version": "search-quality-auditor-2.0", "command": "python3 scripts/audit_search.py --case /input/case.json --output /app/output --work /app/work"}
    result["replay"] = replay
    satisfy_contract(result, case.get("output_contract", {}), limitations)
    result["uncertainty"] = list(dict.fromkeys(limitations))
    result["omissions"] = result["uncertainty"]
    result["status"] = "partial" if limitations else "complete"
    save_json(out_dir / "result.json", result)
    save_json(out_dir / "replay.json", replay)
    save_json(work_dir / "audit_state.json", {"case_id": case_id, "status": result["status"], "counts": result["counts"]})
    columns = ["locator", "run_id", "source", "doi", "title", "decision", "criterion_ids", "rationale", "baseline_membership", "duplicate_of"]
    with (out_dir / "screening.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in candidate_rows:
            writer.writerow({"locator": row["locator"], "run_id": row["run_id"], "source": row["source"], "doi": row["doi"] or "", "title": row["title"], "decision": row["screening"]["decision"], "criterion_ids": ";".join(row["screening"]["criterion_ids"]), "rationale": row["screening"]["rationale"], "baseline_membership": row["baseline_membership"], "duplicate_of": row["duplicate_of"] or ""})
    lines = [f"# 检索覆盖与遗漏审计：{case_id}", "", "本报告只覆盖保留的查询响应；不推断全球文献覆盖率。", "", "| Run | 来源 | 查询族 | 状态 | 候选数 | 查询 |", "|---|---|---|---|---:|---|"]
    for item in coverage:
        query_display = str(item["query"]).replace("|", "\\|")
        lines.append(f"| {item['run_id']} | {item['source']} | {item['query_family']} | {item['status']} | {item['candidate_count']} | {query_display} |")
    lines.extend(["", "## 已知文献回召探针", ""])
    lines.extend([f"- {probe['id']}：{'已回召' if probe['found_in_retained_candidates'] else '未回召，需检查覆盖'}（{probe['match_basis'] or '无匹配'}）。" for probe in probes])
    lines.extend(["", "## 遗漏边界与未完成项", ""] + [f"- {item}" for item in result["uncertainty"]])
    (out_dir / "coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--runs", action="append", help="Retained search-run JSON; repeatable")
    parser.add_argument("--previous", help="Previous snapshot JSON override")
    parser.add_argument("--output", required=True)
    parser.add_argument("--work")
    parser.add_argument("--relative-paths", action="store_true", help="Render evidence paths relative to the case directory for portable examples")
    args = parser.parse_args()
    try:
        result = execute(args)
    except Exception as error:
        print(f"search audit failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "counts": result["counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
