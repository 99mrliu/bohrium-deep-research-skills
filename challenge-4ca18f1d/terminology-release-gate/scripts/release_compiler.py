#!/usr/bin/env python3
"""Offline, transactional terminology release compiler. Python 3 standard library only."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

SCHEMA_VERSION = "1.0"
ID_RE = re.compile(r"^[A-Z][A-Z0-9]{1,11}-[0-9]{4,8}$")
TERM_FIELDS = [
    "stable_id", "zh", "en", "subfield", "definition", "usage_boundary",
    "aliases", "evidence_ids", "status",
]
RELEASE_FILES = [
    "input.json", "release-plan.json", "terms.json", "pending.json",
    "sources.json", "evidence.json", "changes.json", "release_report.json",
    "run-log.json", "summary.md", "result.json", "manifest.json",
]
KNOWN_RESULT_KEYS = {
    "case_id", "status", "release_status", "release_id", "terminology", "terms",
    "pending", "sources", "evidence", "changes", "release_report", "run_log", "run-log",
    "summary", "manifest", "errors", "warnings",
}


def canonical_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def pretty_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def payload_bytes(value):
    return value.encode("utf-8") if isinstance(value, str) else pretty_bytes(value)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"top-level JSON must be an object: {path}")
    return value


def normalize_doi(value):
    if not value:
        return ""
    doi = value.strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi.rstrip(" .")


def normalize_term(value):
    return re.sub(r"[\s_\-]+", " ", value.strip().lower())


class Validator:
    def __init__(self, data, plan):
        self.data = data
        self.plan = plan
        self.errors = []
        self.warnings = []
        self.checks = []
        self.source_aliases = {}

    def _finish(self, name, start_e, start_w, details):
        status = "fail" if len(self.errors) > start_e else ("warning" if len(self.warnings) > start_w else "pass")
        self.checks.append({"name": name, "status": status, "details": details})

    def _require_fields(self, obj, fields, label):
        if not isinstance(obj, dict):
            self.errors.append(f"{label} must be an object")
            return False
        for field in fields:
            if field not in obj:
                self.errors.append(f"{label} missing required field: {field}")
        return True

    def run(self):
        for key in ("schema_version", "case_id", "operation", "output_contract"):
            if key not in self.data:
                self.errors.append(f"input missing required field: {key}")
        if self.data.get("schema_version") != SCHEMA_VERSION or self.plan.get("schema_version") != SCHEMA_VERSION:
            self.errors.append("unsupported schema_version")
        if self.data.get("operation") not in ("C01", "C02", "C03"):
            self.errors.append("operation must be C01, C02, or C03")
        if self.data.get("case_id") != self.plan.get("case_id"):
            self.errors.append("case_id mismatch between input and release plan")
        if not isinstance(self.data.get("output_contract"), dict) or not self.data["output_contract"]:
            self.errors.append("output_contract must be a non-empty object")
        for key in ("terms", "sources", "evidence", "pending", "changes", "merges"):
            if not isinstance(self.plan.get(key), list):
                self.errors.append(f"plan.{key} must be a list")
        if self.errors:
            self.checks.append({"name": "schema", "status": "fail", "details": "fatal top-level schema errors"})
            return self
        self.checks.append({"name": "schema", "status": "pass", "details": "top-level input and plan shapes valid"})
        self.validate_sources()
        self.validate_evidence()
        self.validate_terms()
        self.validate_changes()
        self.validate_pending()
        self.validate_operation()
        self.validate_output_contract()
        return self

    def validate_output_contract(self):
        e, w = len(self.errors), len(self.warnings)
        unknown = sorted(set(self.data["output_contract"]) - KNOWN_RESULT_KEYS)
        for key in unknown:
            self.warnings.append(f"output_contract field has no producer and is honestly set to null: {key}")
        self._finish("output_contract_projection", e, w, f"{len(self.data['output_contract'])} requested fields retained; {len(unknown)} unsupported fields set to null")

    def validate_sources(self):
        e, w = len(self.errors), len(self.warnings)
        required = ["source_id", "title", "authors", "year", "doi", "url", "publication", "accessed_on", "record_type", "synthetic"]
        ids = set()
        doi_map = {}
        for index, source in enumerate(self.plan["sources"]):
            label = f"sources[{index}]"
            if not self._require_fields(source, required, label):
                continue
            sid = source.get("source_id")
            if not isinstance(sid, str) or not sid:
                self.errors.append(f"{label}.source_id must be non-empty")
            elif sid in ids:
                self.errors.append(f"duplicate source_id: {sid}")
            ids.add(sid)
            if not isinstance(source.get("title"), str) or not source["title"].strip():
                self.errors.append(f"{label}.title must be non-empty")
            if not isinstance(source.get("authors"), list) or not all(isinstance(x, str) for x in source["authors"]):
                self.errors.append(f"{label}.authors must be a string list")
            if not isinstance(source.get("synthetic"), bool):
                self.errors.append(f"{label}.synthetic must be boolean")
            if not source.get("synthetic") and not (normalize_doi(source.get("doi")) or source.get("url")):
                self.errors.append(f"{label} needs a DOI or URL")
            doi = normalize_doi(source.get("doi"))
            if doi:
                if doi in doi_map:
                    self.errors.append(f"same DOI appears twice: {doi_map[doi]} and {sid}; retain one source and record a merge")
                doi_map[doi] = sid
        for index, merge in enumerate(self.plan["merges"]):
            label = f"merges[{index}]"
            if not self._require_fields(merge, ["kind", "from", "into", "reason"], label):
                continue
            if merge.get("kind") not in ("source", "term"):
                self.errors.append(f"{label}.kind must be source or term")
                continue
            targets = ids if merge["kind"] == "source" else {t.get("stable_id") for t in self.plan["terms"] if isinstance(t, dict)}
            if merge.get("into") not in targets:
                self.errors.append(f"{label} destination does not exist: {merge.get('into')}")
            if merge.get("from") == merge.get("into"):
                self.errors.append(f"{label} cannot merge an ID into itself")
            if not isinstance(merge.get("reason"), str) or not merge["reason"].strip():
                self.errors.append(f"{label}.reason must explain the destination")
            if merge["kind"] == "source" and isinstance(merge.get("from"), str):
                self.source_aliases[merge["from"]] = merge.get("into")
        self._finish("stable_source_identity_and_deduplication", e, w, f"{len(ids)} unique sources; DOI aliases normalized")

    def validate_evidence(self):
        e, w = len(self.errors), len(self.warnings)
        source_ids = {s.get("source_id") for s in self.plan["sources"]}
        evidence_ids = set()
        for index, evidence in enumerate(self.plan["evidence"]):
            label = f"evidence[{index}]"
            if not self._require_fields(evidence, ["evidence_id", "source_id", "quote", "locator", "read_scope"], label):
                continue
            eid = evidence.get("evidence_id")
            if not isinstance(eid, str) or not eid:
                self.errors.append(f"{label}.evidence_id must be non-empty")
            if eid in evidence_ids:
                self.errors.append(f"duplicate evidence_id: {eid}")
            evidence_ids.add(eid)
            resolved = self.source_aliases.get(evidence.get("source_id"), evidence.get("source_id"))
            if resolved not in source_ids:
                self.errors.append(f"{label} references unknown source: {evidence.get('source_id')}")
            else:
                evidence["source_id"] = resolved
            quote = evidence.get("quote")
            if not isinstance(quote, str) or not (10 <= len(quote.strip()) <= 400):
                self.errors.append(f"{label}.quote must be a real short quotation of 10-400 characters")
            for field in ("locator", "read_scope"):
                if not isinstance(evidence.get(field), str) or not evidence[field].strip():
                    self.errors.append(f"{label}.{field} must be non-empty")
        self._finish("evidence_reference_integrity", e, w, f"{len(evidence_ids)} evidence records checked")
        self.verify_quotes()

    def verify_quotes(self):
        e, w = len(self.errors), len(self.warnings)
        materials = self.data.get("raw_materials", [])
        if not isinstance(materials, list):
            self.errors.append("raw_materials must be a list")
            self._finish("verbatim_quote_verification", e, w, "invalid raw materials")
            return
        by_doi = {}
        for material in materials:
            if not isinstance(material, dict):
                self.errors.append("each raw material must be an object")
                continue
            hint = material.get("source_hint", {})
            doi = normalize_doi(hint.get("doi") if isinstance(hint, dict) else "")
            if doi and isinstance(material.get("text"), str):
                by_doi.setdefault(doi, []).append(material["text"])
        checked = 0
        for evidence in self.plan["evidence"]:
            source = next((s for s in self.plan["sources"] if s.get("source_id") == evidence.get("source_id")), None)
            if not source or source.get("synthetic"):
                continue
            doi = normalize_doi(source.get("doi"))
            if doi in by_doi:
                checked += 1
                if not any(evidence.get("quote", "") in text for text in by_doi[doi]):
                    self.errors.append(f"quotation not verbatim in supplied raw material: {evidence.get('evidence_id')}")
            else:
                self.warnings.append(f"no raw material available to recheck quotation: {evidence.get('evidence_id')}")
        self._finish("verbatim_quote_verification", e, w, f"{checked} real-source quotations matched against supplied reading text")

    def validate_terms(self):
        e, w = len(self.errors), len(self.warnings)
        ids = set()
        evidence_ids = {x.get("evidence_id") for x in self.plan["evidence"]}
        normalized_names = {}
        for index, term in enumerate(self.plan["terms"]):
            label = f"terms[{index}]"
            if not self._require_fields(term, TERM_FIELDS, label):
                continue
            tid = term.get("stable_id")
            if not isinstance(tid, str) or not ID_RE.fullmatch(tid):
                self.errors.append(f"{label}.stable_id is not stable release format (for example STAT-0001): {tid}")
            if tid in ids:
                self.errors.append(f"duplicate stable_id: {tid}")
            ids.add(tid)
            for field in ("zh", "en", "subfield", "definition", "usage_boundary"):
                if not isinstance(term.get(field), str) or not term[field].strip():
                    self.errors.append(f"{label}.{field} must be non-empty")
            if not isinstance(term.get("aliases"), list) or not all(isinstance(x, str) and x.strip() for x in term["aliases"]):
                self.errors.append(f"{label}.aliases must be a non-empty-string list")
            if not isinstance(term.get("evidence_ids"), list) or not term["evidence_ids"]:
                self.errors.append(f"{label}.evidence_ids must be non-empty")
            else:
                for evidence_id in term["evidence_ids"]:
                    if evidence_id not in evidence_ids:
                        self.errors.append(f"{label} references unknown evidence: {evidence_id}")
            if term.get("status") not in ("active", "deprecated"):
                self.errors.append(f"{label}.status must be active or deprecated")
            key = normalize_term(term.get("en", ""))
            if key and key in normalized_names and term.get("status") == "active":
                self.errors.append(f"duplicate active English term: {normalized_names[key]} and {tid}; record a merge instead")
            normalized_names[key] = tid
        self._finish("stable_ids_and_term_schema", e, w, f"{len(ids)} terms; IDs independent of names")

    def validate_changes(self):
        e, w = len(self.errors), len(self.warnings)
        requests = self.data.get("change_requests", [])
        if not isinstance(requests, list):
            self.errors.append("change_requests must be a list")
            requests = []
        expected = [r.get("request_id") for r in requests if isinstance(r, dict)]
        seen = []
        term_ids = {t.get("stable_id") for t in self.plan["terms"]}
        pending_links = {p.get("related_request_id") for p in self.plan["pending"] if isinstance(p, dict)}
        for index, change in enumerate(self.plan["changes"]):
            label = f"changes[{index}]"
            if not self._require_fields(change, ["request_id", "action", "target_id", "status", "destination_id", "rationale"], label):
                continue
            rid = change.get("request_id")
            seen.append(rid)
            if change.get("action") not in ("add", "update", "merge", "deprecate", "pending"):
                self.errors.append(f"{label}.action is invalid")
            if change.get("status") not in ("applied", "pending", "rejected"):
                self.errors.append(f"{label}.status is invalid")
            if not isinstance(change.get("rationale"), str) or not change["rationale"].strip():
                self.errors.append(f"{label}.rationale must be non-empty")
            if change.get("action") == "merge" and change.get("status") == "applied":
                destination = change.get("destination_id")
                if destination not in term_ids:
                    self.errors.append(f"{label} merge destination is absent: {destination}")
                if not any(m.get("kind") == "term" and m.get("from") == change.get("target_id") and m.get("into") == destination for m in self.plan["merges"]):
                    self.errors.append(f"{label} lacks a matching term merge destination record")
            elif change.get("status") == "applied" and change.get("target_id") not in term_ids:
                self.errors.append(f"{label} applied target does not exist: {change.get('target_id')}")
            if change.get("status") == "pending" and rid not in pending_links:
                self.errors.append(f"{label} pending status lacks a linked pending record")
            if change.get("status") == "rejected":
                self.warnings.append(f"change request rejected with rationale: {rid}")
        missing = sorted(set(expected) - set(seen))
        extra = sorted(set(seen) - set(expected))
        duplicated = sorted({rid for rid in seen if seen.count(rid) > 1})
        if missing:
            self.errors.append(f"uncovered change requests: {', '.join(map(str, missing))}")
        if extra:
            self.errors.append(f"changes not requested by input: {', '.join(map(str, extra))}")
        if duplicated:
            self.errors.append(f"duplicate change coverage: {', '.join(map(str, duplicated))}")
        self._finish("change_request_coverage_matrix", e, w, f"{len(seen)}/{len(expected)} request coverage entries")

    def validate_pending(self):
        e, w = len(self.errors), len(self.warnings)
        ids = set()
        for index, pending in enumerate(self.plan["pending"]):
            label = f"pending[{index}]"
            if not self._require_fields(pending, ["pending_id", "zh", "en", "reason", "needed_evidence", "related_request_id"], label):
                continue
            pid = pending.get("pending_id")
            if pid in ids:
                self.errors.append(f"duplicate pending_id: {pid}")
            ids.add(pid)
            for field in ("zh", "en", "reason", "needed_evidence"):
                if not isinstance(pending.get(field), str) or not pending[field].strip():
                    self.errors.append(f"{label}.{field} must explain the unresolved candidate")
            self.warnings.append(f"unresolved candidate retained in pending: {pid}")
        self._finish("pending_rationalization", e, w, f"{len(ids)} pending candidates; none promoted without evidence")

    def validate_operation(self):
        e, w = len(self.errors), len(self.warnings)
        operation = self.data["operation"]
        if operation == "C01" and not self.data.get("old_table"):
            self.errors.append("C01 requires a non-empty old_table")
        if operation == "C02" and not self.data.get("raw_materials"):
            self.errors.append("C02 requires raw_materials")
        if operation == "C03" and not self.data.get("change_requests"):
            self.errors.append("C03 requires change_requests")
        self._finish("business_case_preconditions", e, w, f"{operation} preconditions checked")


def field_diff(old_table, new_terms):
    old = {x.get("stable_id"): x for x in old_table if isinstance(x, dict)}
    new = {x.get("stable_id"): x for x in new_terms}
    rows = []
    for tid in sorted(set(old) | set(new)):
        if tid not in old:
            kind = "added"
            fields = [{"field": f, "before": None, "after": new[tid].get(f)} for f in TERM_FIELDS]
        elif tid not in new:
            kind = "removed"
            fields = [{"field": f, "before": old[tid].get(f), "after": None} for f in TERM_FIELDS]
        else:
            fields = [{"field": f, "before": old[tid].get(f), "after": new[tid].get(f)} for f in TERM_FIELDS if old[tid].get(f) != new[tid].get(f)]
            kind = "changed" if fields else "unchanged"
        rows.append({"stable_id": tid, "change_type": kind, "fields": fields})
    return rows


def result_for(data, logical_output, status, release_status, release_id, errors, warnings, failed=False):
    values = {
        "case_id": data.get("case_id"),
        "status": status,
        "release_status": release_status,
        "release_id": release_id,
        "errors": errors,
        "warnings": warnings,
    }
    for key, filename in (("terminology", "terms.json"), ("terms", "terms.json"), ("pending", "pending.json"), ("sources", "sources.json"), ("evidence", "evidence.json"), ("changes", "changes.json"), ("release_report", "release_report.json"), ("run_log", "run-log.json"), ("run-log", "run-log.json"), ("summary", "summary.md"), ("manifest", "manifest.json")):
        values[key] = None if failed and filename not in ("release_report.json",) else f"{logical_output}/{filename}"
    result = {}
    for key in data.get("output_contract", {}):
        result[key] = copy.deepcopy(values.get(key))
    result["case_id"] = data.get("case_id")
    return result


def atomic_publish(staging, output):
    """Swap a complete staging directory; restore the prior release on failure."""
    backup = None
    try:
        if output.exists():
            backup = Path(tempfile.mkdtemp(prefix=".release-backup-", dir=str(output.parent)))
            backup.rmdir()
            os.replace(str(output), str(backup))
        os.replace(str(staging), str(output))
    except Exception:
        if backup is not None and backup.exists() and not output.exists():
            os.replace(str(backup), str(output))
        raise
    else:
        if backup is not None and backup.exists():
            shutil.rmtree(str(backup))


def compile_release(input_path, plan_path, output_dir, logical_output):
    data = load_json(input_path)
    plan = load_json(plan_path)
    plan = copy.deepcopy(plan)
    validator = Validator(data, plan).run()
    failed = bool(validator.errors)
    if failed and (output_dir / "manifest.json").exists():
        print("release gate failed; existing published release left untouched", file=sys.stderr)
        for message in validator.errors:
            print(f"ERROR: {message}", file=sys.stderr)
        return 2
    digest = sha256_bytes(canonical_bytes({"input": data, "plan": plan}))
    release_id = None if failed else "REL-" + digest[:20]
    release_status = "fail" if failed else ("warning" if validator.warnings else "pass")
    status = "blocked" if failed else ("partial" if validator.warnings else "complete")
    diffs = field_diff(data.get("old_table", []), plan["terms"])
    coverage = []
    changes_by_request = {c.get("request_id"): c for c in plan["changes"]}
    for request in data.get("change_requests", []):
        rid = request.get("request_id")
        change = changes_by_request.get(rid)
        coverage.append({"request_id": rid, "covered": change is not None, "status": change.get("status") if change else "missing", "target_id": change.get("target_id") if change else request.get("target_id")})
    report = {
        "schema_version": SCHEMA_VERSION,
        "case_id": data.get("case_id"),
        "operation": data.get("operation"),
        "release_id": release_id,
        "status": release_status,
        "gate_checks": validator.checks,
        "errors": validator.errors,
        "warnings": validator.warnings,
        "change_coverage": coverage,
        "field_diff_summary": {kind: sum(1 for row in diffs if row["change_type"] == kind) for kind in ("added", "changed", "removed", "unchanged")},
        "counts": {"terms": len(plan["terms"]), "sources": len(plan["sources"]), "evidence": len(plan["evidence"]), "pending": len(plan["pending"]), "merges": len(plan["merges"])},
        "transaction": {"staging": "same-filesystem temporary directory", "publish": "atomic directory rename", "rollback": "previous directory restored if swap fails", "failed_gate_policy": "no terminology manifest is published"},
    }
    result = result_for(data, logical_output, status, release_status, release_id, validator.errors, validator.warnings, failed)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".release-staging-", dir=str(output_dir.parent)))
    try:
        payloads = {"release_report.json": report, "result.json": result}
        if not failed:
            changes_payload = {"case_id": data["case_id"], "request_changes": plan["changes"], "field_diff": diffs, "merges": plan["merges"]}
            run_log = {
                "case_id": data["case_id"], "operation": data["operation"],
                "release_id": release_id, "status": status,
                "network": "offline", "tool": "Python 3 standard library release_compiler.py",
                "events": ["input and output_contract read", "agent plan preserved", "schema, evidence, coverage and diff gates executed", "atomic publish completed"],
                "unfinished": [] if status == "complete" else validator.warnings,
            }
            release_summary = (
                "# 术语库发布摘要\n\n"
                f"- 案例：`{data['case_id']}`；业务：{data['operation']}；状态：{status} / {release_status}。\n"
                f"- 正式术语 {len(plan['terms'])} 条；pending {len(plan['pending'])} 条；来源 {len(plan['sources'])} 条；证据 {len(plan['evidence'])} 条。\n"
                "- 仅使用声明的离线材料；发布门禁不替代专业语义复核。\n"
            )
            payloads.update({
                "input.json": data, "release-plan.json": plan,
                "terms.json": plan["terms"], "pending.json": plan["pending"],
                "sources.json": plan["sources"], "evidence.json": plan["evidence"],
                "changes.json": changes_payload, "run-log.json": run_log,
                "summary.md": release_summary,
            })
            manifest = {
                "schema_version": SCHEMA_VERSION, "release_id": release_id,
                "case_id": data["case_id"], "operation": data["operation"],
                "provenance": data.get("provenance"),
                "input_sha256": sha256_bytes(canonical_bytes(data)),
                "plan_sha256": sha256_bytes(canonical_bytes(plan)),
                "files": {},
                "rollback_behavior": "candidate swap failure restores the pre-publish backup; successful publish discards the backup",
            }
            for filename, payload in payloads.items():
                manifest["files"][filename] = {"sha256": sha256_bytes(payload_bytes(payload)), "bytes": len(payload_bytes(payload))}
            payloads["manifest.json"] = manifest
        for filename, payload in payloads.items():
            (staging / filename).write_bytes(payload_bytes(payload))
        written = sorted(p.name for p in staging.iterdir())
        if failed:
            if set(written) != {"release_report.json", "result.json"}:
                raise RuntimeError("failed gate attempted to publish terminology artifacts")
        elif set(written) != set(RELEASE_FILES):
            raise RuntimeError("release manifest is incomplete")
        atomic_publish(staging, output_dir)
    except Exception:
        if staging.exists():
            shutil.rmtree(str(staging))
        raise
    print(json.dumps({"case_id": data.get("case_id"), "status": status, "release_status": release_status, "release_id": release_id, "output_dir": str(output_dir)}, ensure_ascii=False))
    return 2 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--logical-output", default="/app/output")
    args = parser.parse_args(argv)
    try:
        return compile_release(args.input, args.plan, args.output_dir, args.logical_output.rstrip("/"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"compiler I/O or JSON error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
