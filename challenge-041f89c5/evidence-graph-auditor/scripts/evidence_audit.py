#!/usr/bin/env python3
"""Audit source identity, verbatim passages, claim links, and result contracts.

Only Python's standard library is required. Scientific support remains an Agent
judgment: this program checks structure and exact text, not semantic sufficiency.
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROLES = {"supports", "contradicts", "context"}
KINDS = {"fact", "inference", "unknown"}
FINAL_STATES = {"success", "partial", "failed"}
QUESTION_KEYS = ("object", "variables", "comparator", "outcome", "falsification_condition")
SEARCH_MODES = {"executed", "prospective", "mixed", "material_inventory"}
SEARCH_STATUSES = {"planned", "executed"}
DECISION_AREAS = {"prior_work", "novelty", "feasibility", "conflict", "research_gap", "background"}
CORE_AREAS = {"prior_work", "novelty", "feasibility"}
RESULT_FIELDS = ("results", "result", "results_summary", "retrieved_titles",
                 "records_retrieved", "screened_records", "included_records",
                 "excluded_records", "zero_results")
NOVELTY_STATES = {"covered_in_scope", "residual_difference_in_scope", "unresolved"}


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"top-level JSON must be an object: {path}")
    return value


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def compact(text):
    return re.sub(r"\s+", " ", text).strip()


def filled(value):
    return isinstance(value, str) and bool(compact(value))


def meaningful_list(value):
    return isinstance(value, list) and any(
        filled(item) or (isinstance(item, dict) and bool(item)) for item in value)


def canonical_doi(value):
    if not isinstance(value, str) or not value.strip():
        return None
    doi = value.strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi:\s*", "", doi).rstrip(". ")
    return doi or None


def identity(source):
    doi = canonical_doi(source.get("doi"))
    if doi:
        return "doi:" + doi
    title = compact(str(source.get("title", ""))).casefold()
    year = source.get("year")
    return f"title:{title}|year:{year}" if title else None


def inspect_protocol(ledger):
    errors, warnings = [], []
    question = ledger.get("question")
    if not isinstance(question, dict):
        warnings.append("question object is required for falsifiable problem definition")
        question = {}
    missing_question = [key for key in QUESTION_KEYS if not filled(question.get(key))]
    if missing_question:
        warnings.append("incomplete question fields: " + ", ".join(missing_question))
    search = ledger.get("search")
    if not isinstance(search, dict):
        warnings.append("search protocol is required; use prospective mode for planned searches")
        search = {}
    mode = search.get("mode")
    if not isinstance(mode, str) or mode not in SEARCH_MODES:
        warnings.append(f"search.mode must be one of {sorted(SEARCH_MODES)}")
    entries = search.get("entries")
    if not isinstance(entries, list):
        warnings.append("search.entries must be an array")
        entries = []
    entry_rows = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"search.entries[{index}] must be an object")
            continue
        channel = entry.get("channel")
        status = entry.get("status")
        if not filled(channel):
            errors.append(f"search.entries[{index}] needs a channel")
        if not isinstance(status, str) or status not in SEARCH_STATUSES:
            errors.append(f"search.entries[{index}] status must be planned/executed")
        if not filled(entry.get("query")):
            errors.append(f"search.entries[{index}] needs a literal query or material-inventory rule")
        hits = entry.get("hits_observed")
        if status == "planned" and hits is not None:
            errors.append(f"search.entries[{index}] planned query cannot report hits_observed")
        if status == "planned":
            if entry.get("date_executed") is not None:
                errors.append(f"search.entries[{index}] planned query cannot report date_executed")
            for field in RESULT_FIELDS:
                value = entry.get(field)
                if value is not None and value != "" and value != [] and value != {}:
                    errors.append(f"search.entries[{index}] planned query cannot report {field}")
        if status == "executed" and hits is not None and (isinstance(hits, bool) or not isinstance(hits, int) or hits < 0):
            errors.append(f"search.entries[{index}] hits_observed must be a nonnegative integer or null")
        if status == "executed" and hits is None:
            warnings.append(f"search.entries[{index}] executed query has no observed hit count")
        entry_rows.append({"channel": channel, "status": status,
                           "query": entry.get("query"), "hits_observed": hits,
                           "date_executed": entry.get("date_executed")})
    observed_statuses = {row["status"] for row in entry_rows if isinstance(row["status"], str)}
    if mode == "prospective" and "executed" in observed_statuses:
        errors.append("prospective search cannot contain executed entries; use mixed mode")
    if mode in {"executed", "material_inventory"} and "planned" in observed_statuses:
        errors.append(f"{mode} search cannot contain planned entries; use mixed mode")
    if mode == "mixed" and entries and observed_statuses != SEARCH_STATUSES:
        errors.append("mixed search requires both planned and executed entries")
    if not entries:
        warnings.append("search protocol has no executed or planned entries")
    if not filled(search.get("limits")):
        warnings.append("search.limits must state coverage and stopping limits")
    summary = {"mode": mode, "entries": entry_rows,
               "limits": search.get("limits"),
               "unsearched_sources": search.get("unsearched_sources", [])}
    return errors, warnings, {"model": question, "missing_fields": missing_question}, summary


def contract_fields(contract):
    """Accept direct maps and common JSON-Schema-like contract wrappers."""
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = next((item.get(k) for k in ("name", "field", "key")
                             if isinstance(item.get(k), str)), None)
                if name:
                    fields.append(name)
        return list(dict.fromkeys(fields))
    if not isinstance(contract, dict):
        return []
    for wrapper in ("fields", "properties"):
        if wrapper in contract:
            return contract_fields(contract[wrapper])
    if isinstance(contract.get("required"), list):
        required = [x for x in contract["required"] if isinstance(x, str)]
        optional = [k for k, v in contract.items()
                    if isinstance(v, dict) and k not in {"description", "type"}]
        return list(dict.fromkeys(required + optional))
    annotations = {"description", "type", "required", "additionalProperties",
                   "title", "$schema", "definitions"}
    return [k for k in contract if k not in annotations]


def audit(ledger, material_root, expected_case_id=None):
    errors, warnings = [], []
    if not filled(ledger.get("case_id")):
        errors.append("ledger case_id is required")
    if expected_case_id is not None and ledger.get("case_id") != expected_case_id:
        errors.append("ledger case_id does not match the current case.json")
    sources = ledger.get("sources")
    passages = ledger.get("passages")
    claims = ledger.get("claims")
    for field, value in (("sources", sources), ("passages", passages),
                         ("claims", claims)):
        if not isinstance(value, list):
            errors.append(f"{field} must be an array")
    if errors:
        return {"status": "failed", "errors": errors, "warnings": warnings}

    protocol_errors, protocol_warnings, question_summary, search_summary = inspect_protocol(ledger)
    errors.extend(protocol_errors)
    warnings.extend(protocol_warnings)

    source_map, identity_groups = {}, defaultdict(list)
    source_rows = []
    for index, source in enumerate(sources):
        label = source.get("source_id", f"sources[{index}]") if isinstance(source, dict) else f"sources[{index}]"
        if not isinstance(source, dict):
            errors.append(f"{label}: must be an object")
            continue
        sid = source.get("source_id")
        if not isinstance(sid, str) or not sid.strip():
            errors.append(f"{label}: nonempty source_id required")
            continue
        if sid in source_map:
            errors.append(f"{sid}: duplicate source_id")
        source_map[sid] = source
        if not filled(source.get("title")):
            errors.append(f"{sid}: nonempty title required")
        if source.get("doi") is not None and not isinstance(source.get("doi"), str):
            errors.append(f"{sid}: doi must be a string or null")
        if source.get("year") is not None and not isinstance(source.get("year"), int):
            errors.append(f"{sid}: year must be an integer or null")
        key = identity(source)
        if key:
            identity_groups[key].append(sid)
        else:
            warnings.append(f"{sid}: no stable bibliographic identity")
        row = {"source_id": sid, "identity_key": key,
               "title": source.get("title"), "year": source.get("year")}
        for field, hash_name in (("text_file", "text_sha256"),
                                 ("artifact_file", "artifact_sha256")):
            name = source.get(field)
            if not filled(name):
                if field == "text_file":
                    errors.append(f"{sid}: a nonempty text_file path is required")
                elif name is not None:
                    errors.append(f"{sid}: {field} must be a path string or null")
                continue
            path = Path(name)
            if not path.is_absolute():
                path = Path(material_root) / path
            if not path.is_file():
                errors.append(f"{sid}: {field} not found: {name}")
                continue
            try:
                row[hash_name] = digest(path)
                if field == "text_file":
                    row["normalized_text"] = compact(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError) as exc:
                errors.append(f"{sid}: cannot process {field}: {exc}")
        source_rows.append(row)
    text_by_source = {r["source_id"]: r.get("normalized_text", "")
                      for r in source_rows}

    passage_map = {}
    passage_rows = []
    for index, passage in enumerate(passages):
        label = passage.get("passage_id", f"passages[{index}]") if isinstance(passage, dict) else f"passages[{index}]"
        if not isinstance(passage, dict):
            errors.append(f"{label}: must be an object")
            continue
        pid, sid = passage.get("passage_id"), passage.get("source_id")
        if not isinstance(pid, str) or not pid:
            errors.append(f"{label}: nonempty passage_id required")
            continue
        if pid in passage_map:
            errors.append(f"{pid}: duplicate passage_id")
        passage_map[pid] = passage
        if not isinstance(sid, str) or sid not in source_map:
            errors.append(f"{pid}: unknown source_id {sid!r}")
        quote = passage.get("quote")
        exact = False
        if not isinstance(quote, str) or not compact(quote):
            errors.append(f"{pid}: nonempty quote required")
        elif isinstance(sid, str) and sid in text_by_source and compact(quote) in text_by_source[sid]:
            exact = True
        elif isinstance(sid, str) and sid in text_by_source:
            errors.append(f"{pid}: quote is not an exact whitespace-normalized substring")
        if not passage.get("locator"):
            warnings.append(f"{pid}: no page/section/line locator supplied")
        passage_rows.append({"passage_id": pid, "source_id": sid,
                             "locator": passage.get("locator"),
                             "exact_quote_match": exact})

    claim_rows, conflict_rows = [], []
    claim_ids = set()
    area_counts = Counter()
    used_passages = set()
    for index, claim in enumerate(claims):
        label = claim.get("claim_id", f"claims[{index}]") if isinstance(claim, dict) else f"claims[{index}]"
        if not isinstance(claim, dict):
            errors.append(f"{label}: must be an object")
            continue
        cid, kind = claim.get("claim_id"), claim.get("kind")
        if not isinstance(cid, str) or not cid:
            errors.append(f"{label}: nonempty claim_id required")
            continue
        if cid in claim_ids:
            errors.append(f"{cid}: duplicate claim_id")
        claim_ids.add(cid)
        if not filled(claim.get("text")):
            errors.append(f"{cid}: nonempty claim text required")
        if not isinstance(kind, str) or kind not in KINDS:
            errors.append(f"{cid}: kind must be one of {sorted(KINDS)}")
        areas = claim.get("decision_area")
        if not isinstance(areas, list) or not areas or any(not isinstance(area, str) or area not in DECISION_AREAS for area in areas):
            warnings.append(f"{cid}: decision_area must list valid assessment areas")
            areas = []
        area_set = set(areas)
        area_counts.update(area_set)
        links = claim.get("evidence", [])
        if not isinstance(links, list):
            errors.append(f"{cid}: evidence must be an array")
            links = []
        roles = Counter()
        valid_support = False
        for link in links:
            if not isinstance(link, dict):
                errors.append(f"{cid}: evidence links must be objects")
                continue
            pid, role = link.get("passage_id"), link.get("role")
            if not isinstance(pid, str) or pid not in passage_map:
                errors.append(f"{cid}: unknown passage_id {pid!r}")
                continue
            used_passages.add(pid)
            if not isinstance(role, str) or role not in ROLES:
                errors.append(f"{cid}/{pid}: invalid role {role!r}")
                continue
            roles[role] += 1
            passage_row = next((p for p in passage_rows if p["passage_id"] == pid), None)
            if role == "supports" and passage_row and passage_row["exact_quote_match"]:
                valid_support = True
        if isinstance(kind, str) and kind in {"fact", "inference"} and not valid_support:
            errors.append(f"{cid}: {kind} lacks a verified supports passage")
        if kind == "inference" and not filled(claim.get("reasoning")):
            errors.append(f"{cid}: inference requires explicit reasoning")
        if kind == "unknown" and not filled(claim.get("reason")):
            errors.append(f"{cid}: unknown requires a reason")
        if "novelty" in area_set:
            nearest = claim.get("nearest_work")
            if not isinstance(nearest, dict):
                if not filled(claim.get("no_nearest_work_reason")):
                    warnings.append(f"{cid}: novelty claim lacks nearest_work or no_nearest_work_reason")
            else:
                nearest_source = nearest.get("source_id")
                if not isinstance(nearest_source, str) or nearest_source not in source_map:
                    errors.append(f"{cid}: nearest_work.source_id must reference a registered source")
                for field in ("shared", "residual"):
                    if not filled(nearest.get(field)):
                        warnings.append(f"{cid}: nearest_work needs {field}")
                nearest_status = nearest.get("status")
                if not isinstance(nearest_status, str) or nearest_status not in NOVELTY_STATES:
                    warnings.append(f"{cid}: nearest_work.status must be one of {sorted(NOVELTY_STATES)}")
        if roles["supports"] and roles["contradicts"]:
            row = {"claim_id": cid,
                   "resolved": filled(claim.get("adjudication"))}
            conflict_rows.append(row)
            if not row["resolved"]:
                warnings.append(f"{cid}: conflicting evidence has no adjudication")
        claim_rows.append({"claim_id": cid, "kind": kind,
                           "decision_area": sorted(area_set),
                           "nearest_work": claim.get("nearest_work"),
                           "roles": dict(roles), "verified_support": valid_support})

    duplicate_groups = [{"identity_key": key, "source_ids": ids}
                        for key, ids in sorted(identity_groups.items()) if len(ids) > 1]
    for group in duplicate_groups:
        warnings.append("duplicate bibliographic identity: " + ", ".join(group["source_ids"]))
    source_ids = {s.get("source_id") for s in sources
                  if isinstance(s, dict) and isinstance(s.get("source_id"), str)}
    used_sources = {p.get("source_id") for p in passages
                    if isinstance(p, dict) and isinstance(p.get("source_id"), str)}
    for sid in sorted(x for x in source_ids - used_sources if isinstance(x, str)):
        warnings.append(f"{sid}: source has no registered evidence passage")
    for pid in sorted(set(passage_map) - used_passages):
        warnings.append(f"{pid}: passage is not linked to any claim")

    missing_core = sorted(CORE_AREAS - set(area_counts))
    if missing_core:
        warnings.append("decision coverage missing: " + ", ".join(missing_core))

    status = "failed" if errors else ("partial" if warnings else "success")
    return {
        "status": status,
        "example_kind": ledger.get("example_kind", "not specified"),
        "case_id": ledger.get("case_id"),
        "scope_note": "Exact-text and graph audit only; semantic support and global novelty require Agent review.",
        "counts": {"source_records": len(sources),
                   "unique_identities": len(identity_groups),
                   "passages": len(passages), "claims": len(claims),
                   "conflicting_claims": len(conflict_rows)},
        "source_ledger": [{k: v for k, v in row.items() if k != "normalized_text"}
                          for row in source_rows],
        "question_coverage": question_summary,
        "search_protocol": search_summary,
        "decision_coverage": {"claim_counts_by_area": dict(sorted(area_counts.items())),
                              "missing_core_areas": missing_core},
        "duplicate_identity_groups": duplicate_groups,
        "passage_checks": passage_rows,
        "claim_coverage": claim_rows,
        "conflicts": conflict_rows,
        "errors": errors, "warnings": warnings,
    }


def markdown(report):
    lines = ["# Evidence audit", "",
             f"Status: **{report['status']}**", "",
             report.get("scope_note", ""), "",
             "## Counts", ""]
    for key, value in report.get("counts", {}).items():
        lines.append(f"- {key}: {value}")
    lines += ["", "## Question and decision coverage", "",
              "- Missing question fields: " + (", ".join(report.get("question_coverage", {}).get("missing_fields", [])) or "none"),
              "- Missing core decision areas: " + (", ".join(report.get("decision_coverage", {}).get("missing_core_areas", [])) or "none"),
              "- Search mode: " + str(report.get("search_protocol", {}).get("mode")),
              "- Search limits: " + str(report.get("search_protocol", {}).get("limits"))]
    for entry in report.get("search_protocol", {}).get("entries", []):
        lines.append("- Search `{status}` {channel}: {query}; hits={hits}; date={date}".format(
            status=entry.get("status"), channel=entry.get("channel"), query=entry.get("query"),
            hits=entry.get("hits_observed"), date=entry.get("date_executed")))
    lines += ["", "## Source identity and hashes", "",
              "| source | identity | text SHA-256 | artifact SHA-256 |",
              "|---|---|---|---|"]
    for row in report.get("source_ledger", []):
        lines.append("| {source_id} | {identity_key} | {text} | {artifact} |".format(
            source_id=row.get("source_id"), identity_key=row.get("identity_key"),
            text=row.get("text_sha256", "unavailable"),
            artifact=row.get("artifact_sha256", "unavailable")))
    lines += ["", "## Claims and conflicts", ""]
    for row in report.get("claim_coverage", []):
        lines.append(f"- `{row['claim_id']}` ({row['kind']}): roles={row['roles']}; verified_support={row['verified_support']}")
    for row in report.get("conflicts", []):
        lines.append(f"- Conflict `{row['claim_id']}`: adjudicated={row['resolved']}")
    for title in ("errors", "warnings"):
        lines += ["", "## " + title.capitalize(), ""]
        values = report.get(title, [])
        lines.extend(f"- {item}" for item in values) if values else lines.append("- None")
    lines += ["", "Machine validation does not establish semantic support or global novelty.", ""]
    return "\n".join(lines)


def cmd_audit(args):
    try:
        ledger = read_json(args.ledger)
        expected_case_id = read_json(args.case).get("case_id") if args.case else None
        report = audit(ledger, args.material_root, expected_case_id)
    except ValueError as exc:
        report = {"status": "failed", "errors": [str(exc)], "warnings": []}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "audit.json", report)
    (out / "audit.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"],
                      "errors": len(report.get("errors", [])),
                      "warnings": len(report.get("warnings", [])),
                      "out": str(out)}, ensure_ascii=False))
    return 1 if report["status"] == "failed" else 0


def cmd_init(args):
    try:
        case = read_json(args.case)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if "case_id" not in case:
        print("case.json lacks case_id", file=sys.stderr)
        return 1
    path = Path(args.out)
    if path.exists():
        print(f"refusing to overwrite existing result: {path}", file=sys.stderr)
        return 1
    result = {field: None for field in contract_fields(case.get("output_contract"))}
    result.update({"case_id": case["case_id"], "status": "in_progress",
                   "sources": [], "uncertainty": [],
                   "change_records": [{"stage": "initialized",
                                       "change": "created contract-preserving skeleton"}]})
    try:
        write_json(path, result)
    except OSError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps({"status": "in_progress", "out": str(path),
                      "contract_fields": contract_fields(case.get("output_contract"))}, ensure_ascii=False))
    return 0


def cmd_check(args):
    errors = []
    try:
        case, result = read_json(args.case), read_json(args.result)
    except ValueError as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}, ensure_ascii=False))
        return 1
    required = list(dict.fromkeys(["case_id"] + contract_fields(case.get("output_contract")) +
                                  ["status", "sources", "uncertainty", "change_records"]))
    missing = [field for field in required if field not in result]
    if missing:
        errors.append("missing fields: " + ", ".join(missing))
    if result.get("case_id") != case.get("case_id"):
        errors.append("case_id does not exactly match case.json")
    state = result.get("status")
    if state not in FINAL_STATES:
        errors.append(f"status must be one of {sorted(FINAL_STATES)}")
    if state == "success":
        null_fields = [field for field in required if result.get(field) is None]
        if null_fields:
            errors.append("success contains null required fields: " + ", ".join(null_fields))
        empty_fields = [field for field in required if field != "uncertainty" and
                        (field not in result or
                         (isinstance(result.get(field), str) and not result[field].strip()) or
                         (isinstance(result.get(field), (list, dict)) and not result[field]))]
        if empty_fields:
            errors.append("success contains empty required fields: " + ", ".join(empty_fields))
    if state in {"partial", "failed"} and not meaningful_list(result.get("uncertainty")):
        errors.append(f"{state} requires substantive uncertainty entries explaining limits")
    for field in ("sources", "uncertainty", "change_records"):
        if field in result and not isinstance(result[field], list):
            errors.append(f"{field} must be an array")
    if not meaningful_list(result.get("change_records")):
        errors.append("change_records must document at least initialization")
    report = {"ok": not errors, "required_fields": required, "errors": errors}
    if args.out:
        write_json(args.out, report)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if errors else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("audit")
    p.add_argument("--ledger", required=True)
    p.add_argument("--material-root", required=True)
    p.add_argument("--case", help="optional current case.json for case_id matching")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_audit)
    p = sub.add_parser("init-result")
    p.add_argument("--case", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_init)
    p = sub.add_parser("check-result")
    p.add_argument("--case", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
