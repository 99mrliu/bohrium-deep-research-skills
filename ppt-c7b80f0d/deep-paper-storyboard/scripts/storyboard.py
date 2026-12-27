#!/usr/bin/env python3
"""Compile and audit the paper-section -> argument-beat -> slide storyboard."""
import argparse
import json
import re
from pathlib import Path

ROLE_ORDER = ["title", "question", "context", "method", "result", "limitation", "conclusion", "backup"]
PRIMARY_SECTIONS = {"question", "method", "result", "limitation", "conclusion"}
HEADING = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s+)?(abstract|introduction|background|question|research question|related work|method|methods|methodology|materials and methods|experiment|experiments|results|findings|discussion|limitations|conclusion|conclusions|references|appendix)\b", re.I)


def role_hint(text):
    match = HEADING.match((text or "").strip())
    if not match:
        return None
    word = match.group(1).lower()
    if word in ("introduction", "background", "related work", "question", "research question"):
        return "question"
    if word.startswith("method") or word in ("methodology", "materials and methods", "experiment", "experiments"):
        return "method"
    if word in ("results", "findings"):
        return "result"
    if word in ("discussion", "limitations"):
        return "limitation"
    if word.startswith("conclusion"):
        return "conclusion"
    if word == "abstract":
        return "context"
    return None


def structure_from_index(index):
    """Build a stable section map; explicit index.structure always wins."""
    if index.get("structure"):
        return list(index["structure"])
    sections = []
    for record in index.get("records", []):
        first_line = record.get("quote", "").split("\n")[0][:160]
        hint = record.get("role_hint") or role_hint(first_line)
        if hint or record.get("kind") in ("heading", "title"):
            sections.append({"section_id": record["evidence_id"], "evidence_id": record["evidence_id"],
                             "title": first_line, "page": record.get("page"),
                             "relative_path": record.get("relative_path"), "role_hint": hint or record.get("kind")})
    return sections


def scaffold(plan, index, contract):
    """Add editable mapping skeletons without inventing scientific content."""
    sections = structure_from_index(index)
    by_role = {}
    for section in sections:
        by_role.setdefault(section.get("role_hint"), []).append(section)
    roles = [s.get("role") for s in plan.get("slides", [])]
    for slide in plan.get("slides", []):
        mapping = slide.setdefault("storyboard", {})
        candidates = by_role.get(slide.get("role"), [])
        mapping.setdefault("section_ids", [s["section_id"] for s in candidates[:1]])
        mapping.setdefault("narrative_function", "")
        mapping.setdefault("source_evidence_ids", list(slide.get("evidence_ids", [])))
        mapping.setdefault("coverage", "primary")
        mapping.setdefault("coverage_rationale", "")
    beats = []
    for slide in plan.get("slides", []):
        if slide.get("role") in ("title", "backup"):
            continue
        beats.append({"beat_id": f"beat-{slide['slide_id']}", "slide_ids": [slide["slide_id"]],
                      "evidence_ids": list(slide.get("evidence_ids", [])), "purpose": ""})
    storyboard = plan.setdefault("storyboard", {})
    storyboard.setdefault("narrative_order", roles)
    storyboard.setdefault("argument_beats", beats)
    storyboard.setdefault("omitted_sections", [])
    plan["paper_structure"] = sections
    plan.setdefault("mainline", [])
    return plan


def validate_storyboard(plan, index, contract, error):
    slides = plan.get("slides", [])
    sections = structure_from_index(index)
    section_by_id = {s["section_id"]: s for s in sections}
    records = {r["evidence_id"]: r for r in index.get("records", [])}
    content = [s for s in slides if s.get("role") != "backup"]
    roles = [s.get("role") for s in slides]
    board = plan.get("storyboard", {})
    if board.get("narrative_order") != roles:
        error({}, "storyboard.narrative_order", "narrative_order", "Declared narrative_order must equal actual slide roles")
    ranks = []
    for slide in content:
        role = slide.get("role")
        if role not in ROLE_ORDER:
            continue
        ranks.append(ROLE_ORDER.index(role))
    if ranks != sorted(ranks):
        error({}, "slides", "narrative_order", "Slides must follow question -> method -> result -> limitation -> conclusion")
    if not content or content[0].get("role") != "title" or content[-1].get("role") != "conclusion":
        error({}, "slides", "narrative_order", "First content slide must be title and last must be conclusion")
    if sum(s.get("role") == "title" for s in slides) != 1:
        error({}, "slides", "narrative_order", "Exactly one title slide is required")
    required = set(contract.get("required_roles") or ["question", "method", "result", "conclusion"])
    missing_roles = required - {s.get("role") for s in content}
    if missing_roles:
        error({}, "slides", "missing_role", f"Required narrative roles absent: {sorted(missing_roles)}")
    if len(plan.get("mainline", [])) < 3:
        error({}, "mainline", "missing_mainline", "Mainline needs at least three argument beats, not a table of contents")
    mapped_sections = set()
    source_slides = []
    for slide in slides:
        sid = slide.get("slide_id", "plan")
        mapping = slide.get("storyboard")
        if not isinstance(mapping, dict):
            error(slide, "storyboard", "missing_storyboard_mapping", "Every slide needs paper-section and argument mapping")
            continue
        section_ids = mapping.get("section_ids") or []
        if not section_ids and slide.get("role") != "title":
            error(slide, "storyboard.section_ids", "missing_storyboard_mapping", "No paper section mapped to this slide")
        if not mapping.get("narrative_function", "").strip():
            error(slide, "storyboard.narrative_function", "missing_storyboard_mapping", "State what this page does in the argument")
        cited = set(slide.get("evidence_ids", [])) | {e for b in slide.get("bullets", []) for e in b.get("evidence_ids", [])}
        for section_id in section_ids:
            if section_id not in section_by_id:
                error(slide, "storyboard.section_ids", "unknown_section", f"Unknown paper section: {section_id}")
                continue
            mapped_sections.add(section_id)
            section = section_by_id[section_id]
            source_ids = set(mapping.get("source_evidence_ids") or [])
            if source_ids - cited:
                error(slide, "storyboard.source_evidence_ids", "uncited_section_evidence", f"Section evidence not cited on page: {sorted(source_ids - cited)}")
            if section.get("evidence_id") in records and slide.get("role") != "title" and section["evidence_id"] not in cited and not source_ids:
                error(slide, "storyboard.source_evidence_ids", "section_not_grounded", "Mapped section must link to its source evidence or a cited descendant")
        if slide.get("role") != "title" and not cited:
            error(slide, "storyboard", "section_not_grounded", "A content slide cannot be grounded only by a section label")
        if contract.get("mode") in ("edit", "adapt"):
            number = slide.get("source_slide")
            if not isinstance(number, int) or number < 1:
                error(slide, "source_slide", "unmapped_source_slide", "Edit/adapt mode requires an explicit original slide number")
            else:
                source_slides.append(number)
    omitted = {s.get("section_id") for s in board.get("omitted_sections", []) if s.get("rationale", "").strip()}
    for section in sections:
        if section.get("role_hint") in PRIMARY_SECTIONS and section["section_id"] not in mapped_sections and section["section_id"] not in omitted:
            error({}, "paper_structure", "uncovered_section", f"Primary paper section uncovered: {section['section_id']} ({section.get('role_hint')})")
    if len(source_slides) != len(set(source_slides)):
        error({}, "source_slide", "duplicate_source_slide", "One original slide cannot silently become two output slides")
    if source_slides != sorted(source_slides):
        error({}, "source_slide", "source_slide_order", "Edit/adapt plan must preserve original slide order")
    template_count = contract.get("template_slide_count")
    if template_count and any(number > template_count for number in source_slides):
        error({}, "source_slide", "source_slide_range", "source_slide exceeds the original template deck")
    beats = board.get("argument_beats") or []
    seen_slides = []
    for beat in beats:
        beat_slides = beat.get("slide_ids") or []
        if not beat_slides:
            error({}, "storyboard.argument_beats", "empty_beat", "Argument beat has no slides")
        known = {s.get("slide_id") for s in slides}
        unknown = set(beat_slides) - known
        if unknown:
            error({}, "storyboard.argument_beats", "unknown_beat_slide", f"Argument beat references unknown slides: {sorted(unknown)}")
        seen_slides.extend(beat_slides)
        beat_evidence = set(beat.get("evidence_ids") or [])
        unknown_evidence = beat_evidence - set(records)
        if unknown_evidence:
            error({}, "storyboard.argument_beats", "unknown_evidence", f"Argument beat has unknown evidence: {sorted(unknown_evidence)}")
        cited = set()
        for slide in slides:
            if slide.get("slide_id") in beat_slides:
                cited.update(slide.get("evidence_ids", []))
                cited.update(e for b in slide.get("bullets", []) for e in b.get("evidence_ids", []))
        if beat_evidence - cited:
            error({}, "storyboard.argument_beats", "uncited_beat_evidence", f"Beat evidence not cited by its slides: {sorted(beat_evidence - cited)}")
    expected_slides = {s.get("slide_id") for s in slides if s.get("role") not in ("title", "backup")}
    if set(seen_slides) != expected_slides or len(seen_slides) != len(set(seen_slides)):
        error({}, "storyboard.argument_beats", "beat_coverage", "Each non-title, non-backup slide must occur in exactly one argument beat")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
    plan = scaffold(load(args.plan), load(args.index), load(args.contract))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "scaffolded", "sections": len(plan.get("paper_structure", [])),
                      "slides": len(plan.get("slides", [])), "output": str(output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
