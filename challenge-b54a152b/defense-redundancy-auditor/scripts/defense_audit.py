#!/usr/bin/env python3
"""Sentence-level defensive-expression review with explicit human adjudication."""

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

CUES = [
    ("modal_hedge", re.compile(r"可能|或许|也许|一定程度上|潜在地|\b(?:may|might|could|possibly|potentially|seems?|appears?)\b", re.I)),
    ("limitation_label", re.compile(r"局限|不足|缺陷|限制|\b(?:limitations?|shortcomings?|drawbacks?|limited\s+by)\b", re.I)),
    ("unmeasured_or_absence", re.compile(r"未能|无法排除|不能排除|尚不|缺乏|未测量|\b(?:cannot|could\s+not)\s+rule\s+out\b|\black(?:ing)?\s+of\b|\bdid\s+not\s+(?:assess|measure)\b", re.I)),
    ("concession", re.compile(r"尽管|虽然|然而|不过|\b(?:although|however|nevertheless|despite)\b", re.I)),
    ("caution_formula", re.compile(r"谨慎|保守解释|小心解释|\b(?:with\s+(?:great\s+)?caution|cautiously|conservative\s+interpretation)\b", re.I)),
    ("future", re.compile(r"未来|进一步研究|有待研究|\b(?:future\s+(?:studies|research)|further\s+(?:studies|research)|remains?\s+to\s+be)\b", re.I)),
]
ACCEPTED = {"supported_boundary", "negative_result", "accurate_calibration", "future_recommendation", "faithful_or_locked"}
REJECTED = {"redundant_defense", "unsupported_limitation", "unverified_as_defect", "overclaim"}
ALL_CLASSES = ACCEPTED | REJECTED


def load_json(path, default=None):
    if not path:
        return {} if default is None else default
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def sentences(text):
    records = []
    counter = 0
    for paragraph, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        for part in re.split(r"(?<=[。！？!?])|(?<=[.])\s+", line):
            sentence = part.strip()
            if not sentence:
                continue
            counter += 1
            matches = []
            for category, pattern in CUES:
                terms = pattern.findall(sentence)
                if terms:
                    matches.append({"category": category, "terms": terms})
            if matches:
                records.append({
                    "sentence_id": f"S{counter:03d}",
                    "paragraph": paragraph,
                    "text": sentence,
                    "cues": matches,
                })
    return records


def mixed_count(text):
    return len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:\.\d+)?|[\u3400-\u9fff]", text))


def main():
    parser = argparse.ArgumentParser(description="Audit candidate defensive sentences without automatic deletion")
    parser.add_argument("--case", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--resolutions", help="Human decisions keyed by sentence_id")
    parser.add_argument("--values", required=True, help="Values for every actual output_contract field")
    parser.add_argument("--output", required=True)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    try:
        case = load_json(args.case)
        values = load_json(args.values)
        resolutions = load_json(args.resolutions)
        text = Path(args.draft).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2

    errors = []
    if not isinstance(resolutions, dict):
        errors.append("Resolutions must be a JSON object keyed by sentence_id")
        resolutions = {}
    if not isinstance(values, dict):
        errors.append("Contract values must be a JSON object")
        values = {}
    candidates = sentences(text)
    reviewed = []
    roots = {}
    for candidate in candidates:
        sentence_id = candidate["sentence_id"]
        decision = resolutions.get(sentence_id)
        row = dict(candidate)
        if not isinstance(decision, dict):
            errors.append(f"{sentence_id}: cue-bearing sentence has no human resolution")
            row["decision"] = "unresolved"
            reviewed.append(row)
            continue
        category = decision.get("class")
        row["decision"] = category or "missing_class"
        row["evidence"] = decision.get("evidence", "")
        row["rationale"] = decision.get("rationale", "")
        if category not in ALL_CLASSES:
            errors.append(f"{sentence_id}: unknown resolution class {category!r}")
        elif category in REJECTED:
            errors.append(f"{sentence_id}: unresolved {category} remains in the submitted draft")
        elif category in {"supported_boundary", "negative_result", "accurate_calibration"}:
            if not str(decision.get("evidence", "")).strip() or not str(decision.get("rationale", "")).strip():
                errors.append(f"{sentence_id}: accepted scientific wording needs evidence and rationale")
        elif category == "future_recommendation":
            if decision.get("authorized") is not True:
                errors.append(f"{sentence_id}: future recommendation lacks explicit scope authorization")
        elif category == "faithful_or_locked" and not str(decision.get("rationale", "")).strip():
            errors.append(f"{sentence_id}: faithful/locked retention needs a rationale")
        root = str(decision.get("root_cause", "")).strip()
        if root and category in ACCEPTED:
            roots.setdefault(root, []).append(sentence_id)
        row["root_cause"] = root
        reviewed.append(row)

    duplicates = {root: ids for root, ids in roots.items() if len(ids) > 1}
    warnings = ["Possible repeated root cause; verify that distinct conditions or endpoints justify each sentence: "
                + root + " -> " + ", ".join(ids) for root, ids in duplicates.items()]
    known_ids = {candidate["sentence_id"] for candidate in candidates}
    for sentence_id in sorted(set(resolutions) - known_ids):
        warnings.append(f"Resolution {sentence_id} has no cue-bearing sentence in this draft")

    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        errors.append("output_contract is not an object")
        contract = {}
    result = {}
    for field in contract:
        value = case.get("case_id") if field == "case_id" else values.get(field)
        if value is None or value == "":
            errors.append(f"Contract field {field!r} has no supplied value")
        result[field] = value
    result["case_id"] = case.get("case_id")
    result["status"] = "complete" if not errors else "partial"
    result["uncertainty"] = errors
    result["audit"] = {
        "method": "Lexical candidate generation plus explicit human source-based adjudication; not a negation-count score",
        "candidate_sentences": len(candidates),
        "accepted_sentences": sum(row.get("decision") in ACCEPTED for row in reviewed),
        "unresolved_or_rejected": sum(row.get("decision") not in ACCEPTED for row in reviewed),
        "duplicate_root_warnings": duplicates,
        "mixed_word_character_count": mixed_count(text),
        "semantic_limit": "Non-cue sentences can still contain overclaims; a full manual evidence readback remains mandatory."
    }
    result["reproducibility"] = {
        "case_sha256": hashlib.sha256(Path(args.case).read_bytes()).hexdigest(),
        "draft_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "resolutions_sha256": hashlib.sha256(Path(args.resolutions).read_bytes()).hexdigest() if args.resolutions else None,
        "script": "defense_audit.py",
    }

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.draft, output / "discussion.md")
    report = [
        "# Defensive-expression adjudication report",
        "",
        "Candidates are generated by bilingual lexical cues. A cue is not an error; only the recorded source-based decision determines retention or revision.",
        "",
        f"Status: **{result['status']}**; candidates: {len(candidates)}; accepted: {result['audit']['accepted_sentences']}.",
        "",
        "| Sentence | Paragraph | Decision | Cue categories | Text | Evidence / rationale |",
        "|---|---:|---|---|---|---|",
    ]
    for row in reviewed:
        categories = ", ".join(cue["category"] for cue in row["cues"])
        evidence = (str(row.get("evidence", "")) + " " + str(row.get("rationale", ""))).strip()
        cells = [row["sentence_id"], str(row["paragraph"]), str(row["decision"]), categories, row["text"], evidence]
        report.append("| " + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in cells) + " |")
    report.extend(["", "## Errors", ""] + [f"- {error}" for error in errors])
    report.extend(["", "## Warnings", ""] + [f"- {warning}" for warning in warnings])
    (output / "defense_audit.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    atomic_json(output / "defense_audit.json", {"candidates": reviewed, "errors": errors, "warnings": warnings})
    atomic_json(output / "result.json", result)
    print(json.dumps({"status": result["status"], "candidates": len(candidates), "errors": errors}, ensure_ascii=False))
    if args.strict and errors:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
