#!/usr/bin/env python3
"""Locate and replace numbered, yellow-highlighted DOCX paragraphs.

Standard library only. The deterministic audits in this file do not establish
semantic fidelity; the draft's fidelity_checklist remains a human/model claim.
"""

import argparse
import copy
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
W = "{%s}" % W_NS
ID_RE = re.compile(r"(?<![A-Za-z0-9])E\d{2,}(?![A-Za-z0-9])")
OUTER_FIELDS = {"case_id", "result", "evidence", "status", "uncertainties"}
ALLOWED_STATUSES = {"success", "partial", "failed", "unable_to_determine"}
UNSUPPORTED_TAGS = {
    "fldChar": "complex field",
    "instrText": "complex field",
    "fldSimple": "complex field",
    "ins": "tracked insertion",
    "del": "tracked deletion",
    "moveFrom": "tracked move",
    "moveTo": "tracked move",
    "sdt": "content control/possibly locked segment",
    "lock": "locked segment",
    "permStart": "permission range",
    "permEnd": "permission range",
    "tab": "inline tab/non-text content",
    "br": "inline break/non-text content",
    "cr": "inline break/non-text content",
    "noBreakHyphen": "inline non-text content",
    "sym": "inline symbol/non-text content",
    "drawing": "inline drawing/non-text content",
    "object": "inline object/non-text content",
    "pict": "inline picture/non-text content",
}


class RewriteError(Exception):
    """A conservative, reportable processing failure."""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def paragraph_text(paragraph):
    """Read visible text nodes without modifying field codes or other XML."""
    pieces = []
    for node in paragraph.iter():
        if node.tag == W + "t":
            pieces.append(node.text or "")
        elif node.tag == W + "tab":
            pieces.append("\t")
        elif node.tag in {W + "br", W + "cr"}:
            pieces.append("\n")
    return "".join(pieces)


def run_text(run):
    return "".join(node.text or "" for node in run.iter(W + "t"))


def is_yellow_run(run):
    rpr = run.find(W + "rPr")
    if rpr is None:
        return False
    for highlight in rpr.findall(W + "highlight"):
        if highlight.get(W + "val", "").strip().lower() == "yellow":
            return True
    return False


def target_features(paragraph, parent_map):
    features = []
    ancestor = parent_map.get(paragraph)
    while ancestor is not None:
        if ancestor.tag == W + "p":
            features.append("nested paragraph/text box")
            break
        local = ancestor.tag.rsplit("}", 1)[-1]
        if local in UNSUPPORTED_TAGS:
            features.append(UNSUPPORTED_TAGS[local])
        ancestor = parent_map.get(ancestor)
    if any(child.tag == W + "p" for child in paragraph.iter() if child is not paragraph):
        features.append("paragraph containing nested paragraph")
    for node in paragraph.iter():
        local = node.tag.rsplit("}", 1)[-1]
        if local in UNSUPPORTED_TAGS:
            features.append(UNSUPPORTED_TAGS[local])
    if not list(paragraph.iter(W + "t")):
        features.append("no w:t node")
    return sorted(set(features))


def inspect_document_xml(document_xml, input_sha256=None):
    try:
        root = ET.fromstring(document_xml)
    except ET.ParseError as exc:
        raise RewriteError("word/document.xml is not well-formed: %s" % exc) from exc
    paragraphs = list(root.iter(W + "p"))
    parent_map = {child: parent for parent in root.iter() for child in parent}
    targets = []
    diagnostics = {
        "numbered_not_yellow": [],
        "yellow_not_numbered": [],
        "duplicate_target_ids": [],
    }
    seen = {}
    for index, paragraph in enumerate(paragraphs):
        text = paragraph_text(paragraph)
        ids = ID_RE.findall(text)
        yellow_runs = [run for run in paragraph.iter(W + "r") if is_yellow_run(run)]
        if ids and not yellow_runs:
            diagnostics["numbered_not_yellow"].append(
                {"paragraph_index": index, "ids": sorted(set(ids))}
            )
        if yellow_runs and not ids:
            diagnostics["yellow_not_numbered"].append({"paragraph_index": index})
        if not ids or not yellow_runs:
            continue
        unique_ids = sorted(set(ids))
        if len(unique_ids) != 1:
            raise RewriteError(
                "paragraph %d must contain exactly one unique E-number; found %s"
                % (index, unique_ids)
            )
        target_id = unique_ids[0]
        if target_id in seen:
            diagnostics["duplicate_target_ids"].append(
                {"target_id": target_id, "paragraph_indices": [seen[target_id], index]}
            )
        seen[target_id] = index
        features = target_features(paragraph, parent_map)
        targets.append(
            {
                "target_id": target_id,
                "paragraph_index": index,
                "original_text": text,
                "highlighted_text": "".join(run_text(run) for run in yellow_runs),
                "yellow_run_count": len(yellow_runs),
                "supported": not features,
                "unsupported_features": features,
            }
        )
    if diagnostics["duplicate_target_ids"]:
        raise RewriteError("duplicate target IDs: %s" % diagnostics["duplicate_target_ids"])
    extraction = {
        "schema_version": "1.0",
        "document_part": "word/document.xml",
        "paragraph_index_base": 0,
        "paragraph_count": len(paragraphs),
        "target_count": len(targets),
        "target_rule": "paragraph contains a unique E followed by at least two digits and at least one run with w:highlight w:val=yellow",
        "targets": targets,
        "non_target_diagnostics": diagnostics,
    }
    if input_sha256 is not None:
        extraction["input_sha256"] = input_sha256
    return extraction, root


def read_document_part(docx_path):
    docx_path = Path(docx_path)
    try:
        raw = docx_path.read_bytes()
    except OSError as exc:
        raise RewriteError("cannot read input DOCX: %s" % exc) from exc
    try:
        with zipfile.ZipFile(docx_path, "r") as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise RewriteError("duplicate ZIP entry names are not supported")
            document_xml = archive.read("word/document.xml")
            settings_xml = (
                archive.read("word/settings.xml") if "word/settings.xml" in names else None
            )
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise RewriteError("cannot read word/document.xml: %s" % exc) from exc
    extraction, root = inspect_document_xml(document_xml, sha256_bytes(raw))
    extraction["document_unsupported_features"] = []
    if settings_xml is not None:
        try:
            settings_root = ET.fromstring(settings_xml)
        except ET.ParseError as exc:
            raise RewriteError("word/settings.xml is not well-formed: %s" % exc) from exc
        if any(True for _ in settings_root.iter(W + "documentProtection")):
            extraction["document_unsupported_features"].append(
                "document protection/locked document"
            )
    return raw, document_xml, extraction, root


def validate_draft(draft, expected_targets):
    if not isinstance(draft, dict) or set(draft) != OUTER_FIELDS:
        raise RewriteError("draft outer fields must be exactly case_id,result,evidence,status,uncertainties")
    if not isinstance(draft["case_id"], str) or not draft["case_id"].strip():
        raise RewriteError("case_id must be a non-empty string")
    if not isinstance(draft["result"], dict) or not isinstance(draft["evidence"], dict):
        raise RewriteError("result and evidence must be objects")
    if draft["status"] not in ALLOWED_STATUSES:
        raise RewriteError("invalid draft status")
    if not isinstance(draft["uncertainties"], list):
        raise RewriteError("uncertainties must be an array")
    rewrites = draft["result"].get("rewrites")
    if not isinstance(rewrites, list):
        raise RewriteError("result.rewrites must be an array")
    seen = set()
    normalized = {}
    for position, rewrite in enumerate(rewrites):
        if not isinstance(rewrite, dict):
            raise RewriteError("rewrite %d is not an object" % position)
        missing = {"target_id", "replacement", "fidelity_checklist"} - set(rewrite)
        if missing:
            raise RewriteError("rewrite %d lacks %s" % (position, sorted(missing)))
        target_id = rewrite["target_id"]
        replacement = rewrite["replacement"]
        checklist = rewrite["fidelity_checklist"]
        if not isinstance(target_id, str) or not ID_RE.fullmatch(target_id):
            raise RewriteError("rewrite %d has invalid target_id" % position)
        if target_id in seen:
            raise RewriteError("duplicate rewrite target_id: %s" % target_id)
        if not isinstance(replacement, str) or not replacement.strip():
            raise RewriteError("replacement for %s must be non-empty text" % target_id)
        if not isinstance(checklist, dict) or not checklist:
            raise RewriteError("fidelity_checklist for %s must be a non-empty object" % target_id)
        seen.add(target_id)
        normalized[target_id] = replacement
    expected = {target["target_id"] for target in expected_targets}
    missing = sorted(expected - seen)
    extra = sorted(seen - expected)
    if missing or extra:
        raise RewriteError("target set mismatch; missing=%s extra=%s" % (missing, extra))
    unsupported = [target for target in expected_targets if not target["supported"]]
    if unsupported:
        raise RewriteError(
            "unsupported target paragraphs: %s"
            % [{item["target_id"]: item["unsupported_features"]} for item in unsupported]
        )
    claimed_sha = draft["evidence"].get("input_sha256")
    return normalized


def replace_targets(document_xml, root, extraction, replacements):
    paragraphs = list(root.iter(W + "p"))
    by_index = {target["paragraph_index"]: target for target in extraction["targets"]}
    for index, target in by_index.items():
        text_nodes = list(paragraphs[index].iter(W + "t"))
        if not text_nodes:
            raise RewriteError("target %s has no w:t" % target["target_id"])
        text_nodes[0].text = replacements[target["target_id"]]
        text_nodes[0].set("{%s}space" % XML_NS, "preserve")
        for node in text_nodes[1:]:
            node.text = ""
    ET.register_namespace("w", W_NS)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def write_revised_package(input_path, output_path, revised_document_xml):
    try:
        with zipfile.ZipFile(input_path, "r") as source, zipfile.ZipFile(output_path, "w") as dest:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "word/document.xml":
                    data = revised_document_xml
                dest.writestr(copy.copy(info), data)
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise RewriteError("cannot write revised DOCX: %s" % exc) from exc


def canonical_paragraph(paragraph):
    """C14N via stdlib; compared after both sides undergo XML parsing."""
    serialized = ET.tostring(paragraph, encoding="unicode")
    return ET.canonicalize(xml_data=serialized, strip_text=False, rewrite_prefixes=False)


def build_audit(input_path, revised_path, draft):
    original_raw, original_xml, extraction, original_root = read_document_part(input_path)
    if extraction["document_unsupported_features"]:
        raise RewriteError(
            "unsupported document features: %s" % extraction["document_unsupported_features"]
        )
    replacements = validate_draft(draft, extraction["targets"])
    try:
        revised_raw = Path(revised_path).read_bytes()
        with zipfile.ZipFile(revised_path, "r") as revised_archive:
            revised_xml = revised_archive.read("word/document.xml")
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise RewriteError("cannot read revised DOCX for audit: %s" % exc) from exc
    revised_root = ET.fromstring(revised_xml)
    original_paragraphs = list(original_root.iter(W + "p"))
    revised_paragraphs = list(revised_root.iter(W + "p"))
    target_indices = {target["paragraph_index"] for target in extraction["targets"]}
    non_target_results = []
    if len(original_paragraphs) == len(revised_paragraphs):
        for index, (before, after) in enumerate(zip(original_paragraphs, revised_paragraphs)):
            if index in target_indices:
                continue
            unchanged = canonical_paragraph(before) == canonical_paragraph(after)
            non_target_results.append({"paragraph_index": index, "canonical_xml_unchanged": unchanged})
    target_results = []
    if len(original_paragraphs) == len(revised_paragraphs):
        for target in extraction["targets"]:
            index = target["paragraph_index"]
            readback = "".join(
                node.text or "" for node in revised_paragraphs[index].iter(W + "t")
            )
            target_results.append(
                {
                    "target_id": target["target_id"],
                    "paragraph_index": index,
                    "expected_replacement": replacements[target["target_id"]],
                    "readback_text": readback,
                    "replacement_readback_matches": readback == replacements[target["target_id"]],
                }
            )
    package_entries = []
    with zipfile.ZipFile(input_path, "r") as before, zipfile.ZipFile(revised_path, "r") as after:
        before_names = before.namelist()
        after_names = after.namelist()
        same_entry_list = before_names == after_names
        if same_entry_list:
            for name in before_names:
                if name == "word/document.xml":
                    continue
                before_bytes = before.read(name)
                after_bytes = after.read(name)
                package_entries.append(
                    {
                        "entry": name,
                        "sha256_before": sha256_bytes(before_bytes),
                        "sha256_after": sha256_bytes(after_bytes),
                        "bytes_unchanged": before_bytes == after_bytes,
                    }
                )
        else:
            same_entry_list = False
    checks = {
        "target_set_exact": True,
        "paragraph_count_unchanged": len(original_paragraphs) == len(revised_paragraphs),
        "all_non_target_paragraphs_canonical_xml_unchanged": all(
            item["canonical_xml_unchanged"] for item in non_target_results
        ),
        "package_entry_list_unchanged": same_entry_list,
        "all_entries_except_document_xml_bytes_unchanged": same_entry_list
        and all(item["bytes_unchanged"] for item in package_entries),
        "all_target_replacements_readback_match": len(target_results) == len(extraction["targets"])
        and all(item["replacement_readback_matches"] for item in target_results),
    }
    success = all(checks.values())
    return {
        "schema_version": "1.0",
        "status": "success" if success else "partial",
        "case_id": draft.get("case_id", "unknown"),
        "input_docx": Path(input_path).name,
        "revised_docx": Path(revised_path).name,
        "input_sha256": sha256_bytes(original_raw),
        "revised_sha256": sha256_bytes(revised_raw),
        "checks": checks,
        "targets": target_results,
        "non_target_paragraphs": non_target_results,
        "package_entries_except_document_xml": package_entries,
        "scope_note": "These checks prove deterministic XML/package/text invariance only; they do not prove semantic fidelity.",
        "errors": [] if success else ["one or more deterministic audit checks failed"],
    }


def partial_result(case_id, draft, input_path, errors):
    evidence = {}
    result = {"rewrites": []}
    uncertainties = []
    if isinstance(draft, dict):
        if isinstance(draft.get("evidence"), dict):
            evidence = copy.deepcopy(draft["evidence"])
        if isinstance(draft.get("result"), dict):
            result = copy.deepcopy(draft["result"])
        if isinstance(draft.get("uncertainties"), list):
            uncertainties = copy.deepcopy(draft["uncertainties"])
    try:
        evidence["input_sha256"] = sha256_bytes(Path(input_path).read_bytes())
    except OSError:
        evidence["input_sha256"] = None
    evidence["processing_errors"] = errors
    uncertainties.append("Processing did not complete; no semantic or invariance success is claimed.")
    return {
        "case_id": case_id,
        "result": result,
        "evidence": evidence,
        "status": "partial",
        "uncertainties": uncertainties,
    }


def command_extract(args):
    try:
        _, _, extraction, _ = read_document_part(args.input_docx)
        write_json(args.output, extraction)
    except (RewriteError, OSError) as exc:
        write_json(args.output, {"status": "failed", "errors": [str(exc)], "targets": []})
        print(str(exc), file=sys.stderr)
        return 2
    return 0


def command_apply(args):
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "result.json"
    audit_path = output_dir / "roundtrip_audit.json"
    revised_path = output_dir / "revised.docx"
    draft = None
    case_id = "unknown"
    try:
        original_raw, original_xml, extraction, root = read_document_part(args.input_docx)
        if extraction["document_unsupported_features"]:
            raise RewriteError(
                "unsupported document features: %s" % extraction["document_unsupported_features"]
            )
        draft = read_json(args.draft_result)
        case_id = draft.get("case_id", "unknown") if isinstance(draft, dict) else "unknown"
        replacements = validate_draft(draft, extraction["targets"])
        claimed_sha = draft["evidence"].get("input_sha256")
        actual_sha = sha256_bytes(original_raw)
        if claimed_sha is not None and claimed_sha != actual_sha:
            raise RewriteError("draft evidence input_sha256 does not match input DOCX")
        revised_xml = replace_targets(original_xml, root, extraction, replacements)
        write_revised_package(args.input_docx, revised_path, revised_xml)
        audit = build_audit(args.input_docx, revised_path, draft)
        write_json(audit_path, audit)
        if audit["status"] != "success":
            raise RewriteError("roundtrip audit failed")
        final = copy.deepcopy(draft)
        final["evidence"]["input_sha256"] = actual_sha
        final["evidence"]["extracted_targets"] = extraction["targets"]
        final["evidence"]["roundtrip_audit"] = "roundtrip_audit.json"
        final["evidence"]["revised_docx"] = "revised.docx"
        final["evidence"]["deterministic_audit_scope"] = (
            "XML/package/text readback checks only; semantic fidelity requires separate review."
        )
        final["status"] = "success"
        write_json(result_path, final)
        return 0
    except (RewriteError, OSError, ValueError, TypeError, ET.ParseError, json.JSONDecodeError) as exc:
        errors = [str(exc)]
        final = partial_result(case_id, draft, args.input_docx, errors)
        write_json(result_path, final)
        if not audit_path.exists():
            write_json(
                audit_path,
                {
                    "schema_version": "1.0",
                    "status": "partial",
                    "case_id": case_id,
                    "input_docx": Path(args.input_docx).name,
                    "revised_docx": None,
                    "input_sha256": final["evidence"].get("input_sha256"),
                    "revised_sha256": None,
                    "checks": {},
                    "errors": errors,
                    "scope_note": "No completed audit; no invariance or semantic fidelity is claimed.",
                },
            )
        print(str(exc), file=sys.stderr)
        return 2


def command_audit(args):
    draft = None
    case_id = "unknown"
    try:
        draft = read_json(args.draft_result)
        if isinstance(draft, dict):
            case_id = draft.get("case_id", "unknown")
        audit = build_audit(args.input_docx, args.revised_docx, draft)
        write_json(args.output, audit)
        if audit["status"] != "success":
            return 2
        return 0
    except (RewriteError, OSError, ValueError, TypeError, ET.ParseError, json.JSONDecodeError) as exc:
        write_json(
            args.output,
            {
                "schema_version": "1.0",
                "status": "partial",
                "case_id": case_id,
                "checks": {},
                "errors": [str(exc)],
                "scope_note": "No completed audit; no invariance or semantic fidelity is claimed.",
            },
        )
        print(str(exc), file=sys.stderr)
        return 2


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    extract = sub.add_parser("extract", help="extract target paragraphs")
    extract.add_argument("--input-docx", required=True)
    extract.add_argument("--output", required=True)
    extract.set_defaults(func=command_extract)
    apply = sub.add_parser("apply", help="apply a complete draft result and audit")
    apply.add_argument("--input-docx", required=True)
    apply.add_argument("--draft-result", required=True)
    apply.add_argument("--output-dir", required=True)
    apply.set_defaults(func=command_apply)
    audit = sub.add_parser("audit", help="independently rerun the roundtrip audit")
    audit.add_argument("--input-docx", required=True)
    audit.add_argument("--revised-docx", required=True)
    audit.add_argument("--draft-result", required=True)
    audit.add_argument("--output", required=True)
    audit.set_defaults(func=command_audit)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
