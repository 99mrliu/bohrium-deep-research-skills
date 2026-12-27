#!/usr/bin/env python3
"""Fail closed on unresolved evidence, numeric drift, invalid crops and notes echo."""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from storyboard import validate_storyboard

NUMBER = re.compile(r"(?<![\w])[-+±]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s*(?:%|ppm|ms|s|min|h|Hz|kHz|MHz|GHz|eV|keV|MeV|GeV|K|°C|nm|µm|μm|mm|cm|m|km|ng|µg|μg|mg|g|kg|mM|M|Pa|kPa|MPa|GPa))?", re.I)
ROLES = {"title", "question", "context", "method", "result", "limitation", "conclusion", "backup"}


def normalized(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = text.translate(str.maketrans({"−": "-", "–": "-", "—": "-", "×": "x"}))
    return re.sub(r"\s+", "", text).lower()


def tokens(text):
    return [match.group(0).strip() for match in NUMBER.finditer(text or "")]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate(plan, index, contract):
    errors = []
    records = {r["evidence_id"]: r for r in index.get("records", [])}
    sources = {s["source_path"]: s for s in index.get("sources", [])}
    slides = plan.get("slides", [])

    def error(slide, field, code, detail):
        errors.append({"slide_id": slide.get("slide_id", "plan") if isinstance(slide, dict) else "plan",
                        "field": field, "code": code, "detail": detail})

    validate_storyboard(plan, index, contract, error)

    if plan.get("case_id") != contract.get("case_id"):
        error({}, "case_id", "case_mismatch", "Plan case_id differs from case.json")
    if not plan.get("research_question"):
        error({}, "research_question", "missing_mainline", "Research question is empty")
    if not plan.get("mainline"):
        error({}, "mainline", "missing_mainline", "Mainline is empty")
    expected = contract.get("slide_count")
    content = [s for s in slides if s.get("role") != "backup"]
    if isinstance(expected, int) and len(content) != expected:
        error({}, "slides", "slide_count", f"Expected {expected} non-backup slides, got {len(content)}")
    count_range = contract.get("slide_count_range")
    if isinstance(count_range, list) and len(count_range) == 2 and not count_range[0] <= len(content) <= count_range[1]:
        error({}, "slides", "slide_count", f"Slide count {len(content)} outside {count_range}")
    if not slides:
        error({}, "slides", "missing_slides", "No slides")
    if len(content) >= 3:
        present = {s.get("role") for s in content}
        for role in ("method", "result", "conclusion"):
            if role not in present:
                error({}, "slides", "missing_role", f"Required narrative role absent: {role}")
    ids = [s.get("slide_id") for s in slides]
    if len(ids) != len(set(ids)):
        error({}, "slides", "duplicate_slide_id", "slide_id values must be unique")
    if ids != [f"s{i:02d}" for i in range(1, len(slides) + 1)]:
        error({}, "slides", "noncontiguous_slide_id", "Use contiguous s01, s02, ... in presentation order")
    if contract.get("mode") and plan.get("mode") != contract.get("mode"):
        error({}, "mode", "mode_mismatch", "Plan mode differs from the case work order")
    duration = plan.get("duration_sec") or contract.get("duration_sec")
    if duration and abs(sum(float(s.get("time_sec", 0)) for s in content) - float(duration)) > 0.1 * float(duration):
        error({}, "time_sec", "duration", "Slide times differ from speaking duration by more than 10%")

    def resolve(slide, field, evidence_ids):
        resolved = []
        for evidence_id in evidence_ids or []:
            if evidence_id not in records:
                error(slide, field, "unknown_evidence", f"Unknown evidence ID: {evidence_id}")
            else:
                resolved.append(records[evidence_id])
        return resolved

    def check_numbers(slide, field, text, cited):
        haystack = normalized(" ".join(r.get("quote", "") for r in cited))
        for token in tokens(text):
            if normalized(token) not in haystack:
                error(slide, field, "ungrounded_number", f"{token!r} not found verbatim in cited evidence for {text!r}")

    for position, slide in enumerate(slides):
        role = slide.get("role")
        if role not in ROLES:
            error(slide, "role", "invalid_role", str(role))
        claim_records = resolve(slide, "evidence_ids", slide.get("evidence_ids"))
        all_cited = list(claim_records)
        if role != "title" and not claim_records:
            error(slide, "evidence_ids", "missing_claim_evidence", "Every non-title claim needs source evidence")
        claim = slide.get("claim", "")
        if role != "title" and not claim.strip():
            error(slide, "claim", "missing_claim", "Claim is empty")
        check_numbers(slide, "claim", claim, claim_records)
        check_numbers(slide, "title", slide.get("title", ""), claim_records)
        for bullet_index, bullet in enumerate(slide.get("bullets", [])):
            cited = resolve(slide, f"bullets[{bullet_index}].evidence_ids", bullet.get("evidence_ids"))
            all_cited.extend(cited)
            if not cited:
                error(slide, f"bullets[{bullet_index}]", "missing_bullet_evidence", "Bullet has no resolvable evidence")
            check_numbers(slide, f"bullets[{bullet_index}].text", bullet.get("text", ""), cited)
        notes = slide.get("speaker_notes", {})
        if role != "title":
            for key in ("explanation", "transition"):
                if not notes.get(key, "").strip():
                    error(slide, f"speaker_notes.{key}", "missing_notes", "Required speaker-note component is empty")
        if role == "limitation" and not notes.get("caveat", "").strip():
            error(slide, "speaker_notes.caveat", "missing_caveat", "Limitation slide needs an interpretive caveat")
        visible = normalized(" ".join([claim] + [b.get("text", "") for b in slide.get("bullets", [])]))
        explanation = normalized(notes.get("explanation", ""))
        if visible and explanation and (explanation in visible or visible in explanation):
            error(slide, "speaker_notes.explanation", "notes_echo", "Explanation merely repeats visible slide text")
        visual = slide.get("visual")
        if visual:
            support_ids = visual.get("supports_evidence_ids") or []
            if not support_ids:
                error(slide, "visual.supports_evidence_ids", "visual_support_missing", "Link the visual to the exact claim evidence it supports")
            elif not visual.get("relationship", "").strip():
                error(slide, "visual.relationship", "visual_support_missing", "Explain how the figure supports (or limits) the claim")
            support_records = resolve(slide, "visual.supports_evidence_ids", support_ids)
            cited_ids = {r["evidence_id"] for r in all_cited}
            if any(r["evidence_id"] not in cited_ids for r in support_records):
                error(slide, "visual.supports_evidence_ids", "visual_support_uncited", "Visual support IDs must also be cited by the claim or bullets")
            if visual.get("asset_id") and visual["asset_id"] not in {a.get("asset_id") for s in index.get("sources", []) for a in s.get("assets", [])}:
                error(slide, "visual.asset_id", "unknown_asset", f"Unknown indexed figure asset: {visual['asset_id']}")
            caption = visual.get("caption_evidence_id")
            if caption not in records:
                error(slide, "visual.caption_evidence_id", "unknown_evidence", str(caption))
            path = visual.get("source_path")
            source = sources.get(path)
            if not source:
                error(slide, "visual.source_path", "unknown_source", str(path))
                continue
            page = visual.get("page")
            if not isinstance(page, int) or not 1 <= page <= (source.get("page_count") or 0):
                error(slide, "visual.page", "page_mismatch", str(page))
                continue
            bbox = visual.get("bbox")
            valid_box = isinstance(bbox, list) and len(bbox) == 4 and all(isinstance(v, (int, float)) for v in bbox)
            if not valid_box or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                error(slide, "visual.bbox", "invalid_crop", str(bbox))
            elif source.get("page_sizes"):
                width, height = source["page_sizes"][page - 1]
                if bbox[0] < 0 or bbox[1] < 0 or bbox[2] > width or bbox[3] > height:
                    error(slide, "visual.bbox", "invalid_crop", f"Crop {bbox} outside page {width}x{height}")
            if caption in records and records[caption].get("source_path") != path:
                error(slide, "visual.caption_evidence_id", "source_mismatch", "Caption and crop use different sources")
            if caption in records and records[caption].get("page") not in (None, page):
                error(slide, "visual.caption_evidence_id", "page_mismatch", "Caption and crop use different pages")
        if role == "result" and slide.get("strength") in (None, "not_applicable"):
            error(slide, "strength", "missing_strength", "Result slide needs an evidence-strength label")
    return {"status": "pass" if not errors else "fail", "error_count": len(errors), "errors": errors,
            "checked_slides": len(slides), "storyboard_policy": "ordered argument beats with primary-section coverage",
            "numeric_policy": "verbatim tokens against each statement's cited quotes"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    report = validate(load(args.plan), load(args.index), load(args.contract))
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
