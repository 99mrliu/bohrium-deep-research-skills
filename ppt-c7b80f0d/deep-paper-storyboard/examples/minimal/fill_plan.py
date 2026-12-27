#!/usr/bin/env python3
"""Fill a synthetic demonstration plan; official runs require Agent-authored content."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True)
    args = parser.parse_args()
    work = Path(args.work)
    index = json.loads((work / "source_index.json").read_text(encoding="utf-8"))
    plan = json.loads((work / "deck_plan.json").read_text(encoding="utf-8"))
    def find(needle):
        matches = [r for r in index["records"] if needle in r["quote"]]
        if len(matches) != 1:
            raise RuntimeError(f"Expected one evidence record containing {needle!r}, got {len(matches)}")
        return matches[0]
    method = find("Methods. A synthetic controller")
    result = find("reduced drift by 12.5%")
    limitation = find("Limitations. These synthetic")
    conclusion = find("Conclusion. Within this fictional")
    caption = find("Figure 1. Synthetic drift traces")
    title = find("SYNTHETIC EXAMPLE")
    question = find("Question. Does a controlled")
    plan.update({"research_question": "Does the synthetic controlled thermal buffer reduce measurement drift?",
                 "mainline": ["Fictional drift problem", "Controlled comparison", "12.5% observed reduction", "Narrow synthetic scope"],
                 "source_limitations": ["Only the illustrated synthetic condition is covered."],
                 "synthetic_example": True})
    specs = [
        (title, "Synthetic controlled thermal buffers", "", [], "not_applicable", "title"),
        (question, "The question is narrow and testable", "Does the synthetic thermal buffer reduce drift under the tested condition?",
         ["The claim is restricted to the illustrated condition."], "contextual", "question"),
        (method, "A controlled comparison isolates the buffer", "The synthetic design compares buffered and unbuffered sensors on one schedule.",
         ["Buffered and unbuffered sensors share the acquisition schedule."], "contextual", "method"),
        (result, "The tested condition shows lower drift", "The synthetic buffer reduced drift by 12.5% under the tested condition.",
         ["Observed reduction: 12.5% at 25 °C across n = 4 runs."], "established", "result"),
        (limitation, "The evidence remains narrow", "The synthetic observations do not establish a physical mechanism or external validity.",
         ["Only the illustrated condition is covered."], "preliminary", "limitation"),
        (conclusion, "The conclusion stays within the tested condition", "The result supports only a narrow synthetic claim about the tested condition.",
         ["No general performance claim is supported."], "preliminary", "conclusion")
    ]
    for number, (record, heading, claim, bullets, strength, role) in enumerate(specs):
        slide = plan["slides"][number]
        section_id = next((s["section_id"] for s in plan["paper_structure"] if s["evidence_id"] == record["evidence_id"]), None)
        if section_id is None and role != "title":
            section_id = next((s["section_id"] for s in plan["paper_structure"] if s.get("role_hint") == role), None)
        section_ids = [section_id] if section_id else []
        if role != "title":
            section_ids += [s["section_id"] for s in plan["paper_structure"]
                            if s.get("role_hint") == role and s["section_id"] not in section_ids]
        slide.update({"title": heading, "claim": claim, "role": role, "strength": strength,
                      "evidence_ids": [record["evidence_id"]] if role != "title" else [],
                      "bullets": [{"text": text, "evidence_ids": [record["evidence_id"]]} for text in bullets],
                      "speaker_notes": {"explanation": f"This synthetic talk interprets the {role} without adding real-world evidence.",
                                        "transition": "Next, the argument moves to the following evidential step.",
                                        "caveat": "All observations are fictional." if role == "limitation" else ""},
                       "time_sec": 50,
                       "storyboard": {"section_ids": section_ids, "narrative_function": f"Establish the {role} step",
                                      "source_evidence_ids": [record["evidence_id"]] if role != "title" else [],
                                      "coverage": "primary", "coverage_rationale": ""}})
    plan["storyboard"] = {"narrative_order": [s["role"] for s in plan["slides"]],
                          "argument_beats": [{"beat_id": f"beat-{s['slide_id']}", "slide_ids": [s["slide_id"]],
                                              "evidence_ids": s["evidence_ids"], "purpose": s["storyboard"]["narrative_function"]}
                                             for s in plan["slides"] if s["role"] != "title"]}
    plan["slides"][3]["visual"] = {"source_path": caption["source_path"], "page": caption["page"],
                                     "bbox": [45, 180, 530, 475], "caption_evidence_id": caption["evidence_id"],
                                     "label": "Figure 1", "crop_note": "Synthetic chart with axis label retained",
                                     "supports_evidence_ids": [result["evidence_id"]],
                                     "relationship": "Illustrates the synthetic drift reduction under the tested condition."}
    (work / "deck_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Synthetic plan filled; this helper is not used for official cases.")


if __name__ == "__main__":
    raise SystemExit(main())
