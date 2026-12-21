#!/usr/bin/env python3
"""Audit a fidelity-rewrite result without claiming to prove semantic equivalence."""
import argparse
import collections
import copy
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

ID_RE = re.compile(r"(?<![A-Za-z0-9])E\d{2}(?!\d)", re.I)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?%?")
CITATION_RES = [
    re.compile(r"\[(?:\d+[\d\s,;–—-]*)\]"),
    re.compile(r"\([^()\n]{0,120}?(?:19|20)\d{2}[a-z]?[^()\n]{0,50}?\)"),
    re.compile(r"（[^（）\n]{0,120}?(?:19|20)\d{2}[a-z]?[^（）\n]{0,50}?）"),
]
CHECKLIST_FIELDS = [
    "editor_goal", "facts", "research_status", "numbers_units", "comparisons",
    "citation_attribution", "evidence_relation", "claim_strength", "scope_conditions",
    "locked_text", "changes", "residual_risks", "status",
]
STATUSES = {"success", "partial", "failed", "unable_to_determine"}
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


def unique(tokens):
    return sorted(set(tokens))


def numbers(text):
    normalized = re.sub(r"(?<=\d)\s+%", "%", ID_RE.sub("", text))
    return unique(NUMBER_RE.findall(normalized))


def normalize_citation(token):
    if token.startswith("["):
        return token
    inner = token[1:-1].strip()
    years = re.findall(r"(?:19|20)\d{2}[a-z]?", inner)
    first_author = re.split(r"[,，;；]", inner, maxsplit=1)[0].strip()
    first_author = re.sub(r"(?:19|20)\d{2}[a-z]?", "", first_author).strip(" ,，")
    return f"{first_author}|{','.join(years)}" if years else token


def citations(text):
    found = []
    for pattern in CITATION_RES:
        found.extend(normalize_citation(match.group(0)) for match in pattern.finditer(text))
    return unique(found)


def locked_for(case, target_id):
    locked = case.get("locked_strings", {})
    if isinstance(locked, list):
        return locked
    if isinstance(locked, dict):
        values = locked.get("*", []) + locked.get(target_id, [])
        return values
    return []


def counter_diff(required, actual):
    left = collections.Counter(required)
    left.subtract(collections.Counter(actual))
    return sorted(token for token, count in left.items() if count > 0 for _ in range(count))


def paragraph_text(paragraph):
    parts = []
    for node in paragraph.iter():
        if node.tag == f"{{{W}}}t":
            parts.append(node.text or "")
        elif node.tag == f"{{{W}}}tab":
            parts.append("\t")
        elif node.tag in {f"{{{W}}}br", f"{{{W}}}cr"}:
            parts.append("\n")
    return "".join(parts)


def canonical_paragraph(paragraph):
    return ET.canonicalize(xml_data=ET.tostring(paragraph, encoding="unicode"), strip_text=False)


def check_docx_replacement(docx_path, case, rewrites):
    result = {
        "source_file": Path(docx_path).name,
        "scope": "In-memory replacement readback and non-target canonical XML comparison; no revised DOCX is written.",
    }
    try:
        raw = Path(docx_path).read_bytes()
        source_hash = hashlib.sha256(raw).hexdigest()
        result["source_sha256_matches"] = source_hash == case.get("source", {}).get("sha256")
        if not result["source_sha256_matches"]:
            raise ValueError("DOCX SHA-256 does not match intake case")
        with zipfile.ZipFile(docx_path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
        paragraphs = root.findall(".//w:body//w:p", NS)
        replacements = {item.get("target_id"): item.get("replacement", "") for item in rewrites if isinstance(item, dict)}
        targets = case.get("targets", [])
        target_indices = {item["paragraph_index"] for item in targets}
        before = {index: canonical_paragraph(paragraph) for index, paragraph in enumerate(paragraphs) if index not in target_indices}
        target_records = []
        for target in targets:
            target_id = target["target_id"]
            index = target["paragraph_index"]
            paragraph = paragraphs[index]
            original_match = paragraph_text(paragraph) == target["original"]
            text_nodes = list(paragraph.iter(f"{{{W}}}t"))
            if not text_nodes:
                raise ValueError(f"{target_id} has no text node")
            replacement = replacements.get(target_id, "")
            text_nodes[0].text = replacement
            text_nodes[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            for node in text_nodes[1:]:
                node.text = ""
            readback = paragraph_text(paragraph)
            target_records.append({
                "target_id": target_id,
                "paragraph_index": index,
                "original_match": original_match,
                "replacement_readback_matches": readback == replacement,
            })
        non_target_records = [
            {"paragraph_index": index, "canonical_xml_unchanged": canonical_paragraph(paragraphs[index]) == canonical}
            for index, canonical in before.items()
        ]
        result["targets"] = target_records
        result["non_target_paragraphs"] = non_target_records
        result["target_originals_match"] = all(item["original_match"] for item in target_records)
        result["all_target_replacements_readback_match"] = len(target_records) == len(targets) and all(item["replacement_readback_matches"] for item in target_records)
        result["all_non_target_paragraphs_canonical_xml_unchanged"] = all(item["canonical_xml_unchanged"] for item in non_target_records)
        result["status"] = "pass" if all([
            result["source_sha256_matches"], result["target_originals_match"],
            result["all_target_replacements_readback_match"],
            result["all_non_target_paragraphs_canonical_xml_unchanged"],
        ]) else "review_required"
    except (OSError, KeyError, IndexError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
        result["status"] = "review_required"
        result["error"] = str(exc)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--docx", help="optional source DOCX for in-memory replacement and non-target scope audit")
    args = parser.parse_args()
    with open(args.case, encoding="utf-8") as handle:
        case = json.load(handle)
    with open(args.draft, encoding="utf-8") as handle:
        draft = json.load(handle)
    findings = []
    required_outer = ["case_id", "result", "evidence", "status", "uncertainties"]
    for field in required_outer:
        if field not in draft:
            findings.append({"type": "missing_outer_field", "field": field})
    if findings:
        raise ValueError("draft lacks required outer fields: " + ", ".join(item["field"] for item in findings))
    if draft["case_id"] != case["case_id"]:
        findings.append({"type": "case_id_mismatch", "expected": case["case_id"], "actual": draft["case_id"]})
    if not isinstance(draft["result"], dict) or not isinstance(draft["result"].get("rewrites"), list):
        raise ValueError("result.rewrites must be an array")
    if not isinstance(draft["evidence"], list) or not isinstance(draft["uncertainties"], list):
        raise ValueError("evidence and uncertainties must be arrays")
    if draft["status"] not in STATUSES:
        findings.append({"type": "invalid_status", "actual": draft["status"]})
    expected = [item["target_id"] for item in case.get("targets", [])]
    expected_set = set(expected)
    rewrites = draft["result"]["rewrites"]
    actual = [item.get("target_id") for item in rewrites if isinstance(item, dict)]
    actual_set = set(actual)
    for target_id in sorted(expected_set - actual_set):
        findings.append({"type": "missing_target", "target_id": target_id})
    for target_id in sorted(actual_set - expected_set):
        findings.append({"type": "out_of_scope_target", "target_id": target_id})
    for target_id, count in collections.Counter(actual).items():
        if count > 1:
            findings.append({"type": "duplicate_target", "target_id": target_id, "count": count})
    originals = {item["target_id"]: item["original"] for item in case.get("targets", [])}
    allow_unchanged = set(case.get("allow_unchanged", []))
    per_target = []
    for rewrite in rewrites:
        if not isinstance(rewrite, dict):
            findings.append({"type": "rewrite_not_object"})
            continue
        target_id = rewrite.get("target_id")
        replacement = rewrite.get("replacement", "")
        checklist = rewrite.get("fidelity_checklist")
        local = []
        if target_id not in expected_set:
            continue
        if not isinstance(replacement, str) or not replacement.strip():
            local.append({"type": "empty_replacement"})
            replacement = ""
        original = originals[target_id]
        if replacement == original and target_id not in allow_unchanged:
            local.append({"type": "unchanged_without_authorization"})
        missing_numbers = counter_diff(numbers(original), numbers(replacement))
        added_numbers = counter_diff(numbers(replacement), numbers(original))
        missing_citations = counter_diff(citations(original), citations(replacement))
        added_citations = counter_diff(citations(replacement), citations(original))
        missing_locked = [value for value in locked_for(case, target_id) if value not in replacement]
        for token in missing_numbers:
            local.append({"type": "missing_number", "value": token})
        for token in added_numbers:
            local.append({"type": "added_number", "value": token})
        for token in missing_citations:
            local.append({"type": "missing_citation", "value": token})
        for token in added_citations:
            local.append({"type": "added_citation", "value": token})
        for value in missing_locked:
            local.append({"type": "missing_locked_string", "value": value})
        missing_checklist = []
        if not isinstance(checklist, dict):
            missing_checklist = CHECKLIST_FIELDS
        else:
            missing_checklist = [field for field in CHECKLIST_FIELDS if field not in checklist]
        for field in missing_checklist:
            local.append({"type": "missing_checklist_field", "field": field})
        target_report = {
            "target_id": target_id,
            "original_numbers": numbers(original),
            "replacement_numbers": numbers(replacement),
            "original_citations": citations(original),
            "replacement_citations": citations(replacement),
            "missing_locked_strings": missing_locked,
            "checklist_fields_present": not missing_checklist,
            "findings": local,
            "deterministic_status": "pass" if not local else "review_required",
            "semantic_fidelity": "not_determined_by_this_script",
        }
        per_target.append(target_report)
        findings.extend(dict(item, target_id=target_id) for item in local)
    replacement_audit = check_docx_replacement(args.docx, case, rewrites) if args.docx else None
    if replacement_audit and replacement_audit["status"] != "pass":
        findings.append({"type": "docx_replacement_audit_failed", "error": replacement_audit.get("error", "one or more replacement/scope checks failed")})
    report = {
        "case_id": case["case_id"],
        "scope": "Deterministic surface and delivery checks only; semantic equivalence requires proposition-level review.",
        "expected_targets": expected,
        "actual_targets": actual,
        "target_count": {"expected": len(expected), "actual": len(rewrites)},
        "per_target": per_target,
        "replacement_audit": replacement_audit,
        "findings": findings,
        "status": "pass" if not findings else "review_required",
    }
    final = copy.deepcopy(draft)
    if findings:
        final["status"] = "partial"
        note = f"Deterministic audit has {len(findings)} unresolved finding(s); see audit report."
        if note not in final["uncertainties"]:
            final["uncertainties"].append(note)
    final["evidence"].append({"type": "deterministic_audit", "report": Path(args.report).name, "finding_count": len(findings)})
    reports_by_id = {item["target_id"]: item for item in per_target}
    for rewrite in final["result"]["rewrites"]:
        if isinstance(rewrite, dict) and rewrite.get("target_id") in reports_by_id:
            target_report = reports_by_id[rewrite["target_id"]]
            rewrite["deterministic_check"] = {
                "status": target_report["deterministic_status"],
                "semantic_fidelity": target_report["semantic_fidelity"],
            }
    output = Path(args.output)
    report_path = Path(args.report)
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(final, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "report": str(report_path), "findings": len(findings), "status": final["status"]}, ensure_ascii=False))
    return 0 if not findings else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
