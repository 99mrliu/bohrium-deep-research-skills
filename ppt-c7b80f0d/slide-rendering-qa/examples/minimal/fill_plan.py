#!/usr/bin/env python3
"""Populate only the fictional rendering fixture; not used for official cases."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--work", required=True)
    args = parser.parse_args(); work = Path(args.work)
    plan = json.loads((work / "layout_plan.json").read_text(encoding="utf-8"))
    report = json.loads((work / "template_report.json").read_text(encoding="utf-8"))
    layouts = {l["name"]: l for l in report["layouts"]}
    body_idx = next(p["idx"] for p in layouts["Title and Content"]["placeholders"] if p["type"] in ("BODY", "OBJECT"))
    objects = [p["idx"] for p in layouts["Two Content"]["placeholders"] if p["type"] == "OBJECT"]
    rows = [
        ("Synthetic render-stable academic slides", "A fictional case exercises native layouts and repeat rendering.", [], "Title Slide", "synthetic_source.pdf p.1 title"),
        ("One schedule isolates the display buffer", "The fictional comparison holds acquisition timing constant.", ["Two sensors share the acquisition schedule."], "Title and Content", "synthetic_source.pdf p.2 Methods"),
        ("The illustrated test reduces displayed drift", "The fictional buffer reduces displayed drift by 8 units.", ["Figure 1 contains synthetic—not experimental—values."], "Two Content", "synthetic_source.pdf p.3 Results Fig.1"),
        ("The illustrated condition bounds the claim", "One fictional condition cannot establish a physical mechanism.", ["External validity remains unevaluated."], "Title and Content", "synthetic_source.pdf p.4 Limitations"),
        ("Real validation remains necessary", "The synthetic result supports only the illustrated display condition.", ["No real-world performance claim is made."], "Title and Content", "synthetic_source.pdf p.5 Conclusion")
    ]
    for i, (title, claim, bullets, layout, evidence) in enumerate(rows):
        slide = plan["slides"][i]
        slide.update({"title": title, "claim": claim, "bullets": bullets, "layout_name": layout,
                      "evidence": [evidence], "font_family": "Arial",
                      "notes": f"Synthetic speaker explanation for slide {i + 1}; interpret the bounded claim, then move to the next argument.",
                      "body_placeholder_idx": body_idx if layout == "Title and Content" else None})
    plan["slides"][2]["body_placeholder_idx"] = objects[0]
    plan["slides"][2]["visual"] = {"path": str(Path(plan["template_path"]).parent / "synthetic_figure.png"),
        "placeholder_idx": objects[1], "caption": "Synthetic Figure 1", "source": "synthetic_source.pdf p.3 Fig.1"}
    plan["synthetic_example"] = True
    (work / "layout_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Synthetic layout plan filled.")


if __name__ == "__main__":
    raise SystemExit(main())
