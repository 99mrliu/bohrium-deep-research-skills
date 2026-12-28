#!/usr/bin/env python3
"""Downstream coverage/report engine for supplied multi-database evidence.

It never deduplicates or searches remotely. It verifies provenance, renders an
auditable report, and resolves the original output contract honestly.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import tempfile

SCHEMA = "coverage-report-v2"
DECISIONS = {"include", "exclude", "pending"}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def s(value):
    return value.strip() if isinstance(value, str) else ""


def value(record, *names):
    for name in names:
        item = record.get(name)
        if isinstance(item, (str, int, float)) and not isinstance(item, bool) and s(str(item)):
            return str(item).strip()
    return ""


def json_kind(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def pointer(document, path):
    if path in ("", "/"):
        return document
    if not path.startswith("/"):
        raise KeyError("pointer must begin with /")
    node = document
    for raw in path[1:].split("/"):
        if re.search(r"~(?![01])", raw):
            raise KeyError("invalid JSON Pointer escape")
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", key):
                raise KeyError("invalid JSON Pointer array index")
            node = node[int(key)]
        else:
            node = node[key]
    return node


def safe_relative(root, name):
    if not s(name):
        raise KeyError("empty source path")
    path = (root / name).resolve()
    if root.resolve() not in path.parents and path != root.resolve():
        raise KeyError("source path escapes input root")
    return path


def contract(case):
    raw = case.get("output_contract", case.get("outputContract", {}))
    mapping = case.get("contract_map", {})
    if isinstance(raw, dict):
        raw = raw.get("fields", raw.get("properties", raw))
    if isinstance(raw, dict):
        names = [(k, v) for k, v in raw.items()]
    elif isinstance(raw, list):
        names = []
        for item in raw:
            if isinstance(item, str):
                names.append((item, {}))
            elif isinstance(item, dict):
                name = value(item, "name", "field", "key")
                if not name:
                    raise ValueError("contract item lacks a name")
                names.append((name, item))
            else:
                raise ValueError("invalid contract item")
    else:
        names = []
    if not names or len({n for n, _ in names}) != len(names):
        raise ValueError("contract must contain unique named fields")
    return names, mapping


ALIASES = {
    "records": "records.json", "evidence_cards": "records.json", "candidates": "records.json",
    "results": "records.json", "merged_records": "records.json", "publications": "records.json",
    "coverage": "coverage.json", "coverage_report": "coverage.json", "missing_databases": "coverage.json",
    "review_queue": "review_queue.json", "screening": "records.json", "provenance": "provenance_audit.json",
    "qc": "qc.json", "quality_control": "qc.json", "report": "report.md", "report_markdown": "report.md",
    "report_html": "report.html", "status": "status", "sources": "source_audit.json",
    "limitations": "uncertainty", "omissions": "uncertainty", "query_ledger": "query_audit.json",
}


def resolve(names, mapping, artifacts, status, uncertainty):
    resolutions, top = {}, {}
    for name, spec in names:
        target = mapping.get(name, ALIASES.get(name))
        if isinstance(spec, dict):
            target = spec.get("artifact") or spec.get("file") or target
        if isinstance(target, dict):
            target = target.get("artifact") or target.get("file")
        if target in artifacts:
            state, val, reason = "resolved", artifacts[target], "Explicit alias/map to generated artifact."
        elif target == "status":
            state, val, reason = "resolved", status, "Actual execution status."
        elif target == "uncertainty":
            state, val, reason = "resolved", uncertainty, "Explicit limitations."
        else:
            state, val, reason = "unknown", None, "No explicit mapping; field semantics were not guessed."
        resolutions[name] = {"status": state, "value": val, "reason": reason, "artifact": target}
        top[name] = val
    return resolutions, top


def record_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("records", "candidates", "results", "merged_records", "evidence_cards"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def normalize_decision(raw):
    text = s(raw).lower().replace("_", "-")
    return {"included": "include", "accepted": "include", "excluded": "exclude", "rejected": "exclude", "undecided": "pending", "": "pending"}.get(text, text)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="case.json or input root")
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--annotations")
    args = ap.parse_args(argv)
    input_arg = Path(args.input)
    root = input_arg.parent if input_arg.name == "case.json" else input_arg
    case = load(input_arg if input_arg.name == "case.json" else root / "case.json")
    work, out = Path(args.work), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    case_id = s(case.get("case_id") or case.get("id")) or "unknown"
    names, mapping = contract(case)
    initial = {"case_id": case_id, "status": "partial", "contract_status": "initialized", "sources": [], "uncertainty": ["Report engine initialized."], "change_log": [{"event": "initialized"}], "output_contract": {n: {"status": "unknown", "value": None, "reason": "Not processed."} for n, _ in names}}
    save(out / "result.json", initial)
    errors, warnings, audit = [], [], []
    json_files = sorted(p for p in root.rglob("*.json") if p.name not in ("case.json", "annotations.json", "contract-map.json", "output_contract.json"))
    records, selected_file = [], ""
    # Prefer declared active material, then merged schemas, then candidates.
    active = case.get("active_materials", [])
    preferred = []
    for name in active if isinstance(active, list) else []:
        preferred.extend(p for p in json_files if p.relative_to(root).as_posix() == name)
    preferred.extend(json_files)
    seen = set()
    for path in preferred:
        if path in seen:
            continue
        seen.add(path)
        try:
            data = load(path)
        except (OSError, ValueError) as exc:
            errors.append({"type": "unreadable_material", "path": path.relative_to(root).as_posix(), "detail": str(exc)})
            continue
        rows = record_list(data)
        if rows:
            records, selected_file = rows, path.relative_to(root).as_posix()
            break
    if not selected_file:
        errors.append({"type": "no_evidence_records", "detail": "No non-empty recognizable records/candidates array found."})
    raw_cache = {}
    cards = []
    idmap_path = work / "evidence_ids.json"
    idmap = load(idmap_path) if idmap_path.exists() else {}
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append({"type": "invalid_record", "index": i})
            continue
        rk = value(record, "record_id", "identity_id", "record_key", "id") or digest(record)[:20]
        fingerprint = digest({"record": rk, "title": value(record, "title"), "doi": value(record, "doi", "DOI"), "sources": record.get("sources", [])})
        eid = idmap.get(rk)
        if isinstance(eid, dict) and eid.get("fingerprint") == fingerprint:
            evidence_id = eid["evidence_id"]
        else:
            evidence_id = "E" + fingerprint[:12].upper()
            idmap[rk] = {"fingerprint": fingerprint, "evidence_id": evidence_id}
        card = {"evidence_id": evidence_id, "record_key": rk, "fingerprint": fingerprint, "title": value(record, "title") or "Untitled record", "doi": value(record, "doi", "DOI"), "year": value(record, "year", "pubYear"), "decision": "pending", "screening_reason": "Not screened in supplied evidence.", "relevance_reason": "No independent relevance assertion supplied.", "record": record}
        for prov in record.get("provenance", []) if isinstance(record.get("provenance", []), list) else []:
            if not isinstance(prov, dict):
                errors.append({"type": "invalid_provenance", "evidence_id": evidence_id})
                continue
            name = value(prov, "path", "file", "snapshot")
            ptr = value(prov, "pointer", "json_pointer", "locator")
            check = {"evidence_id": evidence_id, "source": value(prov, "source", "database"), "path": name, "pointer": ptr, "status": "unverified"}
            try:
                path = safe_relative(root, name)
                raw = raw_cache.setdefault(name, (load(path), file_hash(path)))
                document, actual_hash = raw
                expected_hash = value(prov, "file_sha256", "sha256")
                if expected_hash and expected_hash != actual_hash:
                    raise KeyError("SHA-256 mismatch")
                target = pointer(document, ptr)
                if not isinstance(target, (dict, list, str, int, float)) or target is None:
                    raise KeyError("pointer target is null or unsupported")
                check["status"] = "verified"
                check["target_type"] = type(target).__name__
                if isinstance(target, dict):
                    check["target_doi"] = value(target, "doi", "DOI")
                    check["target_title"] = value(target, "title")
                    if card["doi"] and check["target_doi"] and card["doi"].casefold() != check["target_doi"].casefold():
                        raise KeyError("record DOI disagrees with pointer target")
                    if card["title"] and check["target_title"] and card["title"].casefold() != check["target_title"].casefold():
                        raise KeyError("record title disagrees with pointer target")
                if "expected_value" in prov and (json_kind(target) != json_kind(prov["expected_value"]) or target != prov["expected_value"]):
                    raise KeyError("pointer target disagrees with expected_value")
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                check["status"] = "failed"
                check["detail"] = str(exc)
                errors.append({"type": "provenance_failure", **check})
            audit.append(check)
        if not record.get("provenance"):
            warnings.append({"type": "no_field_provenance", "evidence_id": evidence_id})
        cards.append(card)
    for field, error_type in (("record_key", "duplicate_record_key"), ("evidence_id", "duplicate_evidence_id")):
        counts = {}
        for card in cards:
            counts[card[field]] = counts.get(card[field], 0) + 1
        for key, count in sorted(counts.items()):
            if count > 1:
                errors.append({"type": error_type, "value": key, "count": count})
    annotations_path = Path(args.annotations) if args.annotations else work / "annotations.json"
    if annotations_path.exists():
        try:
            annotations = load(annotations_path)
            rows = annotations.get("annotations", []) if isinstance(annotations, dict) else annotations
            for row in rows:
                target_id = value(row, "evidence_id", "record_key", "identity_id")
                matches = [c for c in cards if target_id in (c["evidence_id"], c["record_key"])]
                if len(matches) != 1:
                    errors.append({"type": "annotation_target", "target": target_id, "matches": len(matches)})
                    continue
                decision = normalize_decision(value(row, "decision"))
                if decision not in DECISIONS:
                    errors.append({"type": "annotation_decision", "target": target_id, "decision": decision})
                    continue
                if decision in ("include", "exclude") and not value(row, "screening_reason"):
                    errors.append({"type": "missing_screening_reason", "target": target_id})
                matches[0].update({"decision": decision, "screening_reason": value(row, "screening_reason") or "No reason supplied.", "relevance_reason": value(row, "relevance_reason") or "No relevance reason supplied.", "annotation_index": len(audit)})
        except (OSError, ValueError, TypeError) as exc:
            errors.append({"type": "invalid_annotations", "detail": str(exc)})
    save(work / "evidence_ids.json", idmap)
    source_audit = []
    for path in json_files:
        source_audit.append({"path": path.relative_to(root).as_posix(), "sha256": file_hash(path)})
    query_files = [p for p in json_files if "query" in p.name.casefold() or "ledger" in p.name.casefold()]
    query_audit = []
    query_sources = set()
    def collect_query_sources(node):
        if isinstance(node, dict):
            status = s(node.get("status")).casefold()
            if status and status not in ("ok", "success", "succeeded", "complete", "completed"):
                errors.append({"type": "query_failure", "database": value(node, "database", "source", "source_id"), "status": status})
                return
            for key, item in node.items():
                if key in ("database", "source", "source_id") and s(item):
                    query_sources.add(s(item))
                else:
                    collect_query_sources(item)
        elif isinstance(node, list):
            for item in node:
                collect_query_sources(item)
    for path in query_files:
        try:
            data = load(path)
            query_audit.append({"path": path.relative_to(root).as_posix(), "data": data})
            collect_query_sources(data)
        except ValueError as exc:
            errors.append({"type": "invalid_query_ledger", "path": path.relative_to(root).as_posix(), "detail": str(exc)})
    required = case.get("required_sources", [])
    if not isinstance(required, list):
        required = []
    observed = set()
    for card in cards:
        for source in card["record"].get("sources", []) if isinstance(card["record"].get("sources", []), list) else []:
            observed.add(value(source, "source", "source_id", "database", "name") if isinstance(source, dict) else s(source))
    observed.discard("")
    missing = sorted(set(str(x) for x in required) - observed)
    missing_query_sources = sorted(set(str(x) for x in required) - query_sources)
    coverage = {"scope": "supplied_evidence_only", "required_sources": required, "observed_sources": sorted(observed), "missing_sources": missing, "query_sources": sorted(query_sources), "missing_query_sources": missing_query_sources, "record_count": len(cards), "decisions": {d: sum(c["decision"] == d for c in cards) for d in sorted(DECISIONS)}, "active_material": selected_file, "not_a_global_recall_estimate": True}
    uncertainty = ["Coverage describes supplied evidence only, not live or global database recall.", "This engine displays upstream identity decisions; it does not establish paper identity or deduplicate."]
    if missing:
        uncertainty.append("Required sources absent from supplied evidence: " + ", ".join(missing))
    if missing_query_sources:
        uncertainty.append("Required sources absent from supplied query ledger: " + ", ".join(missing_query_sources))
    if not query_audit:
        uncertainty.append("No query ledger found; query execution cannot be independently audited.")
    if errors:
        uncertainty.append(f"{len(errors)} QC error(s); report remains usable but is partial.")
    if warnings:
        uncertainty.append(f"{len(warnings)} provenance warning(s); inspect qc.json.")
    unknown = [n for n, _ in names if n not in ALIASES and n not in mapping]
    if unknown:
        uncertainty.append("Unmapped contract fields: " + ", ".join(unknown))
    status = "partial" if errors or missing or missing_query_sources or not query_audit or unknown else "complete"
    cards.sort(key=lambda c: c["evidence_id"])
    review = [{"evidence_id": c["evidence_id"], "record_key": c["record_key"], "title": c["title"], "decision": c["decision"], "reason": c["screening_reason"], "anchor": "#" + c["evidence_id"]} for c in cards if c["decision"] == "pending"]
    qc = {"schema": SCHEMA, "status": status, "errors": errors, "warnings": warnings, "provenance_audit": audit, "query_audit_count": len(query_audit), "contract_unknown_fields": unknown}
    artifacts = {"records.json": cards, "coverage.json": coverage, "review_queue.json": review, "provenance_audit.json": audit, "source_audit.json": source_audit, "query_audit.json": query_audit, "qc.json": qc, "report.md": "# Coverage report\n\nGenerated from supplied evidence; see coverage.json and qc.json.\n", "report.html": "<!doctype html><meta charset=utf-8><title>Evidence report</title><h1>Evidence report</h1><p>Generated from supplied evidence.</p>\n"}
    for name, data in artifacts.items():
        if name.endswith(".json"):
            save(out / name, data)
    # Human-readable report is rendered only from final card data.
    md = ["# Multi-database coverage report", "", f"Case: `{case_id}` · Status: **{status}**", "", "## Scope", "", coverage["scope"], "", "## Decisions", "", "| Evidence | Decision | Title | Screening reason |", "|---|---|---|---|"]
    for c in cards:
        md.append(f"| [{c['evidence_id']}](#{c['evidence_id'].lower()}) | {c['decision']} | {c['title'].replace('|', '/')} | {c['screening_reason'].replace('|', '/')} |")
    md += ["", "## Provenance audit", "", f"{sum(a['status'] == 'verified' for a in audit)}/{len(audit)} pointers verified.", "", "## Limitations", ""] + ["- " + x for x in uncertainty]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    body = ["<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>Evidence report</title><style>body{font:16px system-ui;max-width:1000px;margin:2rem auto}table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:.5rem}pre{white-space:pre-wrap}</style><h1>Multi-database coverage report</h1>", f"<p>Case <code>{html.escape(case_id)}</code> · <strong>{html.escape(status)}</strong></p><p>{html.escape(coverage['scope'])}</p>", "<table><thead><tr><th>Evidence</th><th>Decision</th><th>Title</th><th>Screening reason</th></tr></thead><tbody>"]
    for c in cards:
        body.append(f"<tr id=\"{c['evidence_id']}\"><td><a href=\"#{c['evidence_id']}\">{c['evidence_id']}</a></td><td>{html.escape(c['decision'])}</td><td>{html.escape(c['title'])}</td><td>{html.escape(c['screening_reason'])}</td></tr>")
    body.append("</tbody></table><h2>Limitations</h2><ul>" + "".join("<li>" + html.escape(x) + "</li>" for x in uncertainty) + "</ul>")
    (out / "report.html").write_text("\n".join(body) + "\n", encoding="utf-8")
    artifacts["report.md"] = (out / "report.md").read_text(encoding="utf-8")
    artifacts["report.html"] = (out / "report.html").read_text(encoding="utf-8")
    resolutions, top = resolve(names, mapping, artifacts, status, uncertainty)
    result = {"case_id": case_id, "status": status, "contract_status": "complete" if not unknown else "partial", "sources": source_audit, "uncertainty": uncertainty, "change_log": [{"event": "report_completed", "cards": len(cards), "qc_errors": len(errors)}], "output_contract": resolutions, **top}
    save(out / "result.json", result)
    save(work / "run_state.json", {"status": status, "records": len(cards), "errors": len(errors), "warnings": len(warnings), "result_sha256": file_hash(out / "result.json")})
    print(json.dumps({"status": status, "cards": len(cards), "errors": len(errors), "warnings": len(warnings)}))
    return 0 if status == "complete" else 2


if __name__ == "__main__":
    sys.exit(main())
