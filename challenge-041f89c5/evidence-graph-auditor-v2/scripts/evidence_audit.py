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
SEARCH_MODES = {"material_inventory", "executed", "prospective", "mixed"}
SEARCH_STATES = {"planned", "executed"}
DECISION_AREAS = {"background", "prior_work", "novelty", "feasibility",
                  "conflict", "research_gap"}
REQUIRED_DECISION_AREAS = {"prior_work", "novelty", "feasibility", "research_gap"}
NOVELTY_STATES = {"covered_in_scope", "residual_difference_in_scope", "unresolved"}
SCHEMA_KEYS = {"description", "type", "required", "additionalProperties",
               "title", "$schema", "$id", "$comment", "definitions", "$defs",
               "properties", "fields", "examples", "minProperties", "maxProperties"}
SCHEMA_MARKERS = {"required", "$schema", "$id", "$comment", "minProperties",
                  "maxProperties", "additionalProperties"}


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


def meaningful_value(value):
    if isinstance(value, str):
        return filled(value)
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, list):
        return any(meaningful_value(item) for item in value)
    if isinstance(value, dict):
        return any(meaningful_value(item) for item in value.values())
    return False


def valid_locator(value):
    return (filled(value) if isinstance(value, str)
            else isinstance(value, dict) and meaningful_value(value))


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


def contract_fields(contract):
    """Accept direct field maps without discarding fields named like schema keys."""
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str) and item.strip():
                fields.append(item)
            elif isinstance(item, dict):
                name = next((item.get(k) for k in ("name", "field", "key")
                             if isinstance(item.get(k), str) and item[k].strip()), None)
                if name:
                    fields.append(name)
        return list(dict.fromkeys(fields))
    if not isinstance(contract, dict):
        return []
    keys = set(contract)
    # A wrapper is recognized only when the enclosing object is schema-like.
    # Otherwise names such as title, description, type, fields and properties
    # remain ordinary output fields in a direct contract map.
    schema_shaped = (keys <= SCHEMA_KEYS or contract.get("type") == "object"
                     or bool(keys & SCHEMA_MARKERS))
    if isinstance(contract.get("properties"), dict) and schema_shaped:
        return list(dict.fromkeys(contract["properties"]))
    if ("fields" in contract and isinstance(contract["fields"], (dict, list))
            and schema_shaped):
        return contract_fields(contract["fields"])
    if isinstance(contract.get("required"), list):
        required = [x for x in contract["required"] if isinstance(x, str)]
        optional = [k for k, v in contract.items()
                    if isinstance(v, dict) and k not in SCHEMA_KEYS]
        if required or contract.get("type") == "object" or optional:
            return list(dict.fromkeys(required + optional))
    return list(contract)


def protocol_errors(ledger):
    errors = []
    question = ledger.get("question")
    if not isinstance(question, dict):
        errors.append("question must be an object")
    else:
        for field in ("object", "variables", "comparator", "outcome",
                      "falsification_condition"):
            if not meaningful_value(question.get(field)):
                errors.append(f"question.{field} must be substantive")

    search = ledger.get("search")
    if not isinstance(search, dict):
        return errors + ["search must be an object"]
    mode = search.get("mode")
    if not isinstance(mode, str) or mode not in SEARCH_MODES:
        errors.append(f"search.mode must be one of {sorted(SEARCH_MODES)}")
    for field in ("time_window", "languages", "inclusion", "exclusion",
                  "deduplication", "stopping_rule", "unsearched_sources"):
        if not meaningful_value(search.get(field)):
            errors.append(f"search.{field} must explicitly state the rule or limit")
    entries = search.get("entries")
    if not isinstance(entries, list) or not entries:
        return errors + ["search.entries must be a nonempty array"]
    statuses = set()
    planned_allowed = {"source", "status", "query", "hits_observed", "filters", "notes"}
    for index, entry in enumerate(entries):
        label = f"search.entries[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label} must be an object")
            continue
        if not filled(entry.get("source")) or not filled(entry.get("query")):
            errors.append(f"{label} requires literal source and query/inventory rule")
        state = entry.get("status")
        if not isinstance(state, str) or state not in SEARCH_STATES:
            errors.append(f"{label}.status must be planned or executed")
            continue
        statuses.add(state)
        hits = entry.get("hits_observed")
        if state == "planned":
            if hits is not None:
                errors.append(f"{label}: planned search cannot report hits_observed")
            for field, value in entry.items():
                if field not in planned_allowed and value is not None:
                    errors.append(f"{label}: planned search cannot report {field}")
        elif isinstance(hits, bool) or not isinstance(hits, int) or hits < 0:
            errors.append(f"{label}: executed search requires a nonnegative integer hits_observed")
    if mode == "prospective" and "executed" in statuses:
        errors.append("prospective search cannot contain executed entries")
    if (isinstance(mode, str) and mode in {"executed", "material_inventory"}
            and "planned" in statuses):
        errors.append(f"{mode} search cannot contain planned entries")
    if mode == "mixed" and statuses != SEARCH_STATES:
        errors.append("mixed search requires both planned and executed entries")
    return errors


def audit(ledger, material_root, expected_case_id=None):
    errors, warnings = protocol_errors(ledger), []
    if not filled(ledger.get("case_id")):
        errors.append("ledger case_id is required")
    if expected_case_id is not None and ledger.get("case_id") != expected_case_id:
        errors.append("ledger case_id does not match the current case.json")
    sources = ledger.get("sources")
    passages = ledger.get("passages")
    claims = ledger.get("claims")
    invalid_arrays = False
    for field, value in (("sources", sources), ("passages", passages),
                         ("claims", claims)):
        if not isinstance(value, list):
            errors.append(f"{field} must be an array")
            invalid_arrays = True
        elif not value:
            errors.append(f"{field} must not be empty")
    if invalid_arrays:
        return {"status": "failed", "errors": errors, "warnings": warnings}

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
        if not valid_locator(passage.get("locator")):
            errors.append(f"{pid}: a nonempty page/section/line locator is required")
        passage_rows.append({"passage_id": pid, "source_id": sid,
                             "locator": passage.get("locator"),
                             "exact_quote_match": exact})

    claim_rows, conflict_rows = [], []
    claim_ids = set()
    covered_decisions = set()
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
        areas = claim.get("decision_areas")
        valid_areas = []
        if not isinstance(areas, list) or not areas:
            errors.append(f"{cid}: decision_areas must be a nonempty array")
        else:
            for area in areas:
                if not isinstance(area, str) or area not in DECISION_AREAS:
                    errors.append(f"{cid}: invalid decision area {area!r}")
                else:
                    valid_areas.append(area)
            if not valid_areas:
                errors.append(f"{cid}: no valid decision area")
        covered_decisions.update(valid_areas)
        nearest = claim.get("nearest_source_id")
        nearest_valid = isinstance(nearest, str) and nearest in source_map
        novelty_status = claim.get("novelty_status")
        if "novelty" in valid_areas:
            if (not isinstance(novelty_status, str)
                    or novelty_status not in NOVELTY_STATES):
                errors.append(f"{cid}: invalid novelty_status")
            if kind == "unknown" and novelty_status != "unresolved":
                errors.append(f"{cid}: unknown novelty must have unresolved status")
            if (kind != "unknown" or nearest is not None) and not nearest_valid:
                errors.append(f"{cid}: nearest_source_id must name an existing source")
            if kind != "unknown":
                for field in ("shared_with_nearest", "residual_difference"):
                    if not filled(claim.get(field)):
                        errors.append(f"{cid}: {field} is required for novelty comparison")
            if novelty_status == "unresolved":
                warnings.append(f"{cid}: novelty remains unresolved")
        premise_status = claim.get("premise_status")
        if premise_status is not None and (not isinstance(premise_status, str)
                or premise_status not in {"observed", "assumed", "unknown"}):
            errors.append(f"{cid}: invalid premise_status")
        if premise_status == "assumed":
            for field in ("minimal_test", "failure_effect", "stop_condition"):
                if not filled(claim.get(field)):
                    errors.append(f"{cid}: assumed feasibility premise requires {field}")
        links = claim.get("evidence", [])
        if not isinstance(links, list):
            errors.append(f"{cid}: evidence must be an array")
            links = []
        roles = Counter()
        valid_support = False
        nearest_support = False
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
                if nearest_valid and passage_row.get("source_id") == nearest:
                    nearest_support = True
        if isinstance(kind, str) and kind in {"fact", "inference"} and not valid_support:
            errors.append(f"{cid}: {kind} lacks a verified supports passage")
        if ("novelty" in valid_areas and kind != "unknown" and nearest_valid
                and not nearest_support):
            errors.append(f"{cid}: novelty comparison lacks exact support from nearest source")
        if kind == "inference" and not filled(claim.get("reasoning")):
            errors.append(f"{cid}: inference requires explicit reasoning")
        if kind == "unknown" and not filled(claim.get("reason")):
            errors.append(f"{cid}: unknown requires a reason")
        if roles["supports"] and roles["contradicts"]:
            row = {"claim_id": cid,
                   "resolved": filled(claim.get("adjudication"))}
            conflict_rows.append(row)
            if not row["resolved"]:
                warnings.append(f"{cid}: conflicting evidence has no adjudication")
        claim_rows.append({"claim_id": cid, "kind": kind,
                           "decision_areas": sorted(set(valid_areas)),
                           "novelty_status": novelty_status,
                           "roles": dict(roles), "verified_support": valid_support})

    missing_decisions = sorted(REQUIRED_DECISION_AREAS - covered_decisions)
    if missing_decisions:
        errors.append("decision coverage missing: " + ", ".join(missing_decisions))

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

    status = "failed" if errors else ("partial" if warnings else "success")
    return {
        "status": status,
        "example_kind": ledger.get("example_kind", "not specified"),
        "case_id": ledger.get("case_id"),
        "decision_coverage": sorted(covered_decisions),
        "search_mode": ledger.get("search", {}).get("mode")
                         if isinstance(ledger.get("search"), dict) else None,
        "scope_note": "Exact-text and graph audit only; semantic support and global novelty require Agent review.",
        "counts": {"source_records": len(sources),
                   "unique_identities": len(identity_groups),
                   "passages": len(passages), "claims": len(claims),
                   "conflicting_claims": len(conflict_rows)},
        "source_ledger": [{k: v for k, v in row.items() if k != "normalized_text"}
                          for row in source_rows],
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
        lines.append(f"- `{row['claim_id']}` ({row['kind']}): areas={row.get('decision_areas', [])}; roles={row['roles']}; verified_support={row['verified_support']}")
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


def result_references(result):
    refs = defaultdict(set)
    singular = {"claim_id": "claim", "passage_id": "passage",
                "source_id": "source", "nearest_source_id": "source"}
    plural = {"claim_ids": "claim", "passage_ids": "passage", "source_ids": "source",
              "passages": "passage"}

    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in singular and isinstance(item, str) and item.strip():
                    refs[singular[key]].add(item)
                if key in plural and isinstance(item, list):
                    refs[plural[key]].update(x for x in item
                                             if isinstance(x, str) and x.strip())
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(result)
    return refs


def audit_ids(report, row_key, id_key):
    rows = report.get(row_key, [])
    if not isinstance(rows, list):
        return set()
    return {row.get(id_key) for row in rows
            if isinstance(row, dict) and isinstance(row.get(id_key), str)}


def cmd_check(args):
    errors = []
    try:
        case, result = read_json(args.case), read_json(args.result)
        audit_report = read_json(args.audit) if args.audit else None
    except ValueError as exc:
        report = {"ok": False, "errors": [str(exc)]}
        if args.out:
            write_json(args.out, report)
        print(json.dumps(report, ensure_ascii=False))
        return 1
    required = list(dict.fromkeys(["case_id"] + contract_fields(case.get("output_contract")) +
                                  ["status", "sources", "uncertainty", "change_records"]))
    missing = [field for field in required if field not in result]
    if missing:
        errors.append("missing fields: " + ", ".join(missing))
    if result.get("case_id") != case.get("case_id"):
        errors.append("case_id does not exactly match case.json")
    state = result.get("status")
    if not isinstance(state, str) or state not in FINAL_STATES:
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
    if isinstance(state, str) and state in {"partial", "failed"} and not meaningful_list(result.get("uncertainty")):
        errors.append(f"{state} requires substantive uncertainty entries explaining limits")
    for field in ("sources", "uncertainty", "change_records"):
        if field in result and not isinstance(result[field], list):
            errors.append(f"{field} must be an array")
    if not meaningful_list(result.get("change_records")):
        errors.append("change_records must document at least initialization")

    if audit_report is not None:
        audit_state = audit_report.get("status")
        if (not isinstance(audit_state, str) or audit_state not in FINAL_STATES):
            errors.append("audit report has an invalid status")
        elif state == "success" and audit_state != "success":
            errors.append("success is incompatible with a non-success evidence audit")
        if audit_report.get("case_id") != case.get("case_id"):
            errors.append("audit case_id does not exactly match case.json")
        valid = {
            "claim": audit_ids(audit_report, "claim_coverage", "claim_id"),
            "passage": audit_ids(audit_report, "passage_checks", "passage_id"),
            "source": audit_ids(audit_report, "source_ledger", "source_id"),
        }
        refs = result_references(result)
        for category in ("claim", "passage", "source"):
            unknown = sorted(refs[category] - valid[category])
            if unknown:
                errors.append(f"unknown {category} references in result: " + ", ".join(unknown))
        rows = audit_report.get("claim_coverage", [])
        required_claims = set()
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("claim_id"), str):
                    continue
                areas = row.get("decision_areas", [])
                if (isinstance(areas, list)
                        and REQUIRED_DECISION_AREAS.intersection(
                            area for area in areas if isinstance(area, str))):
                    required_claims.add(row["claim_id"])
        official_refs = result_references({field: result.get(field)
                                           for field in contract_fields(case.get("output_contract"))})
        absent = sorted(required_claims - official_refs["claim"])
        if absent:
            errors.append("decision claims missing from official result fields: " + ", ".join(absent))
    report = {"ok": not errors, "required_fields": required, "errors": errors}
    if args.audit:
        report["audit_cross_check"] = True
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
    p.add_argument("--audit", help="audit.json for status and graph-reference cross-checks")
    p.add_argument("--out")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
