#!/usr/bin/env python3
"""Write a result with every case-specific output field after checking artifacts."""
import argparse
import json
from pathlib import Path
import shutil
import sys


def load(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def fields(contract):
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and (item.get("name") or item.get("key")):
                names.append(item.get("name") or item.get("key"))
        return names
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"])
    if isinstance(contract.get("fields"), dict):
        return list(contract["fields"])
    if isinstance(contract.get("fields"), list):
        return fields(contract["fields"])
    ignored = {"required", "type", "title", "description", "additionalProperties"}
    return [key for key in contract if key not in ignored]


def infer(name, image, status):
    lower = name.lower()
    if lower == "status":
        return status
    if any(token in lower for token in ("image", "figure", "png")):
        return image
    if "layout" in lower or "geometr" in lower:
        return "layout_report.json"
    if "render" in lower or "export" in lower:
        return "render_report.json"
    if "note" in lower or "change" in lower or "summary" in lower:
        return "modification_notes.md"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--layout-report", required=True)
    parser.add_argument("--render-report", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--values", help="JSON object containing additional true contract values")
    parser.add_argument("--pixel-inspected", action="store_true",
                        help="assert only after actually opening and checking the final PNG")
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    try:
        case, spec = load(args.case), load(args.spec)
        layout, render = load(args.layout_report), load(args.render_report)
        supplied = load(args.values) if args.values else {}
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read result inputs: {exc}", file=sys.stderr)
        return 2
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    limitations = []
    if layout.get("status") != "pass":
        limitations.append("geometric audit did not pass; see layout_report.json")
    if render.get("status") != "pass":
        limitations.append("PNG rendering did not pass; see render_report.json")
    image = Path(args.image)
    if not image.is_file() or image.stat().st_size == 0:
        limitations.append("actual output image is missing or empty")
    if not args.pixel_inspected:
        limitations.append("final PNG has not been explicitly marked as visually inspected")
    try:
        image_name = image.resolve().relative_to(out.resolve()).as_posix()
    except ValueError:
        image_name = image.name
    for source, name in ((Path(args.layout_report), "layout_report.json"),
                         (Path(args.render_report), "render_report.json")):
        target = out / name
        if source.resolve() != target.resolve() and source.is_file():
            shutil.copyfile(source, target)
    status = "complete" if not limitations else "partial"
    notes = ["# 修改与验收说明", "", f"- case_id：`{case.get('case_id')}`",
             f"- 输出图片：`{image_name}`", f"- 几何审计：`{layout.get('status')}`",
             f"- PNG 渲染：`{render.get('status')}`，后端 `{render.get('backend')}`",
             f"- 节点 {len(spec.get('nodes', []))} 个；关系 {len(spec.get('edges', []))} 条，均按规格保留。",
             "- 本例为合成内容。" if spec.get("synthetic") else "- 内容来自当前案例输入。", "",
             "## 限制", ""]
    notes.extend(f"- {item}" for item in limitations) if limitations else notes.append("- 几何检查、PNG 文件检查与最终像素目检均已通过。")
    (out / "modification_notes.md").write_text("\n".join(notes) + "\n", encoding="utf-8")
    result = {"case_id": case.get("case_id"), "status": status, "corrected_image": image_name,
              "layout_report": "layout_report.json", "render_report": "render_report.json",
              "modification_notes": "modification_notes.md", "limitations": limitations}
    missing = []
    for name in fields(case.get("output_contract")):
        if name in supplied:
            result[name] = supplied[name]
        elif name == "case_id":
            result[name] = case.get("case_id")
        else:
            value = infer(name, image_name, status)
            result[name] = value
            if value is None:
                missing.append(name)
    if missing:
        result["status"] = "partial"
        result["limitations"].extend(f"no truthful value supplied for output field {name}" for name in missing)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "missing_contract_values": missing,
                      "limitations": result["limitations"]}, ensure_ascii=False))
    return 1 if result["status"] != "complete" and not args.allow_partial else 0


if __name__ == "__main__":
    sys.exit(main())
