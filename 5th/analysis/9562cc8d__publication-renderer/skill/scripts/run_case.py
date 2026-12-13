#!/usr/bin/env python3
"""publication-renderer：先落盘部分结果，再执行独立案例处理。"""
import argparse
import json
import sys
import traceback
from pathlib import Path


def properties(contract):
    if isinstance(contract, list):
        fields = {}
        for item in contract:
            if isinstance(item, str):
                fields[item] = {}
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                fields[item["name"]] = item
        return fields
    if not isinstance(contract, dict):
        return {}
    if isinstance(contract.get("properties"), dict):
        return contract["properties"]
    if contract.get("type") in {"object", "dict", "array", "list", "string", "number", "integer", "boolean"}:
        return {}
    return contract


def blank(spec, key=""):
    if not isinstance(spec, dict):
        if isinstance(spec, list):
            return []
        if isinstance(spec, str) and spec.lower() in {"array", "list"}:
            return []
        if isinstance(spec, str) and spec.lower() in {"object", "dict"}:
            return {}
        spec = {}
    typ = spec.get("type", "")
    if isinstance(typ, list):
        typ = next((x for x in typ if x != "null"), "")
    if key == "status":
        return "partial"
    if typ in {"array", "list"}:
        return []
    if typ in {"object", "dict"} or "properties" in spec:
        return {k: blank(v, k) for k, v in properties(spec).items()}
    if typ in {"number", "integer"}:
        return None
    if typ == "boolean":
        return False
    return "partial"


def dump_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def append_note(result, key, message):
    current = result.get(key)
    if isinstance(current, list):
        current.append(message)
    elif isinstance(current, dict):
        current.setdefault("notes", []).append(message)
    else:
        result[key] = (str(current) + "\n" if current else "") + message


def coerce(spec, value, key):
    if spec == {}:
        return value
    if not isinstance(spec, dict):
        if isinstance(spec, list):
            return value if isinstance(value, list) else [value]
        if isinstance(spec, str):
            spec = {"type": spec}
        else:
            return value
    typ = spec.get("type", "")
    if isinstance(typ, list):
        typ = next((x for x in typ if x != "null"), "")
    if typ in {"array", "list"}:
        values = value if isinstance(value, list) else ([] if value is None else [value])
        item_spec = spec.get("items")
        if isinstance(item_spec, dict):
            return [coerce(item_spec, item, key) for item in values]
        return values
    if typ in {"object", "dict"} or "properties" in spec:
        props = properties(spec)
        source = value if isinstance(value, dict) else {}
        if props:
            return {k: coerce(v, source[k], k) if k in source else blank(v, k) for k, v in props.items()}
        return source
    if typ == "boolean":
        return bool(value)
    if typ in {"number", "integer"}:
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def semantic_value(key, payload):
    k = key.lower().replace("-", "_")
    direct = {
        "case_id": "case_id", "status": "status", "summary": "summary",
        "answer": "summary", "conclusion": "summary", "result": "summary",
        "figures": "figures", "figure": "figures", "outputs": "artifacts",
        "artifacts": "artifacts", "files": "artifacts", "tables": "tables",
        "statistics": "statistics", "stats": "statistics",
        "summary_statistics": "statistics", "sources": "sources",
        "data_sources": "sources", "uncertainty": "uncertainty",
        "limitations": "uncertainty", "warnings": "uncertainty",
        "changes": "changes", "processing_steps": "changes",
        "cleaning": "cleaning", "cleaning_report": "cleaning",
        "preflight": "preflight", "figure_spec": "figure_spec",
        "run_manifest": "run_manifest", "analysis": "analysis",
        "findings": "findings", "caption": "caption_text",
    }
    if k == "captions":
        return payload.get("captions", [payload.get("caption_text", "")])
    return payload.get(direct.get(k, "__missing__"), "__missing__")


def main():
    parser = argparse.ArgumentParser(description="出版级数据图表渲染与导出预检")
    parser.add_argument("--case", default="/input/case.json", help="案例 JSON")
    parser.add_argument("--input", default="/input", help="输入目录，含 task.md/materials")
    parser.add_argument("--output", default="/app/output", help="输出目录")
    parser.add_argument("--profile", choices=["single", "double"], default=None, help="覆盖栏宽")
    parser.add_argument("--dpi", type=int, default=None, help="覆盖 PNG DPI（不得低于 300）")
    args = parser.parse_args()
    output = Path(args.output).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case).expanduser().resolve()
    input_dir = Path(args.input).expanduser().resolve()
    case = {}
    boot_error = None
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层必须是对象")
    except Exception as exc:
        boot_error = f"案例读取失败：{exc}"
    case_id = case.get("case_id", "unable_to_determine")
    contract = properties(case.get("output_contract", {}))
    result = {
        "case_id": case_id, "status": "partial", "summary": "分析已开始，尚未完成。",
        "output_contract": case.get("output_contract", {}),
        "figures": [], "artifacts": [], "tables": [], "statistics": {},
        "sources": [], "uncertainty": [], "changes": ["已立即写入 partial 结果。"],
    }
    for key, spec in contract.items():
        result[key] = blank(spec, key)
    result["case_id"] = case_id
    result["status"] = "partial"
    dump_json(output / "result.json", result)
    if boot_error:
        result["status"] = "unable_to_determine"
        result["summary"] = boot_error
        result["uncertainty"] = [boot_error]
        dump_json(output / "result.json", result)
        return 2

    try:
        from publication import run
        case["__case_path"] = str(case_path)
        payload = run(case, input_dir, output, args.profile, args.dpi)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        payload = {
            "case_id": case_id, "status": "unable_to_determine",
            "summary": "处理未完成，无法形成可靠结论。", "figures": [], "artifacts": [],
            "tables": [], "statistics": {}, "sources": [], "uncertainty": [detail],
            "changes": [f"运行中止：{detail}", traceback.format_exc(limit=5)],
        }

    unknown = []
    for key, spec in contract.items():
        value = semantic_value(key, payload)
        if value == "__missing__":
            unknown.append(key)
            if key == "status":
                result[key] = payload["status"]
            elif key == "case_id":
                result[key] = case_id
            continue
        result[key] = coerce(spec, value, key)
    for key, value in payload.items():
        if key not in contract and key not in {"caption_text", "captions"}:
            result[key] = value
    result["case_id"] = case_id
    if unknown:
        append_note(result, "uncertainty", "以下 output_contract 字段没有可靠的通用语义映射，保留空值而未编造：" + ", ".join(unknown))
        if result["status"] == "success":
            result["status"] = "partial"
    append_note(result, "changes", "已保留原 case_id 与全部 output_contract 顶层字段。")
    dump_json(output / "result.json", result)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
