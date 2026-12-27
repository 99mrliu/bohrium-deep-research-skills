#!/usr/bin/env python3
"""Two-command runtime: prepare actual inputs, then finish an Agent-authored plan."""
import argparse
import hashlib
import json
import platform
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_index import build_index
from evidence_gate import validate
from deck_builder import build
from render_preview import render
from storyboard import scaffold
from deck_qa import inspect_pptx, audit_render


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def contract_specs(case):
    contract = case.get("output_contract", {})
    fields = contract.get("fields", contract) if isinstance(contract, dict) else contract
    result = {}
    if isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                result[item] = {}
            elif isinstance(item, dict) and item.get("name"):
                result[item["name"]] = item
    elif isinstance(fields, dict):
        if isinstance(fields.get("properties"), dict):
            result.update(fields["properties"])
        else:
            for key, value in fields.items():
                if key not in ("description", "required", "type"):
                    result[key] = value if isinstance(value, dict) else {}
    return result


def blank(spec):
    kind = spec.get("type") if isinstance(spec, dict) else None
    return {"array": [], "object": {}, "string": "", "boolean": False, "number": 0, "integer": 0}.get(kind)


def recursive_value(node, names):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in names and value is not None:
                return value
        for value in node.values():
            found = recursive_value(value, names)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = recursive_value(value, names)
            if found is not None:
                return found
    return None


def inventory(input_dir):
    root = Path(input_dir)
    return [{"path": str(path), "relative_path": str(path.relative_to(root)),
             "sha256": digest(path), "bytes": path.stat().st_size}
            for path in sorted(root.rglob("*")) if path.is_file()]


def initial_result(case, specs, sources):
    result = {name: blank(spec) for name, spec in specs.items()}
    result.update({"case_id": case.get("case_id", case.get("id", "unknown")), "status": "partial",
                   "sources": sources, "uncertainty": ["Preparation started; content and rendering are not complete."],
                   "change_log": [], "artifacts": {}, "evidence_map": None,
                   "compliance_checks": {"prepared": True, "evidence_gate": "not_run", "office_export": False}})
    return result


def save_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def prepare(args):
    input_dir, work, output = Path(args.input), Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case = read_json(input_dir / "case.json")
    if case is None:
        raise SystemExit("Missing or invalid /input/case.json; no scientific content can be inferred.")
    case_id = case.get("case_id", case.get("id", "unknown"))
    specs = contract_specs(case)
    sources = inventory(input_dir)
    result = initial_result(case, specs, sources)
    save_json(output / "result.json", result)
    task_text = ""
    task_path = input_dir / "task.md"
    if task_path.is_file():
        task_text = task_path.read_text(encoding="utf-8")
    exact = recursive_value(case, {"slide_count", "exact_slide_count", "num_slides"})
    maximum = recursive_value(case, {"max_slides", "slide_limit"})
    duration = recursive_value(case, {"duration_sec", "speaking_sec"})
    if duration is None:
        minutes = recursive_value(case, {"duration_minutes", "speaking_minutes", "duration_min"})
        if isinstance(minutes, (int, float)):
            duration = minutes * 60
    if exact is None and task_text:
        match = re.search(r"(?:exactly\s*)?(\d+)\s*(?:slides?|页)", task_text, re.I)
        if match:
            exact = int(match.group(1))
    contract = {"case_id": case_id, "output_contract": case.get("output_contract"),
                "slide_count": exact if isinstance(exact, int) else None,
                "slide_count_range": [1, maximum] if isinstance(maximum, int) else None,
                "duration_sec": duration,
                "mode": recursive_value(case, {"mode", "edit_mode"}) or "create",
                "task_text_review_required": True}
    save_json(work / "contract.json", contract)
    index = build_index(input_dir)
    save_json(work / "source_index.json", index)
    templates = [p for p in sorted(input_dir.rglob("*.pptx")) if not p.name.startswith("~$")]
    template_path = str(templates[0]) if templates else None
    if template_path:
        from pptx import Presentation
        contract["template_slide_count"] = len(Presentation(template_path).slides)
        save_json(work / "contract.json", contract)
    count = contract["slide_count"] or (maximum if isinstance(maximum, int) and maximum <= 12 else 6)
    roles = ["title", "question", "method", "result", "limitation", "conclusion"]
    slides = []
    for number in range(max(1, count)):
        role = roles[number] if number < len(roles) else "result"
        slides.append({"slide_id": f"s{number + 1:02d}", "source_slide": number + 1 if contract["mode"] in ("edit", "adapt") else None,
                       "role": role, "title": "", "claim": "", "strength": "not_applicable" if role == "title" else "contextual",
                       "bullets": [], "evidence_ids": [], "visual": None,
                       "speaker_notes": {"explanation": "", "transition": "", "caveat": ""},
                       "layout_name": None, "time_sec": int(duration / count) if duration else 60})
    plan = {"case_id": case_id, "mode": contract["mode"], "template_path": template_path,
            "research_question": "", "mainline": [], "source_limitations": [],
            "audience": recursive_value(case, {"audience"}) or "", "duration_sec": duration,
            "slides": slides, "agent_instructions": "Replace this skeleton using actual source_index records; do not invent evidence."}
    scaffold(plan, index, contract)
    save_json(work / "deck_plan.json", plan)
    result["uncertainty"] = index.get("warnings", []) + ["deck_plan.json is an unfilled skeleton; Agent authoring required."]
    result["artifacts"] = {"source_index": str(work / "source_index.json"), "deck_plan": str(work / "deck_plan.json")}
    save_json(output / "result.json", result)
    print(json.dumps({"status": "partial", "case_id": case_id, "sources": len(index["sources"]),
                      "evidence_records": len(index["records"]), "template_path": template_path,
                      "next": f"Edit {work / 'deck_plan.json'}, then run finish."}, ensure_ascii=False))
    return 0


def finish(args):
    input_dir, work, output = Path(args.input), Path(args.work), Path(args.output)
    case = read_json(input_dir / "case.json", {})
    specs = contract_specs(case)
    result = read_json(output / "result.json") or initial_result(case, specs, inventory(input_dir))
    plan = read_json(work / "deck_plan.json")
    index = read_json(work / "source_index.json")
    contract = read_json(work / "contract.json")
    if not plan or not index or not contract:
        result["uncertainty"] = list(result.get("uncertainty", [])) + ["Run prepare before finish."]
        save_json(output / "result.json", result)
        return 1
    gate = validate(plan, index, contract)
    save_json(work / "evidence_gate.json", gate)
    save_json(output / "evidence_gate.json", gate)
    if gate["status"] != "pass":
        result["status"] = "partial"
        result["uncertainty"] = [f"Evidence gate failed: {e['code']} at {e['slide_id']} {e['field']}" for e in gate["errors"]]
        result["compliance_checks"] = {"evidence_gate": "fail", "office_export": False}
        save_json(output / "result.json", result)
        print(json.dumps(gate, ensure_ascii=False, indent=2))
        return 1
    build_report, changes = build(plan, index, output, work)
    render_record = render(plan, output, work)
    qa = inspect_pptx(output / "presentation.pptx", plan, output / "evidence_map.json")
    qa["render_qa"] = audit_render(render_record, output)
    qa["status"] = "pass" if qa["status"] == qa["render_qa"]["status"] == "pass" else "fail"
    save_json(output / "deck_qa.json", qa)
    uncertainty = list(index.get("warnings", [])) + list(render_record.get("warnings", []))
    if not render_record.get("page_count_parity"):
        uncertainty.append("Rendered PDF page count differs from planned slide count.")
    if qa["status"] != "pass":
        uncertainty.append("Deck QA failed: " + "; ".join(e.get("code", "unknown") for e in qa.get("errors", []) + qa["render_qa"].get("errors", [])))
    status = "complete" if render_record.get("office_export_verified") and render_record.get("page_count_parity") and qa["status"] == "pass" else "partial"
    result.update({"case_id": plan["case_id"], "status": status,
                   "sources": inventory(input_dir), "uncertainty": uncertainty, "change_log": changes,
                   "artifacts": {"editable_source": str(output / "presentation.pptx"),
                                 "export_artifact": render_record.get("pdf"),
                                 "preview_contact_sheet": render_record.get("contact_sheet"),
                                  "evidence_map": str(output / "evidence_map.json"),
                                  "render_record": str(output / "render_record.json"),
                                  "deck_qa": str(output / "deck_qa.json")},
                   "editable_source": str(output / "presentation.pptx"),
                   "export_artifact": render_record.get("pdf"),
                   "content_map": str(output / "evidence_map.json"),
                   "evidence_map": str(output / "evidence_map.json"),
                    "render_record": str(output / "render_record.json"),
                    "deck_qa": str(output / "deck_qa.json"),
                   "exceptions": uncertainty,
                   "compliance_checks": {"evidence_gate": "pass", "slide_count": build_report["slide_count"],
                                         "template_status": build_report["template_status"],
                                          "office_export": render_record["office_export_verified"],
                                          "page_count_parity": render_record["page_count_parity"],
                                          "deck_qa": qa["status"]}})
    for name in specs:
        result.setdefault(name, blank(specs[name]))
    save_json(output / "result.json", result)
    save_json(output / "change_log.json", {"case_id": plan["case_id"], "changes": changes,
                                           "runtime": {"python": platform.python_version()}})
    print(json.dumps({"status": status, "presentation": str(output / "presentation.pptx"),
                      "render_record": str(output / "render_record.json"),
                      "uncertainty": uncertainty}, ensure_ascii=False))
    return 0 if status == "complete" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "finish"))
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    return prepare(args) if args.command == "prepare" else finish(args)


if __name__ == "__main__":
    raise SystemExit(main())
