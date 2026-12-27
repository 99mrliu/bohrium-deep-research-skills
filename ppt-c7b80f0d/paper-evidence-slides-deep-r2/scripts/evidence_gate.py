#!/usr/bin/env python3
"""Fail closed on unresolved evidence, numeric drift, invalid crops and notes echo."""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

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
        method_positions = [i for i, slide in enumerate(content) if slide.get("role") == "method"]
        result_positions = [i for i, slide in enumerate(content) if slide.get("role") == "result"]
        if method_positions and result_positions and min(result_positions) < min(method_positions):
            error({}, "slides", "narrative_order", "The first result must follow the method that makes it interpretable")
        if content[-1].get("role") != "conclusion":
            error({}, "slides", "narrative_order", "The conclusion must be the last non-backup slide")
    ids = [s.get("slide_id") for s in slides]
    if len(ids) != len(set(ids)):
        error({}, "slides", "duplicate_slide_id", "slide_id values must be unique")
    if ids != [f"s{i:02d}" for i in range(1, len(slides) + 1)]:
        error({}, "slides", "noncontiguous_slide_id", "Use contiguous s01, s02, ... in presentation order")
    if contract.get("mode") and plan.get("mode") != contract.get("mode"):
        error({}, "mode", "mode_mismatch", "Plan mode differs from the case work order")
    if plan.get("mode") in ("edit", "adapt"):
        source_numbers = []
        for slide in slides:
            source_slide = slide.get("source_slide")
            if not isinstance(source_slide, int) or isinstance(source_slide, bool) or source_slide < 1:
                error(slide, "source_slide", "unmapped_source_slide", "edit/adapt requires a positive source_slide for every planned slide")
            else:
                source_numbers.append(source_slide)
        if len(source_numbers) != len(set(source_numbers)):
            error({}, "slides", "duplicate_source_slide", "edit/adapt cannot map two planned slides to one source slide")
        if source_numbers != sorted(source_numbers):
            error({}, "slides", "source_slide_order", "edit/adapt must preserve source slide order")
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
        if role != "title" and not claim_records:
            error(slide, "evidence_ids", "missing_claim_evidence", "Every non-title claim needs source evidence")
        claim = slide.get("claim", "")
        if role != "title" and not claim.strip():
            error(slide, "claim", "missing_claim", "Claim is empty")
        check_numbers(slide, "claim", claim, claim_records)
        check_numbers(slide, "title", slide.get("title", ""), claim_records)
        for bullet_index, bullet in enumerate(slide.get("bullets", [])):
            cited = resolve(slide, f"bullets[{bullet_index}].evidence_ids", bullet.get("evidence_ids"))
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
            caption = visual.get("caption_evidence_id")
            if caption not in records:
                error(slide, "visual.caption_evidence_id", "unknown_evidence", str(caption))
            else:
                cited_on_page = set(slide.get("evidence_ids", []))
                cited_on_page.update(e for bullet in slide.get("bullets", []) for e in bullet.get("evidence_ids", []))
                if caption not in cited_on_page:
                    error(slide, "visual.caption_evidence_id", "visual_claim_unlinked",
                          "Figure/table caption must also be cited by the page claim or a bullet")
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
            "checked_slides": len(slides), "numeric_policy": "verbatim tokens against each statement's cited quotes"}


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
