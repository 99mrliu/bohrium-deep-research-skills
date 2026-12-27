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
LINK_FITS = {"adequate", "partial", "inadequate", "unknown"}
SCOPE_TRANSFERS = {"none", "strength", "causal", "endpoint", "population", "time"}
GRILL_CATEGORIES = {"design", "endpoint", "scope", "statistics", "alternative", "measurement"}
CHAIN_VERDICTS = {"adequate", "qualified", "unsupported", "pending"}
VAGUE_REVISION_PHRASES = {
    "加强论证", "补充论证", "提高逻辑性", "充分证明", "进一步完善", "增强说服力",
    "strengthen the argument", "strengthen argument", "add more evidence",
    "improve the logic", "make the conclusion stronger", "provide more detail",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--strict", action="store_true", help="exit 2 after writing outputs if validation errors remain")
    parser.add_argument("--generated-at", help="fixed ISO timestamp; defaults to source manifest created_at")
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


def downgrade(finding, reason):
    if finding.get("status") == "confirmed":
        finding["status"] = "pending_review"
        finding["downgrade_reason"] = reason


def vague_revision_text(value):
    text = norm_text(value).lower()
    return any(phrase in text for phrase in VAGUE_REVISION_PHRASES)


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
                elif entry.get("category") not in GRILL_CATEGORIES:
                    issues.append({"code": "invalid_grill_category", "entity_id": cid, "message": "grill[%d].category must be one of %s" % (index, sorted(GRILL_CATEGORIES))})
            categories = [entry.get("category") for entry in grill if isinstance(entry, dict)]
            if len(categories) != len(set(categories)):
                issues.append({"code": "duplicate_grill_category", "entity_id": cid, "message": "strong claim needs distinct adversarial challenge categories"})


def validate_grill_findings(claims, findings, issues):
    for claim in claims:
        if not isinstance(claim, dict) or not is_strong(claim):
            continue
        cid = claim.get("claim_id")
        confirmed = [f for f in findings if isinstance(f, dict) and f.get("status") == "confirmed" and cid in (f.get("claim_ids") or [])]
        for index, entry in enumerate(claim.get("grill") or []):
            if isinstance(entry, dict) and entry.get("verdict") == "not_resisted" and not confirmed:
                issues.append({"code": "unresisted_grill_unreported", "entity_id": cid, "message": "grill[%d] is not_resisted but no confirmed finding is linked to the claim" % index})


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
        core_link = bool(claim and claim.get("type") == "author_assertion" and claim.get("core") is True)
        fit = link.get("fit")
        transfer = link.get("transfer")
        if core_link:
            if fit not in LINK_FITS:
                issues.append({"code": "missing_evidence_fit", "entity_id": lid, "message": "core-claim evidence link needs fit=adequate/partial/inadequate/unknown"})
            if not isinstance(transfer, list) or not transfer or any(item not in SCOPE_TRANSFERS for item in transfer) or ("none" in transfer and len(transfer) > 1):
                issues.append({"code": "invalid_scope_transfer", "entity_id": lid, "message": "core-claim evidence link needs a non-empty transfer subset; use ['none'] only when no transfer occurs"})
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
            "fit": fit, "transfer": transfer,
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
        "schema_version": "1.1", "nodes": claim_nodes + list(evidence_nodes.values()),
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


def apply_core_evidence_audit(graph, claims, findings, issues):
    for audit in graph.get("core_claim_audit", []):
        cid = audit.get("claim_id")
        edges = [edge for edge in graph.get("edges", []) if edge.get("claim_id") == cid and edge.get("location_valid")]
        adequate = [edge for edge in edges if edge.get("relation") in {"supports", "qualifies"} and edge.get("fit") == "adequate"]
        reported = [f.get("finding_id") for f in findings if isinstance(f, dict) and f.get("status") == "confirmed" and cid in (f.get("claim_ids") or [])]
        audit["adequate_link_ids"] = [edge.get("link_id") for edge in adequate]
        audit["confirmed_finding_ids"] = reported
        if adequate:
            audit["support_quality"] = "adequate"
        elif reported:
            audit["support_quality"] = "reported_gap"
        else:
            audit["support_quality"] = "unresolved"
            issues.append({"code": "core_claim_unsupported_unreported", "entity_id": cid, "message": "core claim has no adequate evidence link and no confirmed linked finding"})


def validate_reasoning_chains(chains, claims, links, findings, blocks, issues):
    unique_ids(chains, "chain_id", "reasoning_chains", issues)
    claim_by_id = {c.get("claim_id"): c for c in claims if isinstance(c, dict)}
    link_by_id = {link.get("link_id"): link for link in links if isinstance(link, dict)}
    finding_by_id = {f.get("finding_id"): f for f in findings if isinstance(f, dict)}
    rows, seen_claims = [], set()

    def valid_owned_links(values, cid, entity_id, field, issues_list, require_nonempty=True):
        if not isinstance(values, list) or (require_nonempty and not values):
            issues_list.append({"code": "invalid_chain_links", "entity_id": entity_id, "message": "%s must be a non-empty list of link_id" % field})
            return []
        valid = []
        for lid in values:
            link = link_by_id.get(lid)
            if link is None:
                issues_list.append({"code": "unknown_chain_link", "entity_id": entity_id, "message": "%s references unknown link_id %s" % (field, lid)})
            elif link.get("claim_id") != cid:
                issues_list.append({"code": "chain_link_claim_mismatch", "entity_id": entity_id, "message": "%s link %s belongs to another claim" % (field, lid)})
            else:
                valid.append(lid)
        return valid

    for chain in chains:
        if not isinstance(chain, dict):
            continue
        rid = chain.get("chain_id", "unknown_chain")
        cid = chain.get("claim_id")
        claim = claim_by_id.get(cid)
        if claim is None:
            issues.append({"code": "unknown_chain_claim", "entity_id": rid, "message": "chain references unknown claim_id"})
            continue
        if claim.get("type") != "author_assertion" or claim.get("core") is not True:
            issues.append({"code": "invalid_chain_claim_role", "entity_id": rid, "message": "reasoning chain must target a core author_assertion"})
        if cid in seen_claims:
            issues.append({"code": "duplicate_claim_chain", "entity_id": str(cid), "message": "each core claim needs exactly one reasoning chain"})
        seen_claims.add(cid)
        premise_ids = valid_owned_links(chain.get("premise_link_ids"), cid, rid, "premise_link_ids", issues)
        assumptions = chain.get("bridge_assumptions", [])
        if not isinstance(assumptions, list):
            issues.append({"code": "invalid_bridge_assumptions", "entity_id": rid, "message": "bridge_assumptions must be a list"})
            assumptions = []
        assumption_rows, assumption_ids = [], set()
        for index, assumption in enumerate(assumptions):
            aid = "%s:A%d" % (rid, index + 1)
            if not isinstance(assumption, dict) or not norm_text(assumption.get("text")):
                issues.append({"code": "invalid_bridge_assumption", "entity_id": aid, "message": "bridge assumption needs non-empty text"})
                continue
            if assumption.get("assumption_id") in assumption_ids:
                issues.append({"code": "duplicate_assumption_id", "entity_id": str(assumption.get("assumption_id")), "message": "assumption_id must be unique within chain"})
            assumption_ids.add(assumption.get("assumption_id"))
            status = assumption.get("status")
            if status not in {"supported", "unresolved", "refuted"}:
                issues.append({"code": "invalid_assumption_status", "entity_id": aid, "message": "status must be supported/unresolved/refuted"})
            basis_ids = valid_owned_links(assumption.get("basis_link_ids", []), cid, aid, "basis_link_ids", issues, require_nonempty=False)
            if status in {"supported", "refuted"} and not basis_ids:
                issues.append({"code": "assumption_basis_missing", "entity_id": aid, "message": "supported/refuted assumption needs at least one basis link"})
            assumption_rows.append({"assumption_id": assumption.get("assumption_id", aid), "text": assumption.get("text"), "status": status, "basis_link_ids": basis_ids})
        alternatives = chain.get("alternative_explanations", [])
        if not isinstance(alternatives, list):
            issues.append({"code": "invalid_alternatives", "entity_id": rid, "message": "alternative_explanations must be a list"})
            alternatives = []
        alternative_rows = []
        for index, alternative in enumerate(alternatives):
            aid = "%s:X%d" % (rid, index + 1)
            if not isinstance(alternative, dict) or not norm_text(alternative.get("explanation")):
                issues.append({"code": "invalid_alternative", "entity_id": aid, "message": "alternative needs a concrete explanation"})
                continue
            disposition = alternative.get("disposition")
            if disposition not in {"excluded", "open", "pending"}:
                issues.append({"code": "invalid_alternative_disposition", "entity_id": aid, "message": "disposition must be excluded/open/pending"})
            basis_ids = valid_owned_links(alternative.get("basis_link_ids", []), cid, aid, "basis_link_ids", issues, require_nonempty=False)
            exclusion_basis = alternative.get("exclusion_basis", "")
            if disposition == "excluded" and (not basis_ids or not norm_text(exclusion_basis)):
                issues.append({"code": "alternative_exclusion_unproven", "entity_id": aid, "message": "excluded alternative needs basis links and a specific exclusion_basis"})
            alternative_rows.append({"alternative_id": alternative.get("alternative_id", aid), "explanation": alternative.get("explanation"), "disposition": disposition, "basis_link_ids": basis_ids, "exclusion_basis": exclusion_basis})
        transfer = chain.get("scope_transfer", {})
        if not isinstance(transfer, dict):
            issues.append({"code": "invalid_scope_transfer", "entity_id": rid, "message": "scope_transfer must be an object"})
            transfer = {}
        transfer_kinds = transfer.get("kinds", [])
        if not isinstance(transfer_kinds, list) or any(kind not in SCOPE_TRANSFERS for kind in transfer_kinds) or ("none" in transfer_kinds and len(transfer_kinds) > 1):
            issues.append({"code": "invalid_scope_transfer", "entity_id": rid, "message": "scope_transfer.kinds must be a valid subset; ['none'] means no transfer"})
            transfer_kinds = []
        transfer_status = transfer.get("status")
        if transfer_status not in {"justified", "unjustified", "pending"}:
            issues.append({"code": "invalid_scope_transfer", "entity_id": rid, "message": "scope_transfer.status must be justified/unjustified/pending"})
        if not norm_text(transfer.get("justification")):
            issues.append({"code": "invalid_scope_transfer", "entity_id": rid, "message": "scope_transfer.justification is required"})
        verdict = chain.get("verdict")
        if verdict not in CHAIN_VERDICTS:
            issues.append({"code": "invalid_chain_verdict", "entity_id": rid, "message": "verdict must be adequate/qualified/unsupported/pending"})
        finding_ids = chain.get("finding_ids", [])
        if not isinstance(finding_ids, list):
            issues.append({"code": "invalid_chain_findings", "entity_id": rid, "message": "finding_ids must be a list"})
            finding_ids = []
        valid_finding_ids = []
        for fid in finding_ids:
            finding = finding_by_id.get(fid)
            if finding is None or cid not in (finding.get("claim_ids") or []) or finding.get("status") != "confirmed":
                issues.append({"code": "invalid_chain_finding", "entity_id": rid, "message": "finding_ids must reference confirmed findings linked to this claim"})
            else:
                valid_finding_ids.append(fid)
        if is_strong(claim):
            if not assumption_rows:
                issues.append({"code": "strong_chain_assumption_missing", "entity_id": rid, "message": "strong claim needs at least one explicit bridge assumption"})
            if not alternative_rows:
                issues.append({"code": "strong_chain_alternative_missing", "entity_id": rid, "message": "strong claim needs at least one alternative explanation"})
            if not transfer_kinds or transfer_kinds == ["none"]:
                issues.append({"code": "strong_chain_transfer_missing", "entity_id": rid, "message": "strong claim must name the scope/strength transfer being tested"})
        unresolved = [row for row in assumption_rows if row.get("status") == "unresolved"]
        open_alternatives = [row for row in alternative_rows if row.get("disposition") in {"open", "pending"}]
        if verdict == "adequate" and (unresolved or open_alternatives or transfer_status != "justified"):
            issues.append({"code": "adequate_chain_has_open_gap", "entity_id": rid, "message": "adequate verdict cannot coexist with unresolved assumptions, open alternatives, or unjustified/pending transfer"})
        if verdict == "unsupported" and not valid_finding_ids:
            issues.append({"code": "unsupported_chain_unreported", "entity_id": rid, "message": "unsupported chain needs a confirmed linked finding"})
        if transfer_status == "unjustified" and not valid_finding_ids:
            issues.append({"code": "unjustified_transfer_unreported", "entity_id": rid, "message": "unjustified scope transfer needs a confirmed linked finding"})
        rows.append({
            "chain_id": rid, "claim_id": cid, "premise_link_ids": premise_ids,
            "bridge_assumptions": assumption_rows, "alternative_explanations": alternative_rows,
            "scope_transfer": {"kinds": transfer_kinds, "status": transfer_status, "justification": transfer.get("justification", "")},
            "verdict": verdict, "finding_ids": valid_finding_ids, "summary": chain.get("summary", ""),
        })
    core_ids = {c.get("claim_id") for c in claims if isinstance(c, dict) and c.get("type") == "author_assertion" and c.get("core") is True}
    for cid in sorted(core_ids - seen_claims):
        issues.append({"code": "core_claim_chain_missing", "entity_id": str(cid), "message": "core author assertion needs a reasoning_chains.json entry"})
    return {"schema_version": "1.1", "rows": rows, "summary": {state: sum(1 for row in rows if row["verdict"] == state) for state in sorted(CHAIN_VERDICTS)}}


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
        linked_edges = [link_by_id[lid] for lid in (finding.get("evidence_link_ids") or []) if lid in link_by_id]
        if not linked_claims and not linked_edges and not (finding.get("promise_ids") or []):
            issues.append({"code": "finding_unanchored", "entity_id": fid, "message": "confirmed finding needs at least one valid claim, evidence link, or promise anchor"})
            downgrade(finding, "finding has no valid claim/evidence/promise anchor")
        if finding.get("type") == "reasoning_gap" and (not linked_claims or not linked_edges):
            issues.append({"code": "reasoning_finding_evidence_missing", "entity_id": fid, "message": "reasoning_gap needs at least one claim and one evidence link"})
            downgrade(finding, "reasoning gap lacks claim/evidence chain")
        if finding.get("type") == "evidence_gap" and linked_claims and not linked_edges:
            issues.append({"code": "reasoning_finding_evidence_missing", "entity_id": fid, "message": "claim-linked evidence_gap needs at least one evidence link"})
            downgrade(finding, "evidence gap lacks an evidence link")
        if linked_claims and linked_edges and any(edge.get("claim_id") not in finding.get("claim_ids", []) for edge in linked_edges):
            issues.append({"code": "finding_link_claim_mismatch", "entity_id": fid, "message": "linked evidence edges must belong to a linked claim"})
            downgrade(finding, "evidence links and claim anchors disagree")
        if finding.get("type") == "cross_section_inconsistency":
            basis_sections = set()
            location = finding.get("location") if isinstance(finding.get("location"), dict) else {}
            finding_block = blocks.get(location.get("block_id"), {})
            if finding_block.get("section"):
                basis_sections.add(finding_block["section"])
            for claim in linked_claims:
                claim_location = claim.get("location") if isinstance(claim.get("location"), dict) else {}
                section = blocks.get(claim_location.get("block_id"), {}).get("section")
                if section:
                    basis_sections.add(section)
            for edge in linked_edges:
                edge_location = edge.get("location") if isinstance(edge.get("location"), dict) else {}
                section = blocks.get(edge_location.get("block_id"), {}).get("section")
                if section:
                    basis_sections.add(section)
            if len(basis_sections) < 2:
                issues.append({"code": "cross_section_basis_missing", "entity_id": fid, "message": "cross_section_inconsistency needs anchors in at least two sections"})
                downgrade(finding, "cross-section inconsistency lacks cross-section anchors")
        if linked_claims and all(c.get("type") in {"cited_view", "hypothesis", "limitation", "control_expectation"} for c in linked_claims) and not (finding.get("promise_ids") or []):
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
        verification_blocks = revision.get("verification_block_ids")
        if not isinstance(verification_blocks, list) or not verification_blocks:
            issues.append({"code": "missing_verification_blocks", "entity_id": fid, "message": "revision.verification_block_ids must list at least one block to recheck"})
        else:
            for block_id in verification_blocks:
                if block_id not in blocks:
                    issues.append({"code": "unknown_verification_block", "entity_id": fid, "message": "unknown revision verification block_id %s" % block_id})
        vague = vague_revision_text(revision.get("action")) or vague_revision_text(revision.get("completion_test"))
        if vague or (not norm_text(revision.get("replacement_text")) and not norm_text(revision.get("required_evidence"))):
            issues.append({"code": "non_actionable_revision", "entity_id": fid, "message": "revision is vague or needs replacement_text or required_evidence"})
            downgrade(finding, "revision is vague or provides no concrete replacement/evidence")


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


def result_value(field, case_id, status, report_path, findings, sources, uncertainty, change_log, graph_path, matrix_path, coverage_path, reasoning_path, meta, coverage):
    known = {
        "case_id": case_id, "status": status, "review_report": str(report_path),
        "findings": findings, "sources": sources, "uncertainty": uncertainty,
        "change_log": change_log, "claim_graph": str(graph_path),
        "promise_matrix": str(matrix_path), "coverage": str(coverage_path),
        "reasoning_audit": str(reasoning_path),
        "summary": meta.get("summary", ""), "review_summary": meta.get("summary", ""),
        "facet_coverage": coverage.get("facets", {}),
        "cross_section_coverage": coverage.get("cross_section", {}),
    }
    return known.get(field, empty_value(field, case_id, report_path))


def md_escape(value):
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def render_report(case_id, synthetic, status, findings, graph, matrix, reasoning, coverage, sources, uncertainty, change_log, issues, blocks, meta):
    title = "# SYNTHETIC / 合成示例：主张—证据审查报告" if synthetic else "# 主张—证据审查报告"
    lines = [title, "", "> 合成示例，非正式结果；所有论文、引文和结论均为虚构。" if synthetic else "> 本报告仅依据已登记并可定位的输入材料。", "",
             "- case_id: `%s`" % case_id, "- status: **%s**" % status,
             "- findings: **%d**（confirmed %d；pending_review %d）" % (len(findings), sum(f.get("status") == "confirmed" for f in findings), sum(f.get("status") == "pending_review" for f in findings)),
             "", "## 审查结论摘要", "", meta.get("summary") or "未提供摘要；不补写结论。", "", "## Findings", ""]
    if not findings:
        lines.extend(["无 finding。图谱缺口不会被自动转化为缺陷。", ""])
    severity_order = {"critical": 0, "major": 1, "minor": 2, "suggestion": 3}
    for finding in sorted(findings, key=lambda f: (severity_order.get(f.get("severity"), 9), str(f.get("finding_id")))):
        lines.extend([
            "### %s — %s / %s / %s" % (finding.get("finding_id"), finding.get("severity"), finding.get("type"), finding.get("status")), "",
            "- facet: `%s`" % finding.get("facet"),
            "- sentence location: %s" % location_label(finding.get("location"), blocks),
            "- verbatim quote: “%s”" % (finding.get("location") or {}).get("quote", ""),
            "- reason: %s" % finding.get("reason", ""),
            "- linked claims: %s" % ", ".join(finding.get("claim_ids") or []) if finding.get("claim_ids") else "- linked claims: none",
            "- linked evidence: %s" % ", ".join(finding.get("evidence_link_ids") or []) if finding.get("evidence_link_ids") else "- linked evidence: none",
            "- linked promises: %s" % ", ".join(finding.get("promise_ids") or []) if finding.get("promise_ids") else "- linked promises: none",
        ])
        rationale = finding.get("severity_rationale") or {}
        lines.append("- severity rationale: conclusion impact=%s; reasoning break=%s; repairability=%s. %s" % (
            rationale.get("conclusion_impact", "?"), rationale.get("reasoning_break", "?"), rationale.get("repairability", "?"), rationale.get("explanation", "")))
        if finding.get("downgrade_reason"):
            lines.append("- downgrade: %s" % finding["downgrade_reason"])
        revision = finding.get("revision") or {}
        lines.extend(["- revision target: “%s”" % revision.get("target_quote", ""), "- action: %s" % revision.get("action", "")])
        lines.append("- verification blocks: %s" % (", ".join(revision.get("verification_block_ids") or []) or "none"))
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
    lines.extend(["", "## 推理链审计", "", "每条核心作者主张都必须有前提链和范围/强度迁移裁决；强主张还必须有桥接假设与替代解释。缺口只有链接到 confirmed finding 才算已报告。", "",
                  "| chain | claim | premises | assumptions | alternatives | transfer | verdict | findings |", "|---|---|---|---|---|---|---|---|"])
    for row in reasoning.get("rows", []):
        assumptions = "; ".join("%s=%s" % (item.get("assumption_id"), item.get("status")) for item in row.get("bridge_assumptions", [])) or "none"
        alternatives = "; ".join("%s=%s" % (item.get("alternative_id"), item.get("disposition")) for item in row.get("alternative_explanations", [])) or "none"
        transfer = row.get("scope_transfer", {})
        lines.append("| %s | %s | %s | %s | %s | %s / %s | %s | %s |" % (
            row.get("chain_id"), row.get("claim_id"), ", ".join(row.get("premise_link_ids") or []),
            md_escape(assumptions), md_escape(alternatives), ", ".join(transfer.get("kinds") or []),
            transfer.get("status"), row.get("verdict"), ", ".join(row.get("finding_ids") or []) or "none"))
    for row in reasoning.get("rows", []):
        lines.extend(["", "### %s — %s" % (row.get("chain_id"), row.get("claim_id")), "", "- summary: %s" % (row.get("summary") or "未提供。")])
        for item in row.get("bridge_assumptions", []):
            lines.append("- assumption %s [%s]: %s；basis=%s" % (item.get("assumption_id"), item.get("status"), item.get("text"), ", ".join(item.get("basis_link_ids") or []) or "none"))
        for item in row.get("alternative_explanations", []):
            lines.append("- alternative %s [%s]: %s；exclusion=%s；basis=%s" % (item.get("alternative_id"), item.get("disposition"), item.get("explanation"), item.get("exclusion_basis") or "not excluded", ", ".join(item.get("basis_link_ids") or []) or "none"))
        transfer = row.get("scope_transfer", {})
        lines.append("- scope/strength transfer [%s]: %s — %s" % (transfer.get("status"), ", ".join(transfer.get("kinds") or []), transfer.get("justification", "")))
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
    chains = load_agent_file(work_dir, "reasoning_chains.json", {"reasoning_chains": []}, issues).get("reasoning_chains", [])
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
    apply_core_evidence_audit(graph, claims, findings, issues)
    validate_grill_findings(claims, findings, issues)
    reasoning = validate_reasoning_chains(chains, claims, links, findings, blocks, issues)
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
    reasoning_path = out_dir / "reasoning_audit.json"
    report_path = out_dir / "review_report.md"
    change_log = ["prepared source blocks and honest partial", "validated claim graph, promise deliveries, finding quotes and revisions", "rendered report and machine-readable matrices"]
    if isinstance(meta.get("change_log"), list):
        change_log.extend(meta["change_log"])
    elif meta.get("change_log") is not None:
        issues.append({"code": "invalid_change_log", "entity_id": "review_meta.json", "message": "change_log must be a list; non-list value not propagated"})
    case_id = manifest.get("case_id", "unknown_case")
    generated_at = args.generated_at or manifest.get("created_at") or utc_now()
    status = "complete" if coverage.get("complete") and not issues else "partial"
    result = {}
    for field in fields:
        value = result_value(field, case_id, status, report_path, findings, manifest.get("sources", []), uncertainty, change_log, graph_path, matrix_path, coverage_path, reasoning_path, meta, coverage)
        result[field] = value
        if value is None:
            null_reasons[field] = "output_contract requested this field, but no typed producer is defined; left null rather than fabricated"
    # Mandatory core fields survive even a malformed custom contract.
    result.update({
        "case_id": case_id, "status": status, "review_report": str(report_path),
        "findings": findings, "sources": manifest.get("sources", []),
        "uncertainty": uncertainty, "change_log": change_log,
        "claim_graph": str(graph_path), "promise_matrix": str(matrix_path),
        "coverage": str(coverage_path), "reasoning_audit": str(reasoning_path),
        "validation": {"errors": issues, "error_count": len(issues)},
        "null_reasons": null_reasons, "generated_at": generated_at,
        "synthetic": bool(manifest.get("synthetic", False)),
    })
    if null_reasons:
        result["status"] = status = "partial"
    graph.update({"case_id": case_id, "synthetic": result["synthetic"], "generated_at": generated_at, "validation_errors": issues})
    matrix.update({"case_id": case_id, "synthetic": result["synthetic"], "generated_at": generated_at})
    coverage.update({"case_id": case_id, "generated_at": generated_at})
    reasoning.update({"case_id": case_id, "synthetic": result["synthetic"], "generated_at": generated_at, "validation_errors": issues})
    write_json(graph_path, graph)
    write_json(matrix_path, matrix)
    write_json(coverage_path, coverage)
    write_json(reasoning_path, reasoning)
    report = render_report(case_id, result["synthetic"], status, findings, graph, matrix, reasoning, coverage, manifest.get("sources", []), uncertainty, change_log, issues, blocks, meta)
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
