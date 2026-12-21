#!/usr/bin/env python3
"""Prepare, render-audit, and visually finalize a template-native academic deck."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from template_survey import survey
from fit_layout import fit
from layout_builder import build
from render_audit import audit


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sources(input_dir):
    root = Path(input_dir)
    return [{"path": str(p), "relative_path": str(p.relative_to(root)), "sha256": file_hash(p), "bytes": p.stat().st_size}
            for p in sorted(root.rglob("*")) if p.is_file()]


def specs(case):
    contract = case.get("output_contract", {})
    fields = contract.get("fields", contract) if isinstance(contract, dict) else contract
    if isinstance(fields, list):
        return {item if isinstance(item, str) else item.get("name"): item if isinstance(item, dict) else {}
                for item in fields if isinstance(item, str) or item.get("name")}
    if isinstance(fields, dict):
        if isinstance(fields.get("properties"), dict):
            return fields["properties"]
        return {k: v if isinstance(v, dict) else {} for k, v in fields.items() if k not in ("required", "description", "type")}
    return {}


def blank(spec):
    return {"array": [], "object": {}, "string": "", "boolean": False, "integer": 0, "number": 0}.get(spec.get("type"))


def new_result(case, input_dir):
    result = {key: blank(spec) for key, spec in specs(case).items()}
    result.update({"case_id": case.get("case_id", case.get("id", "unknown")), "status": "partial",
                   "sources": sources(input_dir), "uncertainty": ["Template survey and slide production are incomplete."],
                   "change_log": [], "artifacts": {}, "evidence_map": None,
                   "compliance_checks": {"office_export": False, "visual_review": "not_run"}})
    return result


def nested(node, keys):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in keys and value is not None:
                return value
        for value in node.values():
            answer = nested(value, keys)
            if answer is not None:
                return answer
    elif isinstance(node, list):
        for value in node:
            answer = nested(value, keys)
            if answer is not None:
                return answer
    return None


def prepare(args):
    inp, work, out = Path(args.input), Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    case = load(inp / "case.json")
    if case is None:
        save(out / "result.json", {"case_id": "unknown", "status": "failed",
             "uncertainty": ["Missing or invalid case.json"], "sources": sources(inp)})
        return 1
    result = new_result(case, inp)
    save(out / "result.json", result)
    templates = [p for p in sorted(inp.rglob("*.pptx")) if not p.name.startswith("~$")]
    template = str(templates[0]) if templates else None
    report = survey(template)
    save(work / "template_report.json", report)
    exact = nested(case, {"slide_count", "exact_slide_count", "num_slides"})
    maximum = nested(case, {"max_slides", "slide_limit"})
    task = (inp / "task.md").read_text(encoding="utf-8") if (inp / "task.md").is_file() else ""
    if exact is None:
        match = re.search(r"(?:exactly\s*)?(\d+)\s*(?:slides?|页)", task, re.I)
        exact = int(match.group(1)) if match else None
    count = exact if isinstance(exact, int) else (maximum if isinstance(maximum, int) and maximum <= 12 else 6)
    layout_names = [entry["name"] for entry in report["layouts"]]
    title_layout = next((n for n in layout_names if n == "Title Slide"), layout_names[0])
    body_layout = next((n for n in layout_names if n == "Title and Content"), layout_names[min(1, len(layout_names) - 1)])
    font = report.get("theme_fonts", {}).get("minorFont") or "Arial"
    mode = nested(case, {"mode", "edit_mode"}) or "create"
    slides = [{"slide_id": f"s{i + 1:02d}", "source_slide": i + 1 if mode in ("edit", "adapt") else None,
               "layout_name": title_layout if i == 0 else body_layout, "title": "", "claim": "", "bullets": [],
               "evidence": [], "notes": "", "font_family": font, "title_font_pt": 28, "claim_font_pt": 20,
               "body_font_pt": 18, "body_placeholder_idx": None, "visual": None} for i in range(max(1, count))]
    plan = {"case_id": case.get("case_id", case.get("id", "unknown")), "mode": mode, "template_path": template,
            "slide_count": count, "min_body_font_pt": 16, "slides": slides,
            "agent_instructions": "Read the actual paper and task; replace all empty fields and select layouts from template_report.json."}
    save(work / "layout_plan.json", plan)
    contract = {"case_id": plan["case_id"], "output_contract": case.get("output_contract"),
                "slide_count": exact, "max_slides": maximum, "mode": mode,
                "constraint_note": "Agent must verify inferred constraints against task.md"}
    save(work / "runtime_contract.json", contract)
    result["uncertainty"] = ["layout_plan.json is an unfilled skeleton.", "Real Office export and visual review have not run."]
    if not report["tools"].get("soffice"):
        result["uncertainty"].append("LibreOffice not found; only PPTX can be produced until a renderer is available.")
    result["artifacts"] = {"template_report": str(work / "template_report.json"), "layout_plan": str(work / "layout_plan.json")}
    save(out / "result.json", result)
    print(json.dumps({"status": "partial", "case_id": plan["case_id"], "template": template,
                      "layouts": len(report["layouts"]), "renderer": report["tools"].get("soffice"),
                      "next": "Edit layout_plan.json from the actual paper, then run finish."}, ensure_ascii=False))
    return 0


def finish(args):
    inp, work, out = Path(args.input), Path(args.work), Path(args.output)
    case = load(inp / "case.json", {})
    result = load(out / "result.json") or new_result(case, inp)
    plan, template_report = load(work / "layout_plan.json"), load(work / "template_report.json")
    if not plan or not template_report:
        result["uncertainty"] = list(result.get("uncertainty", [])) + ["Run prepare before finish."]
        save(out / "result.json", result); return 1
    resolved, fit_report = fit(plan, template_report)
    save(work / "resolved_layout.json", resolved); save(out / "layout_fit.json", fit_report)
    if fit_report["status"] == "fail":
        result.update(status="partial", uncertainty=[f"Layout fit failed: {e}" for e in fit_report["errors"]],
                      compliance_checks={"layout_fit": "fail", "office_export": False, "visual_review": "not_run"})
        save(out / "result.json", result)
        print(json.dumps(fit_report, ensure_ascii=False, indent=2)); return 1
    build_report = build(resolved, out)
    qa = audit(resolved, out, work)
    uncertainties = [f"Layout warning: {w}" for w in fit_report.get("warnings", [])]
    uncertainties += [f"Render warning: {w}" for w in qa.get("warnings", [])]
    uncertainties += [f"Render error: {e}" for e in qa.get("errors", [])]
    if qa.get("office_export_verified"):
        uncertainties.append("Automatic checks do not replace visual review; inspect actual PNG pages before finalize.")
    else:
        uncertainties.append("No real Office PDF/PNG was produced; plan-direct previews are intentionally not substituted.")
    result.update({"case_id": resolved["case_id"], "status": "partial", "sources": sources(inp),
        "uncertainty": uncertainties, "change_log": build_report["changes"],
        "artifacts": {"editable_source": str(out / "presentation.pptx"), "export_artifact": qa.get("pdf"),
                      "evidence_map": str(out / "evidence_map.json"), "render_qa": str(out / "render_qa.json"),
                      "contact_sheet": qa.get("contact_sheet")},
        "editable_source": str(out / "presentation.pptx"), "export_artifact": qa.get("pdf"),
        "content_map": str(out / "evidence_map.json"), "evidence_map": str(out / "evidence_map.json"),
        "render_record": str(out / "render_qa.json"), "exceptions": uncertainties,
        "compliance_checks": {"layout_fit": fit_report["status"], **qa.get("gates", {}),
                              "office_export": bool(qa.get("office_export_verified")),
                              "visual_review": "pending" if qa.get("office_export_verified") else "blocked"}})
    for key, spec in specs(case).items():
        result.setdefault(key, blank(spec))
    save(out / "layout_plan.json", resolved); save(out / "result.json", result)
    print(json.dumps({"status": "partial", "automatic_qa": qa.get("overall"), "pptx": str(out / "presentation.pptx"),
                      "next": "Inspect actual PNGs and write visual_review.json, then run finalize."}, ensure_ascii=False))
    return 1 if qa.get("overall") == "fail" else 0


def finalize(args):
    inp, work, out = Path(args.input), Path(args.work), Path(args.output)
    result, qa, plan = load(out / "result.json"), load(out / "render_qa.json"), load(out / "layout_plan.json")
    review = load(work / "visual_review.json")
    if not result or not qa or not plan:
        return 1
    expected = {s["slide_id"] for s in plan.get("slides", [])}
    rows = review.get("slides", []) if review else []
    reviewed = {r.get("slide_id") for r in rows}
    failed = [r for r in rows if r.get("status") != "pass"]
    complete = (qa.get("overall") in ("pass", "degraded") and reviewed == expected and not failed)
    result["status"] = "complete" if complete else "partial"
    result.setdefault("compliance_checks", {})["visual_review"] = "pass" if complete else "fail_or_incomplete"
    result["uncertainty"] = list(result.get("uncertainty", []))
    if review and review.get("residual_issues"):
        result["uncertainty"] += list(review["residual_issues"])
    if not complete:
        result["uncertainty"].append("Completion requires non-failing automatic QA and a pass/fail visual review for every slide.")
    result["visual_review"] = review
    save(out / "visual_review.json", review or {"status": "missing"})
    save(out / "result.json", result)
    print(json.dumps({"status": result["status"], "reviewed_slides": len(reviewed), "expected_slides": len(expected),
                      "automatic_qa": qa.get("overall")}, ensure_ascii=False))
    return 0 if complete else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "finish", "finalize"))
    parser.add_argument("--input", required=True); parser.add_argument("--work", required=True); parser.add_argument("--output", required=True)
    args = parser.parse_args()
    return {"prepare": prepare, "finish": finish, "finalize": finalize}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
