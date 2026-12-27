#!/usr/bin/env python3
"""Validate the agent's graph, build promise delivery matrix, and render outputs."""

import argparse
import json
import sys
from pathlib import Path

from cec_common import (
    CROSS_CHECKS, DEFAULT_FIELDS, FACETS, FACET_LABELS, empty_value,
    location_label, norm_text, quote_in_block, read_json, utc_now, write_json,
    write_text,
)

CLAIM_TYPES = {"author_assertion", "cited_view", "hypothesis", "limitation", "control_expectation"}
EVIDENCE_TYPES = {"own_result", "own_method", "cited_source", "figure_table", "assumption"}
RELATIONS = {"supports", "qualifies", "contradicts", "pending_review"}
FINDING_TYPES = {
    "fact_error", "evidence_gap", "method_design", "statistical_report",
    "citation_support", "normative_issue", "reasoning_gap",
    "cross_section_inconsistency", "suggestion",
}
SEVERITIES = {"critical", "major", "minor", "suggestion"}
DONE_FACETS = {"checked_clean", "issues_found"}
DONE_CROSS = {"checked_clean", "issues_found", "not_applicable"}
STRONG_STRENGTHS = {"causal", "universal", "preventive", "predictive"}
REASONING_FINDING_TYPES = {"reasoning_gap", "evidence_gap", "method_design", "cross_section_inconsistency"}
GENERIC_REVISION_TEXTS = {
    "加强论证", "补充论证", "完善论证", "改进论证", "充分证明", "提高逻辑性",
    "保持一致", "加强逻辑", "补充证据", "strengthen argument", "strengthen the argument",
    "provide more evidence", "prove sufficiently", "ensure consistency",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--strict", action="store_true", help="exit 2 after writing outputs if validation errors remain")
    parser.add_argument("--generated-at", help="optional ISO-8601 timestamp with timezone for deterministic reruns")
    return parser.parse_args()


def load_agent_file(work_dir, name, expected_root, issues):
    path = work_dir / name
    if not path.is_file():
        issues.append({"code": "missing_workfile", "entity_id": name, "message": "%s is missing; no content inferred" % name})
        return expected_root
    try:
        value = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        issues.append({"code": "invalid_workfile", "entity_id": name, "message": "%s: %s" % (name, exc)})
        return expected_root
    if name == "review_meta.json":
        if not isinstance(value, dict):
            issues.append({"code": "invalid_root", "entity_id": name, "message": "review_meta.json root must be an object"})
            return {}
        return value
    key = name[:-5]
    if not isinstance(value, dict) or not isinstance(value.get(key), list):
        issues.append({"code": "invalid_root", "entity_id": name, "message": "%s must contain a %s list" % (name, key)})
        return {key: []}
    invalid = [index for index, item in enumerate(value[key]) if not isinstance(item, dict)]
    if invalid:
        issues.append({"code": "invalid_item", "entity_id": name, "message": "non-object items removed at indices %s" % invalid})
        value[key] = [item for item in value[key] if isinstance(item, dict)]
    return value


def validate_location(location, blocks, entity_id, issues, required=True):
    if not isinstance(location, dict):
        if required:
            issues.append({"code": "invalid_location", "entity_id": entity_id, "message": "location object is required"})
        return False
    block_id = location.get("block_id")
    quote = location.get("quote")
    if not isinstance(block_id, str) or block_id not in blocks:
        issues.append({"code": "unknown_block", "entity_id": entity_id, "message": "unknown block_id: %s" % block_id})
        return False
    if not isinstance(quote, str) or not norm_text(quote):
        issues.append({"code": "missing_quote", "entity_id": entity_id, "message": "a non-empty verbatim quote is required"})
        return False
    if not quote_in_block(quote, blocks[block_id]["text"]):
        issues.append({"code": "quote_mismatch", "entity_id": entity_id, "message": "quote is not a substring of %s after whitespace normalization" % block_id})
        return False
    return True


def unique_ids(items, key, label, issues):
    seen = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            issues.append({"code": "invalid_item", "entity_id": "%s[%d]" % (label, index), "message": "item must be an object"})
            continue
        value = item.get(key)
        if not isinstance(value, str) or not value.strip():
            issues.append({"code": "missing_id", "entity_id": "%s[%d]" % (label, index), "message": "%s is required" % key})
        elif value in seen:
            issues.append({"code": "duplicate_id", "entity_id": value, "message": "duplicate %s" % key})
        else:
            seen.add(value)
    return seen


def is_strong(claim):
    return claim.get("type") == "author_assertion" and (
        claim.get("strong") is True or claim.get("strength") in STRONG_STRENGTHS
    )


def validate_claims(claims, blocks, issues):
    unique_ids(claims, "claim_id", "claims", issues)
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        cid = claim.get("claim_id", "unknown_claim")
        if claim.get("type") not in CLAIM_TYPES:
            issues.append({"code": "invalid_claim_type", "entity_id": cid, "message": "type must be one of %s" % sorted(CLAIM_TYPES)})
        if not norm_text(claim.get("text")):
            issues.append({"code": "missing_claim_text", "entity_id": cid, "message": "text is required"})
        validate_location(claim.get("location"), blocks, cid, issues)
        if claim.get("type") == "author_assertion":
            if not norm_text(claim.get("scope")):
                issues.append({"code": "missing_scope", "entity_id": cid, "message": "scope is required; use scope='none stated' when the claim has no explicit scope"})
            if not isinstance(claim.get("qualifiers"), list):
                issues.append({"code": "missing_qualifiers", "entity_id": cid, "message": "qualifiers must be a list; use [] when no qualifier is stated"})
        if is_strong(claim):
            grill = claim.get("grill")
            if not isinstance(grill, list) or not 3 <= len(grill) <= 5:
                issues.append({"code": "grill_size", "entity_id": cid, "message": "strong claim needs 3–5 adversarial grill entries"})
                continue
            for index, entry in enumerate(grill):
                if not isinstance(entry, dict) or not norm_text(entry.get("challenge")) or not norm_text(entry.get("response")):
                    issues.append({"code": "invalid_grill", "entity_id": cid, "message": "grill[%d] needs challenge and response" % index})
                elif entry.get("verdict") not in {"resisted", "not_resisted", "pending"}:
                    issues.append({"code": "invalid_grill", "entity_id": cid, "message": "grill[%d] verdict must be resisted/not_resisted/pending" % index})


def build_claim_graph(claims, links, blocks, issues):
    unique_ids(links, "link_id", "evidence_links", issues)
    claim_by_id = {item.get("claim_id"): item for item in claims if isinstance(item, dict)}
    evidence_nodes, edges, valid_links = {}, [], []
    for link in links:
        if not isinstance(link, dict):
            continue
        lid = link.get("link_id", "unknown_link")
        claim = claim_by_id.get(link.get("claim_id"))
        if claim is None:
            issues.append({"code": "unknown_claim", "entity_id": lid, "message": "link references unknown claim_id"})
        if link.get("relation") not in RELATIONS:
            issues.append({"code": "invalid_relation", "entity_id": lid, "message": "relation must be supports/qualifies/contradicts/pending_review"})
        if link.get("evidence_type") not in EVIDENCE_TYPES:
            issues.append({"code": "invalid_evidence_type", "entity_id": lid, "message": "invalid evidence_type"})
        evidence_id = link.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            issues.append({"code": "missing_evidence_id", "entity_id": lid, "message": "evidence_id is required"})
            evidence_id = lid + ":evidence"
        valid_evidence_location = validate_location(link.get("location"), blocks, lid, issues)
        if not norm_text(link.get("reason")):
            issues.append({"code": "missing_link_reason", "entity_id": lid, "message": "reason must explain how evidence relates to claim"})
        claim_block = blocks.get(claim.get("location", {}).get("block_id"), {}) if claim else {}
        evidence_block = blocks.get(link.get("location", {}).get("block_id"), {}) if isinstance(link.get("location"), dict) else {}
        cross_section = bool(claim_block and evidence_block and claim_block.get("section") != evidence_block.get("section"))
        if valid_evidence_location:
            node = {
                "id": evidence_id, "kind": "evidence", "evidence_type": link.get("evidence_type"),
                "location": link.get("location"), "summary": link.get("summary", ""),
                "section": evidence_block.get("section"),
            }
            if evidence_id in evidence_nodes:
                previous = evidence_nodes[evidence_id]
                if previous.get("evidence_type") != node.get("evidence_type") or previous.get("location", {}).get("block_id") != node.get("location", {}).get("block_id"):
                    issues.append({"code": "evidence_identity_conflict", "entity_id": evidence_id, "message": "reused evidence_id must retain the same evidence type and block_id"})
            else:
                evidence_nodes[evidence_id] = node
        edge = {
            "link_id": lid, "claim_id": link.get("claim_id"), "evidence_id": evidence_id,
            "relation": link.get("relation"), "reason": link.get("reason", ""),
            "cross_section": cross_section,
            "claim_section": claim_block.get("section"), "evidence_section": evidence_block.get("section"),
            "location_valid": valid_evidence_location,
        }
        edges.append(edge)
        valid_links.append(link)
    core_audit = []
    claim_nodes = []
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        cid = claim.get("claim_id")
        related = [edge for edge in edges if edge.get("claim_id") == cid and edge.get("location_valid")]
        relations = sorted(set(edge.get("relation") for edge in related))
        core = claim.get("core") is True and claim.get("type") == "author_assertion"
        if core:
            adequate = bool(set(relations) & {"supports", "qualifies", "pending_review"})
            state = "relation_present" if adequate else "missing_support_qualification_or_pending"
            if not adequate:
                issues.append({"code": "core_claim_unlinked", "entity_id": cid, "message": "core author assertion lacks supports, qualifies, or pending_review relation"})
            core_audit.append({"claim_id": cid, "status": state, "relations": relations, "link_ids": [edge["link_id"] for edge in related]})
        claim_nodes.append({
            "id": cid, "kind": "claim", "type": claim.get("type"), "core": core,
            "text": claim.get("text"), "strength": claim.get("strength", "unspecified"),
            "scope": claim.get("scope", ""), "qualifiers": claim.get("qualifiers", []),
            "limitations": claim.get("limitations", []), "location": claim.get("location"),
            "strong": is_strong(claim), "grill": claim.get("grill", []),
        })
    graph = {
        "schema_version": "1.0", "nodes": claim_nodes + list(evidence_nodes.values()),
        "edges": edges, "core_claim_audit": core_audit,
        "cross_section_edges": [edge for edge in edges if edge["cross_section"]],
        "grill_policy": "Grill entries are challenges and responses, never automatically converted to findings.",
    }
    return graph, valid_links


def build_promise_matrix(promises, findings, blocks, issues):
    unique_ids(promises, "promise_id", "promises", issues)
    rows = []
    for promise in promises:
        if not isinstance(promise, dict):
            continue
        pid = promise.get("promise_id", "unknown_promise")
        valid_promise_location = validate_location(promise.get("location"), blocks, pid, issues)
        required = promise.get("required_delivery", ["method", "result"])
        if not isinstance(required, list) or not required or any(kind not in {"method", "result"} for kind in required):
            issues.append({"code": "invalid_required_delivery", "entity_id": pid, "message": "required_delivery must be a non-empty subset of method/result"})
            required = ["method", "result"]
        deliveries = promise.get("deliveries", [])
        if not isinstance(deliveries, list):
            issues.append({"code": "invalid_deliveries", "entity_id": pid, "message": "deliveries must be a list"})
            deliveries = []
        valid_deliveries, delivered_kinds = [], set()
        for index, delivery in enumerate(deliveries):
            did = "%s:delivery[%d]" % (pid, index)
            if not isinstance(delivery, dict):
                issues.append({"code": "invalid_delivery", "entity_id": did, "message": "delivery must be an object"})
                continue
            kind = delivery.get("kind")
            if kind not in {"method", "result", "discussion", "supplement"}:
                issues.append({"code": "invalid_delivery_kind", "entity_id": did, "message": "invalid delivery kind"})
            if validate_location(delivery.get("location"), blocks, did, issues):
                valid_deliveries.append(delivery)
                if kind in required:
                    delivered_kinds.add(kind)
        missing = [kind for kind in required if kind not in delivered_kinds]
        status = "delivered" if not missing else ("partial" if delivered_kinds else "undelivered")
        linked_findings = [f.get("finding_id") for f in findings if isinstance(f, dict) and pid in (f.get("promise_ids") or [])]
        if missing and not linked_findings:
            issues.append({"code": "promise_gap_not_triaged", "entity_id": pid, "message": "missing delivery %s has no linked finding; matrix records gap but does not invent one" % missing})
        rows.append({
            "promise_id": pid, "promise": promise.get("promise", ""),
            "location": promise.get("location"), "location_valid": valid_promise_location,
            "required_delivery": required, "deliveries": valid_deliveries,
            "delivered_kinds": sorted(delivered_kinds), "missing_delivery": missing,
            "status": status, "finding_ids": linked_findings,
            "notes": promise.get("notes", ""),
        })
    summary = {state: sum(1 for row in rows if row["status"] == state) for state in ("delivered", "partial", "undelivered")}
    return {"schema_version": "1.0", "summary": summary, "rows": rows}


def recommended_severity(finding, rationale):
    if finding.get("type") == "suggestion":
        return "suggestion"
    impact = rationale.get("conclusion_impact")
    reasoning_break = rationale.get("reasoning_break")
    repairability = rationale.get("repairability")
    if impact == "high" and reasoning_break == "high" and repairability == "hard":
        return "critical"
    if impact == "high" or reasoning_break == "high":
        return "major"
    return "minor"


def generic_revision_text(value):
    text = norm_text(value).strip(" ：:。.;；").casefold()
    return text in GENERIC_REVISION_TEXTS


def validate_findings(findings, claims, links, promises, blocks, issues):
    unique_ids(findings, "finding_id", "findings", issues)
    claim_by_id = {c.get("claim_id"): c for c in claims if isinstance(c, dict)}
    link_by_id = {l.get("link_id"): l for l in links if isinstance(l, dict)}
    link_ids = set(link_by_id)
    promise_ids = {p.get("promise_id") for p in promises if isinstance(p, dict)}
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        fid = finding.get("finding_id", "unknown_finding")
        original_status = finding.get("status", "pending_review")
        if original_status not in {"confirmed", "pending_review"}:
            finding["status"] = "pending_review"
            issues.append({"code": "invalid_finding_status", "entity_id": fid, "message": "status must be confirmed/pending_review; downgraded"})
        valid_location = validate_location(finding.get("location"), blocks, fid, issues)
        if not valid_location and finding.get("status") == "confirmed":
            finding["status"] = "pending_review"
            finding["downgrade_reason"] = "location or verbatim quote failed validation"
        if finding.get("type") not in FINDING_TYPES:
            issues.append({"code": "invalid_finding_type", "entity_id": fid, "message": "invalid finding type"})
        if finding.get("facet") not in FACETS:
            issues.append({"code": "invalid_facet", "entity_id": fid, "message": "facet must be one of %s" % FACETS})
        if finding.get("severity") not in SEVERITIES:
            issues.append({"code": "invalid_severity", "entity_id": fid, "message": "severity must be critical/major/minor/suggestion"})
        if finding.get("type") == "suggestion" and finding.get("severity") != "suggestion":
            issues.append({"code": "suggestion_severity", "entity_id": fid, "message": "suggestion type must use suggestion severity"})
        if not norm_text(finding.get("reason")):
            issues.append({"code": "missing_reason", "entity_id": fid, "message": "reason is required"})
        rationale = finding.get("severity_rationale")
        if not isinstance(rationale, dict) or not norm_text(rationale.get("explanation")):
            issues.append({"code": "missing_severity_rationale", "entity_id": fid, "message": "severity_rationale.explanation is required"})
        else:
            for key in ("conclusion_impact", "reasoning_break", "repairability"):
                if not norm_text(rationale.get(key)):
                    issues.append({"code": "missing_severity_rationale", "entity_id": fid, "message": "severity_rationale.%s is required" % key})
        if isinstance(rationale, dict):
            valid_rationale_values = True
            for key in ("conclusion_impact", "reasoning_break"):
                if rationale.get(key) not in {"high", "medium", "low", "none"}:
                    valid_rationale_values = False
                    issues.append({"code": "invalid_severity_rationale", "entity_id": fid, "message": "%s must be high/medium/low/none" % key})
            if rationale.get("repairability") not in {"easy", "moderate", "hard"}:
                valid_rationale_values = False
                issues.append({"code": "invalid_severity_rationale", "entity_id": fid, "message": "repairability must be easy/moderate/hard"})
            if valid_rationale_values:
                recommended = recommended_severity(finding, rationale)
                finding["severity_recommendation"] = recommended
                if finding.get("severity") in SEVERITIES and finding.get("severity") != recommended:
                    issues.append({"code": "severity_mismatch", "entity_id": fid, "message": "severity %s does not match rationale-derived recommendation %s" % (finding.get("severity"), recommended)})
        linked_claims = [claim_by_id[cid] for cid in (finding.get("claim_ids") or []) if cid in claim_by_id]
        for cid in finding.get("claim_ids") or []:
            if cid not in claim_by_id:
                issues.append({"code": "unknown_finding_claim", "entity_id": fid, "message": "unknown claim_id %s" % cid})
        for lid in finding.get("evidence_link_ids") or []:
            if lid not in link_ids:
                issues.append({"code": "unknown_finding_link", "entity_id": fid, "message": "unknown evidence link_id %s" % lid})
        for pid in finding.get("promise_ids") or []:
            if pid not in promise_ids:
                issues.append({"code": "unknown_finding_promise", "entity_id": fid, "message": "unknown promise_id %s" % pid})
        if finding.get("status") == "confirmed" and finding.get("type") in REASONING_FINDING_TYPES:
            linked_claim_ids = set(finding.get("claim_ids") or [])
            linked_link_ids = set(finding.get("evidence_link_ids") or [])
            has_chain = bool(linked_claim_ids and linked_link_ids)
            has_promise = bool(finding.get("promise_ids"))
            if not (has_chain or has_promise):
                issues.append({"code": "finding_reasoning_unanchored", "entity_id": fid, "message": "confirmed reasoning/evidence/method/cross-section finding needs a claim-evidence chain or a promise anchor"})
                finding["status"] = "pending_review"
                finding["downgrade_reason"] = "reasoning finding lacks a claim-evidence chain or promise anchor"
            if linked_link_ids:
                invalid_links = []
                mismatched_links = []
                for lid in sorted(linked_link_ids):
                    link = link_by_id.get(lid)
                    if link is None:
                        continue
                    location = link.get("location")
                    block = blocks.get(location.get("block_id"), {}) if isinstance(location, dict) else {}
                    if not block or not quote_in_block(location.get("quote"), block.get("text", "")):
                        invalid_links.append(lid)
                    if link.get("claim_id") not in linked_claim_ids:
                        mismatched_links.append(lid)
                if invalid_links:
                    issues.append({"code": "finding_evidence_location_invalid", "entity_id": fid, "message": "linked evidence has invalid location or quote: %s" % invalid_links})
                    finding["status"] = "pending_review"
                    finding["downgrade_reason"] = "linked evidence location or quote failed validation"
                if mismatched_links:
                    issues.append({"code": "finding_evidence_claim_mismatch", "entity_id": fid, "message": "linked evidence belongs to a different claim: %s" % mismatched_links})
                    finding["status"] = "pending_review"
                    finding["downgrade_reason"] = "linked evidence does not belong to the finding's linked claim"
        if linked_claims and all(c.get("type") in {"cited_view", "hypothesis", "limitation", "control_expectation"} for c in linked_claims) and not (finding.get("promise_ids") or []):
            linked_edges = [link_by_id[lid] for lid in (finding.get("evidence_link_ids") or []) if lid in link_by_id]
            citation_mismatch = (
                all(c.get("type") == "cited_view" for c in linked_claims)
                and finding.get("type") == "citation_support"
                and any(edge.get("evidence_type") == "cited_source" and edge.get("relation") == "contradicts" for edge in linked_edges)
            )
            if not citation_mismatch:
                if finding.get("status") == "confirmed":
                    finding["status"] = "pending_review"
                    finding["downgrade_reason"] = "cited views, hypotheses, limitations, and control expectations cannot directly establish an author defect"
                issues.append({"code": "non_author_defect_guard", "entity_id": fid, "message": "finding linked only to non-author/non-defect statement types; not accepted as confirmed"})
        revision = finding.get("revision")
        if not isinstance(revision, dict):
            issues.append({"code": "missing_revision", "entity_id": fid, "message": "revision object is required"})
            continue
        target = revision.get("target_quote")
        location_quote = (finding.get("location") or {}).get("quote") if isinstance(finding.get("location"), dict) else None
        if not norm_text(target) or norm_text(target) != norm_text(location_quote):
            issues.append({"code": "revision_target_mismatch", "entity_id": fid, "message": "revision.target_quote must exactly match the finding location quote after whitespace normalization"})
        if not norm_text(revision.get("action")):
            issues.append({"code": "missing_revision_action", "entity_id": fid, "message": "revision.action is required"})
        if not norm_text(revision.get("completion_test")):
            issues.append({"code": "missing_completion_test", "entity_id": fid, "message": "revision.completion_test is required"})
        if generic_revision_text(revision.get("action")) or generic_revision_text(revision.get("completion_test")):
            issues.append({"code": "generic_revision_text", "entity_id": fid, "message": "revision.action/completion_test must name the concrete edit or evidence and verification condition"})
            if finding.get("status") == "confirmed":
                finding["status"] = "pending_review"
                finding["downgrade_reason"] = "revision action or completion test is generic"
        if not norm_text(revision.get("replacement_text")) and not norm_text(revision.get("required_evidence")):
            issues.append({"code": "non_actionable_revision", "entity_id": fid, "message": "revision needs replacement_text or required_evidence"})


def coverage_from_meta(meta, template, chunks, issues):
    coverage = {
        "chunks": meta.get("chunks", template.get("chunks", [])),
        "sections": meta.get("sections", template.get("sections", [])),
        "facets": meta.get("facets", template.get("facets", {})),
        "cross_section": meta.get("cross_section", template.get("cross_section", {})),
        "sources": template.get("sources", []),
    }
    complete = True
    source_records = coverage["sources"] if isinstance(coverage["sources"], list) else []
    if not source_records:
        complete = False
        issues.append({"code": "no_source_coverage", "entity_id": "sources", "message": "no extracted source is available; review cannot be complete"})
    for source in source_records:
        if not isinstance(source, dict) or source.get("extraction_status") != "extracted":
            complete = False
            sid = source.get("source_id", "unknown_source") if isinstance(source, dict) else "unknown_source"
            state = source.get("extraction_status", "invalid") if isinstance(source, dict) else "invalid"
            issues.append({"code": "source_coverage_incomplete", "entity_id": sid, "message": "source extraction status %s prevents a complete claim" % state})
    chunk_by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    seen_chunks = set()
    chunk_records = coverage["chunks"] if isinstance(coverage["chunks"], list) else []
    if not isinstance(coverage["chunks"], list):
        complete = False
        issues.append({"code": "invalid_chunk_coverage", "entity_id": "chunks", "message": "chunks coverage must be a list"})
    for record in chunk_records:
        if not isinstance(record, dict):
            complete = False
            issues.append({"code": "invalid_chunk_coverage", "entity_id": "chunks", "message": "chunk coverage record must be an object"})
            continue
        cid = record.get("chunk_id")
        if cid not in chunk_by_id:
            complete = False
            issues.append({"code": "unknown_chunk_coverage", "entity_id": str(cid), "message": "coverage references an unknown chunk"})
            continue
        if cid in seen_chunks:
            complete = False
            issues.append({"code": "duplicate_chunk_coverage", "entity_id": cid, "message": "chunk has duplicate coverage records"})
        seen_chunks.add(cid)
        expected = set(chunk_by_id[cid].get("block_ids", []))
        reviewed = set(record.get("blocks_reviewed") or [])
        if record.get("status") != "read" or reviewed != expected:
            complete = False
            issues.append({"code": "chunk_coverage_incomplete", "entity_id": str(cid), "message": "chunk must be status=read and list every expected block_id"})
    for cid in chunk_by_id:
        if cid not in seen_chunks:
            complete = False
            issues.append({"code": "chunk_coverage_missing", "entity_id": cid, "message": "chunk has no coverage record"})
    facets = coverage["facets"] if isinstance(coverage["facets"], dict) else {}
    for facet in FACETS:
        record = facets.get(facet, {})
        if not isinstance(record, dict) or record.get("status") not in DONE_FACETS:
            complete = False
            issues.append({"code": "facet_incomplete", "entity_id": facet, "message": "facet status must be checked_clean or issues_found for completion"})
    cross = coverage["cross_section"] if isinstance(coverage["cross_section"], dict) else {}
    for name in CROSS_CHECKS:
        record = cross.get(name, {})
        if not isinstance(record, dict) or record.get("status") not in DONE_CROSS or not norm_text(record.get("notes")):
            complete = False
            issues.append({"code": "cross_section_incomplete", "entity_id": name, "message": "cross-section check needs a completed status and notes"})
    sections = coverage["sections"] if isinstance(coverage["sections"], list) else []
    if not isinstance(coverage["sections"], list):
        complete = False
        issues.append({"code": "invalid_section_coverage", "entity_id": "sections", "message": "sections coverage must be a list"})
    seen_sections = set()
    for record in sections:
        if not isinstance(record, dict):
            complete = False
            issues.append({"code": "invalid_section_coverage", "entity_id": "sections", "message": "section coverage record must be an object"})
            continue
        name = str(record.get("section"))
        seen_sections.add(name)
        state = record.get("status")
        if state not in {"reviewed", "missing", "not_applicable"}:
            complete = False
            issues.append({"code": "section_incomplete", "entity_id": name, "message": "section status %s does not establish completed coverage" % state})
        if state in {"missing", "not_applicable", "unable_to_check"} and not norm_text(record.get("notes")):
            complete = False
            issues.append({"code": "section_gap_unexplained", "entity_id": name, "message": "missing/not_applicable/unable section requires notes"})
    for template_section in template.get("sections", []):
        name = template_section.get("section") if isinstance(template_section, dict) else None
        if name and name not in seen_sections:
            complete = False
            issues.append({"code": "section_coverage_missing", "entity_id": name, "message": "template section has no coverage record"})
    coverage["complete"] = complete
    return coverage


def result_value(field, case_id, status, report_path, findings, sources, uncertainty, change_log, graph_path, matrix_path, coverage_path, meta, coverage):
    known = {
        "case_id": case_id, "status": status, "review_report": str(report_path),
        "findings": findings, "sources": sources, "uncertainty": uncertainty,
        "change_log": change_log, "claim_graph": str(graph_path),
        "promise_matrix": str(matrix_path), "coverage": str(coverage_path),
        "summary": meta.get("summary", ""), "review_summary": meta.get("summary", ""),
        "facet_coverage": coverage.get("facets", {}),
        "cross_section_coverage": coverage.get("cross_section", {}),
    }
    return known.get(field, empty_value(field, case_id, report_path))


def md_escape(value):
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def render_report(case_id, synthetic, status, findings, graph, matrix, coverage, sources, uncertainty, change_log, issues, blocks, meta):
    title = "# SYNTHETIC / 合成示例：主张—证据审查报告" if synthetic else "# 主张—证据审查报告"
    lines = [title, "", "> 合成示例，非正式结果；所有论文、引文和结论均为虚构。" if synthetic else "> 本报告仅依据已登记并可定位的输入材料。", "",
             "- case_id: `%s`" % case_id, "- status: **%s**" % status,
             "- findings: **%d**（confirmed %d；pending_review %d）" % (len(findings), sum(f.get("status") == "confirmed" for f in findings), sum(f.get("status") == "pending_review" for f in findings)),
             "", "## 审查结论摘要", "", meta.get("summary") or "未提供摘要；不补写结论。", "", "## Findings", ""]
    if not findings:
        lines.extend(["无 finding。图谱缺口不会被自动转化为缺陷。", ""])
    severity_order = {"critical": 0, "major": 1, "minor": 2, "suggestion": 3}
    evidence_nodes = {node.get("id"): node for node in graph.get("nodes", []) if node.get("kind") == "evidence"}
    for finding in sorted(findings, key=lambda f: (severity_order.get(f.get("severity"), 9), str(f.get("finding_id")))):
        lines.extend([
            "### %s — %s / %s / %s" % (finding.get("finding_id"), finding.get("severity"), finding.get("type"), finding.get("status")), "",
            "- facet: `%s`" % finding.get("facet"),
            "- sentence location: %s" % location_label(finding.get("location"), blocks),
            "- verbatim quote: “%s”" % (finding.get("location") or {}).get("quote", ""),
            "- reason: %s" % finding.get("reason", ""),
            "- linked claims: %s" % ", ".join(finding.get("claim_ids") or []) if finding.get("claim_ids") else "- linked claims: none",
            "- linked promises: %s" % ", ".join(finding.get("promise_ids") or []) if finding.get("promise_ids") else "- linked promises: none",
        ])
        linked_link_ids = set(finding.get("evidence_link_ids") or [])
        if linked_link_ids:
            lines.append("- linked evidence:")
            for edge in graph.get("edges", []):
                if edge.get("link_id") not in linked_link_ids:
                    continue
                node = evidence_nodes.get(edge.get("evidence_id"), {})
                location = node.get("location") or {}
                lines.append("  - `%s` %s %s `%s` at %s — “%s”；relation reason: %s" % (
                    edge.get("link_id"), edge.get("relation"), node.get("evidence_type", "unknown"),
                    edge.get("evidence_id"), location_label(location, blocks),
                    location.get("quote", ""), edge.get("reason", "")))
        else:
            lines.append("- linked evidence: none")
        rationale = finding.get("severity_rationale") or {}
        lines.append("- severity rationale: conclusion impact=%s; reasoning break=%s; repairability=%s. %s" % (
            rationale.get("conclusion_impact", "?"), rationale.get("reasoning_break", "?"), rationale.get("repairability", "?"), rationale.get("explanation", "")))
        if finding.get("downgrade_reason"):
            lines.append("- downgrade: %s" % finding["downgrade_reason"])
        revision = finding.get("revision") or {}
        lines.extend(["- revision target: “%s”" % revision.get("target_quote", ""), "- action: %s" % revision.get("action", "")])
        if revision.get("replacement_text"):
            lines.append("- replacement text: “%s”" % revision["replacement_text"])
        if revision.get("required_evidence"):
            lines.append("- required evidence: %s" % revision["required_evidence"])
        lines.extend(["- completion test: %s" % revision.get("completion_test", ""), ""])
    lines.extend(["## 跨章节主张—证据图谱", "", "核心作者主张必须连接 supports、qualifies 或 pending_review；cited_view/hypothesis/limitation/control_expectation 不直接构成作者缺陷。", "",
                  "| claim | type / strength | scope and qualifiers | relations | cross-section |", "|---|---|---|---|---|"])
    for node in graph["nodes"]:
        if node.get("kind") != "claim":
            continue
        edges = [edge for edge in graph["edges"] if edge.get("claim_id") == node.get("id")]
        relations = ", ".join("%s:%s" % (edge.get("relation"), edge.get("evidence_id")) for edge in edges) or "NONE"
        cross = "yes" if any(edge.get("cross_section") for edge in edges) else "no"
        qualifiers = node.get("qualifiers") or []
        scope = "; ".join([str(node.get("scope") or "")] + [str(item) for item in qualifiers])
        lines.append("| %s | %s / %s | %s | %s | %s |" % (
            node.get("id"), node.get("type"), node.get("strength"), md_escape(scope), md_escape(relations), cross))
    lines.extend(["", "### Adversarial Grill（不是 finding 列表）", ""])
    any_grill = False
    for node in graph["nodes"]:
        if node.get("kind") == "claim" and node.get("strong"):
            any_grill = True
            lines.append("- **%s**:" % node.get("id"))
            for entry in node.get("grill") or []:
                lines.append("  - [%s] %s → %s" % (entry.get("verdict"), entry.get("challenge"), entry.get("response")))
    if not any_grill:
        lines.append("无标记为 strong 的作者主张。")
    lines.extend(["", "## 承诺—交付矩阵", "", "| promise | required | delivered | missing | status | findings |", "|---|---|---|---|---|---|"])
    for row in matrix["rows"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            row.get("promise_id"), ", ".join(row.get("required_delivery") or []),
            ", ".join(row.get("delivered_kinds") or []) or "none",
            ", ".join(row.get("missing_delivery") or []) or "none", row.get("status"),
            ", ".join(row.get("finding_ids") or []) or "none"))
    lines.extend(["", "## 六分面与跨章节覆盖", "", "| facet | status | notes |", "|---|---|---|"])
    for facet in FACETS:
        record = coverage.get("facets", {}).get(facet, {})
        lines.append("| %s (`%s`) | %s | %s |" % (FACET_LABELS[facet], facet, record.get("status", "not_checked"), md_escape(record.get("notes"))))
    lines.extend(["", "| cross-section check | status | notes |", "|---|---|---|"])
    for name in CROSS_CHECKS:
        record = coverage.get("cross_section", {}).get(name, {})
        lines.append("| %s | %s | %s |" % (name, record.get("status", "not_checked"), md_escape(record.get("notes"))))
    read_chunks = sum(1 for record in coverage.get("chunks", []) if isinstance(record, dict) and record.get("status") == "read")
    lines.extend(["", "Chunks read: **%d/%d**。" % (read_chunks, len(coverage.get("chunks", []))), "", "### 章节登记", ""])
    for record in coverage.get("sections", []):
        if isinstance(record, dict):
            lines.append("- %s: %s — %s" % (record.get("section"), record.get("status"), record.get("notes", "")))
    lines.extend(["", "## Sources", "", "| source | path | extraction | detail |", "|---|---|---|---|"])
    for source in sources:
        lines.append("| %s | %s | %s | %s |" % (source.get("source_id"), md_escape(source.get("relative_path", source.get("path"))), source.get("extraction_status"), md_escape(source.get("detail"))))
    lines.extend(["", "## Validation / pending limits", ""])
    lines.extend("- %s: %s" % (issue.get("code"), issue.get("message")) for issue in issues) if issues else lines.append("无结构校验错误。无错误不等于科学结论为真。")
    lines.extend(["", "## Uncertainty", ""])
    lines.extend("- %s" % item for item in (uncertainty or ["无额外不确定性登记。"]))
    lines.extend(["", "## Change log", ""])
    lines.extend("- %s" % item for item in change_log)
    lines.append("")
    return "\n".join(lines)


def main():
    args = parse_args()
    work_dir, out_dir = Path(args.work_dir), Path(args.out_dir)
    generated_at = utc_now(args.generated_at)
    out_dir.mkdir(parents=True, exist_ok=True)
    issues = []
    try:
        manifest = read_json(work_dir / "source_manifest.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        manifest = {"case_id": "unknown_case", "output_contract_fields": DEFAULT_FIELDS, "sources": [], "chunks": [], "uncertainty": ["source manifest unavailable: %s" % exc]}
        issues.append({"code": "missing_manifest", "entity_id": "source_manifest.json", "message": str(exc)})
    try:
        blocks_list = read_json(work_dir / "blocks.json").get("blocks", [])
    except (OSError, ValueError, json.JSONDecodeError, AttributeError) as exc:
        blocks_list = []
        issues.append({"code": "missing_blocks", "entity_id": "blocks.json", "message": str(exc)})
    blocks = {block.get("block_id"): block for block in blocks_list if isinstance(block, dict) and block.get("block_id")}
    claims = load_agent_file(work_dir, "claims.json", {"claims": []}, issues).get("claims", [])
    links = load_agent_file(work_dir, "evidence_links.json", {"evidence_links": []}, issues).get("evidence_links", [])
    promises = load_agent_file(work_dir, "promises.json", {"promises": []}, issues).get("promises", [])
    findings = load_agent_file(work_dir, "findings.json", {"findings": []}, issues).get("findings", [])
    meta = load_agent_file(work_dir, "review_meta.json", {}, issues)
    try:
        template = read_json(work_dir / "coverage_template.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        template = {"sources": [], "chunks": [], "sections": [], "facets": {}, "cross_section": {}}
        issues.append({"code": "missing_coverage_template", "entity_id": "coverage_template.json", "message": str(exc)})
    validate_claims(claims, blocks, issues)
    graph, valid_links = build_claim_graph(claims, links, blocks, issues)
    matrix = build_promise_matrix(promises, findings, blocks, issues)
    validate_findings(findings, claims, links, promises, blocks, issues)
    coverage = coverage_from_meta(meta, template, manifest.get("chunks", []), issues)
    manifest_uncertainty = manifest.get("uncertainty") if isinstance(manifest.get("uncertainty"), list) else []
    meta_uncertainty = meta.get("uncertainty") if isinstance(meta.get("uncertainty"), list) else []
    if meta.get("uncertainty") is not None and not isinstance(meta.get("uncertainty"), list):
        issues.append({"code": "invalid_uncertainty", "entity_id": "review_meta.json", "message": "uncertainty must be a list; non-list value not propagated"})
    uncertainty = list(dict.fromkeys(manifest_uncertainty + meta_uncertainty))
    for finding in findings:
        if isinstance(finding, dict) and finding.get("status") == "pending_review":
            uncertainty.append("%s is pending_review; confirm its location and basis before accepting it" % finding.get("finding_id"))
    null_reasons = {}
    fields = manifest.get("output_contract_fields") or DEFAULT_FIELDS
    graph_path, matrix_path, coverage_path = out_dir / "claim_graph.json", out_dir / "promise_matrix.json", out_dir / "coverage.json"
    report_path = out_dir / "review_report.md"
    change_log = ["prepared source blocks and honest partial", "validated claim graph, promise deliveries, finding quotes and revisions", "rendered report and machine-readable matrices"]
    if isinstance(meta.get("change_log"), list):
        change_log.extend(meta["change_log"])
    elif meta.get("change_log") is not None:
        issues.append({"code": "invalid_change_log", "entity_id": "review_meta.json", "message": "change_log must be a list; non-list value not propagated"})
    case_id = manifest.get("case_id", "unknown_case")
    status = "complete" if coverage.get("complete") and not issues else "partial"
    result = {}
    for field in fields:
        value = result_value(field, case_id, status, report_path, findings, manifest.get("sources", []), uncertainty, change_log, graph_path, matrix_path, coverage_path, meta, coverage)
        result[field] = value
        if value is None:
            null_reasons[field] = "output_contract requested this field, but no typed producer is defined; left null rather than fabricated"
    # Mandatory core fields survive even a malformed custom contract.
    result.update({
        "case_id": case_id, "status": status, "review_report": str(report_path),
        "findings": findings, "sources": manifest.get("sources", []),
        "uncertainty": uncertainty, "change_log": change_log,
        "claim_graph": str(graph_path), "promise_matrix": str(matrix_path),
        "coverage": str(coverage_path), "validation": {"errors": issues, "error_count": len(issues)},
        "null_reasons": null_reasons, "generated_at": generated_at,
        "synthetic": bool(manifest.get("synthetic", False)),
    })
    if null_reasons:
        result["status"] = status = "partial"
    graph.update({"case_id": case_id, "synthetic": result["synthetic"], "generated_at": generated_at, "validation_errors": issues})
    matrix.update({"case_id": case_id, "synthetic": result["synthetic"], "generated_at": generated_at})
    coverage.update({"case_id": case_id, "generated_at": generated_at})
    write_json(graph_path, graph)
    write_json(matrix_path, matrix)
    write_json(coverage_path, coverage)
    report = render_report(case_id, result["synthetic"], status, findings, graph, matrix, coverage, manifest.get("sources", []), uncertainty, change_log, issues, blocks, meta)
    write_text(report_path, report)
    result["review_report"] = report
    result["review_report_path"] = str(report_path)
    write_json(out_dir / "result.json", result)
    print("Built %d findings, %d graph edges, %d promise rows; status=%s; validation_errors=%d" % (
        len(findings), len(graph.get("edges", [])), len(matrix.get("rows", [])), status, len(issues)))
    if args.strict and issues:
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("build_review.py fatal error: %s" % exc, file=sys.stderr)
        sys.exit(2)
