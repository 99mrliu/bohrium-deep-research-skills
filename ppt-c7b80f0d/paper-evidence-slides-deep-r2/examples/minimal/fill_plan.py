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
    plan.update({"research_question": "Does the synthetic controlled thermal buffer reduce measurement drift?",
                 "mainline": ["Fictional drift problem", "Controlled comparison", "12.5% observed reduction", "Narrow synthetic scope"],
                 "source_limitations": ["Only the illustrated synthetic condition is covered."],
                 "synthetic_example": True})
    specs = [
        (title, "Synthetic controlled thermal buffers", "", [], "not_applicable", "title"),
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
        slide.update({"title": heading, "claim": claim, "role": role, "strength": strength,
                      "evidence_ids": [record["evidence_id"]] if role != "title" else [],
                      "bullets": [{"text": text, "evidence_ids": [record["evidence_id"]]} for text in bullets],
                      "speaker_notes": {"explanation": f"This synthetic talk interprets the {role} without adding real-world evidence.",
                                        "transition": "Next, the argument moves to the following evidential step.",
                                        "caveat": "All observations are fictional." if role == "limitation" else ""},
                      "time_sec": 60})
    plan["slides"][2]["visual"] = {"source_path": caption["source_path"], "page": caption["page"],
                                     "bbox": [45, 180, 530, 475], "caption_evidence_id": caption["evidence_id"],
                                     "label": "Figure 1", "crop_note": "Synthetic chart with axis label retained"}
    plan["slides"][2]["evidence_ids"].append(caption["evidence_id"])
    (work / "deck_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Synthetic plan filled; this helper is not used for official cases.")


if __name__ == "__main__":
    raise SystemExit(main())
