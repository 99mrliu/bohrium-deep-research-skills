#!/usr/bin/env python3
"""Deterministic provenance and claim-evidence checks for systematic reviews."""
import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path


def load_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def save_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def normalized(text):
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rows(value, key):
    if isinstance(value, list):
        return value
    return value.get(key, [])


def case_identifier(case):
    return case.get("case_id") or case.get("id") or "unknown_case"


def contract_fields(contract):
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get("name") for x in contract if isinstance(x, (str, dict))]
    if not isinstance(contract, dict):
        return []
    for key in ("fields", "required"):
        if isinstance(contract.get(key), list):
            return [x if isinstance(x, str) else x.get("name") for x in contract[key] if isinstance(x, (str, dict))]
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"])
    schema_words = {"type", "description", "additionalProperties", "$schema"}
    if not schema_words.intersection(contract):
        return list(contract)
    return []


def empty_value(name):
    if name in {"status"}:
        return "partial"
    if name in {"status_reason", "summary", "review_summary", "conclusion"}:
        return "Review not yet executed."
    if any(word in name for word in ("sources", "uncertainty", "records", "matrix", "claims", "conclusions", "gaps", "conflicts", "appraisal", "screening", "queries", "changes")):
        return []
    return {}


def command_scaffold(args):
    case = load_json(args.case)
    fields = contract_fields(case.get("output_contract"))
    standard = ["case_id", "status", "status_reason", "review", "evidence_matrix", "sources", "uncertainty", "change_records"]
    result = {name: empty_value(name) for name in dict.fromkeys(standard + fields)}
    result["case_id"] = case_identifier(case)
    result["status"] = "partial"
    result["status_reason"] = "Scaffold only; review execution has not been validated."
    result["uncertainty"] = ["No evidence has yet been audited."]
    result["change_records"] = []
    result["run_context"] = {
        "case_sha256": sha256(args.case),
        "task_sha256": sha256(args.task),
        "output_contract_fields": fields,
    }
    save_json(args.out, result)
    print(f"scaffold: case_id={result['case_id']}; contract_fields={len(fields)}; status=partial")


def command_freeze(args):
    registry = load_json(args.registry)
    base = Path(args.registry).resolve().parent
    frozen = []
    for source in rows(registry, "sources"):
        item = dict(source)
        text_path = Path(item["text_path"])
        if not text_path.is_absolute():
            text_path = base / text_path
        text_path = text_path.resolve()
        if not text_path.is_file():
            raise ValueError(f"source text not found: {text_path}")
        item["text_path"] = str(text_path)
        item["content_sha256"] = sha256(text_path)
        frozen.append(item)
    save_json(args.out, {"sources": frozen})
    print(f"freeze: {len(frozen)} source texts hashed")


def canonical_doi(source):
    doi = source.get("doi") or ""
    return re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi.strip().lower()).rstrip(".")


def page_texts(path):
    text = Path(path).read_text(encoding="utf-8")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages or [""]


def command_audit(args):
    registry = load_json(args.registry)
    sources = rows(registry, "sources")
    evidence = rows(load_json(args.evidence), "evidence")
    claims = rows(load_json(args.claims), "claims")
    errors, warnings = [], []
    source_map = {}
    doi_map = {}
    for source in sources:
        sid = source.get("source_id")
        if not sid or sid in source_map:
            errors.append(f"E_SOURCE_ID: missing or duplicate source_id {sid!r}")
            continue
        source_map[sid] = source
        path = Path(source.get("text_path", ""))
        if not path.is_file():
            errors.append(f"E_SOURCE_MISSING:{sid}: {path}")
            continue
        actual = sha256(path)
        if actual != source.get("content_sha256"):
            errors.append(f"E_SOURCE_CHANGED:{sid}: expected {source.get('content_sha256')}, got {actual}")
        if source.get("metadata_status") not in {"provided", "resolved", "unverified"}:
            errors.append(f"E_METADATA_STATUS:{sid}: use provided, resolved, or unverified")
        doi = canonical_doi(source)
        if doi:
            doi_map.setdefault(doi, []).append(sid)
    for doi, sids in doi_map.items():
        if len(sids) > 1:
            unresolved = [sid for sid in sids if not source_map[sid].get("duplicate_of")]
            if unresolved:
                errors.append(f"E_DUPLICATE_IDENTITY:{doi}: mark all duplicate records with duplicate_of; unresolved={unresolved}")

    evidence_map = {}
    conflict_groups = {}
    for item in evidence:
        eid = item.get("evidence_id")
        if not eid or eid in evidence_map:
            errors.append(f"E_EVIDENCE_ID: missing or duplicate evidence_id {eid!r}")
            continue
        evidence_map[eid] = item
        sid = item.get("source_id")
        source = source_map.get(sid)
        if not source:
            errors.append(f"E_EVIDENCE_SOURCE:{eid}: unknown source_id {sid!r}")
            continue
        locator = item.get("locator") or {}
        page = locator.get("page")
        quote = item.get("quote") or ""
        if not isinstance(page, int) or page < 1 or not locator.get("section") or not normalized(quote):
            errors.append(f"E_LOCATOR:{eid}: page>=1, section, and exact quote are required")
            continue
        path = Path(source.get("text_path", ""))
        if not path.is_file():
            continue
        pages = page_texts(path)
        if page > len(pages) or normalized(quote) not in normalized(pages[page - 1]):
            errors.append(f"E_QUOTE:{eid}: quote not found on {sid} page {page}")
        group = item.get("outcome_group")
        direction = item.get("direction")
        if group and direction:
            conflict_groups.setdefault(group, set()).add(direction)
    conflict_groups = {group: sorted(values) for group, values in conflict_groups.items() if len(values) > 1}

    claim_ids = set()
    unsupported = []
    for claim in claims:
        cid = claim.get("claim_id")
        if not cid or cid in claim_ids:
            errors.append(f"E_CLAIM_ID: missing or duplicate claim_id {cid!r}")
            continue
        claim_ids.add(cid)
        kind = claim.get("claim_class")
        if kind not in {"material_fact", "inference", "uncertain"}:
            errors.append(f"E_CLAIM_CLASS:{cid}: {kind!r}")
        links = claim.get("evidence") or []
        relations = set()
        for link in links:
            eid = link.get("evidence_id") if isinstance(link, dict) else None
            relation = link.get("relation") if isinstance(link, dict) else None
            if eid not in evidence_map or relation not in {"supports", "contradicts", "context"}:
                errors.append(f"E_CLAIM_LINK:{cid}: invalid evidence link {link!r}")
            relations.add(relation)
        if kind in {"material_fact", "inference"} and "supports" not in relations:
            errors.append(f"E_UNSUPPORTED:{cid}: {kind} needs direct supporting evidence")
            unsupported.append(cid)
        if kind == "material_fact" and not claim.get("scope"):
            errors.append(f"E_SCOPE:{cid}: material facts need an explicit scope")
        if kind == "inference" and not normalized(claim.get("reasoning") or ""):
            errors.append(f"E_REASONING:{cid}: inference needs visible reasoning")
        if kind == "uncertain" and not normalized(claim.get("uncertainty") or ""):
            errors.append(f"E_UNCERTAINTY:{cid}: state what cannot be determined")
        if "contradicts" in relations and not normalized(claim.get("qualification") or ""):
            errors.append(f"E_CONTRADICTION:{cid}: contradictory links need a qualification")
        group = claim.get("outcome_group")
        if group in conflict_groups and kind != "uncertain":
            if claim.get("conflict_acknowledged") is not True or not normalized(claim.get("qualification") or ""):
                errors.append(f"E_CONFLICT_GROUP:{cid}:{group}: acknowledge conflict and qualify the claim")
    linked = {link.get("evidence_id") for claim in claims for link in (claim.get("evidence") or []) if isinstance(link, dict)}
    for eid in sorted(set(evidence_map) - linked):
        warnings.append(f"W_ORPHAN_EVIDENCE:{eid}")
    audit = {
        "status": "pass" if not errors else "fail",
        "summary": {
            "sources": len(sources), "evidence_items": len(evidence), "claims": len(claims),
            "unsupported_claims": len(unsupported), "conflict_groups": len(conflict_groups),
        },
        "conflict_groups": conflict_groups,
        "errors": errors,
        "warnings": warnings,
    }
    save_json(args.out, audit)
    print(json.dumps(audit["summary"], ensure_ascii=False))
    for message in errors + warnings:
        print(message, file=sys.stderr)
    return 3 if errors else 0


def command_export(args):
    registry = {x["source_id"]: x for x in rows(load_json(args.registry), "sources")}
    evidence = rows(load_json(args.evidence), "evidence")
    claims = rows(load_json(args.claims), "claims")
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "evidence_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["evidence_id", "source_id", "title", "page", "section", "quote", "outcome_group", "direction", "effect_text"])
        writer.writeheader()
        for item in evidence:
            loc = item.get("locator") or {}
            writer.writerow({"evidence_id": item.get("evidence_id"), "source_id": item.get("source_id"), "title": registry.get(item.get("source_id"), {}).get("title"), "page": loc.get("page"), "section": loc.get("section"), "quote": item.get("quote"), "outcome_group": item.get("outcome_group", ""), "direction": item.get("direction", ""), "effect_text": item.get("effect_text", "")})
    with (out / "claim_evidence.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["claim_id", "claim_class", "claim", "evidence_id", "relation", "qualification"])
        for claim in claims:
            for link in claim.get("evidence") or []:
                writer.writerow([claim.get("claim_id"), claim.get("claim_class"), claim.get("text"), link.get("evidence_id"), link.get("relation"), claim.get("qualification", "")])
    print(f"export: {len(evidence)} evidence rows; {len(claims)} claims")


def command_check_result(args):
    case = load_json(args.case)
    result = load_json(args.result)
    errors = []
    if result.get("case_id") != case_identifier(case):
        errors.append("E_CASE_ID: result case_id differs from input")
    for field in contract_fields(case.get("output_contract")):
        if field not in result:
            errors.append(f"E_CONTRACT: missing field {field}")
    status = result.get("status")
    if status not in {"complete", "partial", "failed"}:
        errors.append("E_STATUS: use complete, partial, or failed")
    if status in {"partial", "failed"} and (not normalized(result.get("status_reason") or "") or not result.get("uncertainty")):
        errors.append("E_PARTIAL: partial/failed needs status_reason and uncertainty")
    if args.audit:
        audit = load_json(args.audit)
        if status == "complete" and audit.get("status") != "pass":
            errors.append("E_STALE_COMPLETE: complete result requires a passing source audit")
        if result.get("audit_summary") != audit.get("summary"):
            errors.append("E_AUDIT_SUMMARY: result audit_summary is stale")
    for message in errors:
        print(message, file=sys.stderr)
    if errors:
        return 3
    print(f"result: contract valid; case_id={result['case_id']}; status={status}")
    return 0


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scaffold")
    p.add_argument("--case", required=True); p.add_argument("--task", required=True); p.add_argument("--out", required=True)
    p.set_defaults(func=command_scaffold)
    p = sub.add_parser("freeze")
    p.add_argument("--registry", required=True); p.add_argument("--out", required=True); p.set_defaults(func=command_freeze)
    p = sub.add_parser("audit")
    p.add_argument("--registry", required=True); p.add_argument("--evidence", required=True); p.add_argument("--claims", required=True); p.add_argument("--out", required=True); p.set_defaults(func=command_audit)
    p = sub.add_parser("export")
    p.add_argument("--registry", required=True); p.add_argument("--evidence", required=True); p.add_argument("--claims", required=True); p.add_argument("--out-dir", required=True); p.set_defaults(func=command_export)
    p = sub.add_parser("check-result")
    p.add_argument("--case", required=True); p.add_argument("--result", required=True); p.add_argument("--audit"); p.set_defaults(func=command_check_result)
    return root


def main():
    args = parser().parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"E_INPUT: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
