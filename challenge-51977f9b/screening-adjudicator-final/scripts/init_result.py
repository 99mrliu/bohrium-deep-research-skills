#!/usr/bin/env python3
"""Initialize an honest partial result and inspect runtime input contracts."""

import argparse
import copy
import json
import sys
from pathlib import Path

PLACEHOLDER = "__PENDING__"
METADATA_KEYS = {
    "description", "title", "type", "required", "optional", "example",
    "items", "default", "format", "schema", "$schema", "additionalProperties",
}
CONTAINER_KEYS = ("output_contract", "fields", "properties", "result", "results")


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取 JSON {path}: {exc}") from exc


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def case_identifier(case):
    for key in ("case_id", "id", "caseId"):
        value = case.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value)
    raise ValueError("case.json 缺少非空 case_id（也兼容 id/caseId）")


def _join(prefix, key):
    key = str(key).strip()
    if not key:
        return prefix
    return f"{prefix}.{key}" if prefix else key


def extract_contract_fields(contract):
    """Return dotted field paths from common list/object/nested contract forms.

    Supported examples: ["review", "uncertainty"], [{"name": "review"}],
    {"fields": {"review": {"type": "string"}}}, JSON-Schema-like
    {"properties": {"review": {...}}, "required": ["review"]}, and nested
    variants. A list of required names supplements properties without creating
    metadata pseudo-fields such as "description".
    """
    paths = []

    def add(path):
        if path and path not in paths:
            paths.append(path)

    def walk(node, prefix=""):
        if isinstance(node, str):
            add(_join(prefix, node))
            return
        if isinstance(node, list):
            for item in node:
                walk(item, prefix)
            return
        if not isinstance(node, dict):
            return

        # A field descriptor may itself contain nested properties.
        direct = next((node.get(k) for k in ("path", "field", "name", "key")
                       if isinstance(node.get(k), str) and node.get(k).strip()), None)
        own = _join(prefix, direct) if direct else prefix
        if direct:
            add(own)
        descended = False
        for key in CONTAINER_KEYS:
            if key in node and isinstance(node[key], (dict, list)):
                descended = True
                child = node[key]
                child_prefix = own if key == "output_contract" else own
                if isinstance(child, dict):
                    for name, spec in child.items():
                        if isinstance(spec, dict):
                            # The mapping key is the field name; descriptor name
                            # must not replace it with a human-readable title.
                            add(_join(child_prefix, name))
                            walk(spec, _join(child_prefix, name))
                        else:
                            walk(spec, _join(child_prefix, name))
                else:
                    walk(child, child_prefix)
        required = node.get("required")
        if isinstance(required, list):
            descended = True
            for name in required:
                if isinstance(name, str):
                    add(_join(own, name))
        if direct or descended:
            return

        # Plain mapping: keys are output fields; scalar values are descriptions.
        for key, value in node.items():
            if key in METADATA_KEYS or key.startswith("$"):
                continue
            path = _join(prefix, key)
            if isinstance(value, (dict, list)):
                add(path)
                walk(value, path)
            else:
                add(path)

    walk(contract)
    clean = []
    for path in paths:
        # Parent containers are represented by their descendants when possible.
        if any(other != path and other.startswith(path + ".") for other in paths):
            continue
        if path not in clean:
            clean.append(path)
    return clean


def set_path(target, dotted, value, overwrite=False):
    parts = dotted.split(".")
    cursor = target
    for part in parts[:-1]:
        existing = cursor.get(part)
        if not isinstance(existing, dict):
            if existing is not None and not overwrite:
                raise ValueError(f"contract 路径冲突: {dotted}")
            existing = {}
            cursor[part] = existing
        cursor = existing
    leaf = parts[-1]
    if overwrite or leaf not in cursor:
        cursor[leaf] = copy.deepcopy(value)


def deep_merge(target, updates):
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_merge(target[key], value)
        else:
            target[key] = copy.deepcopy(value)
    return target


def missing_value(value):
    if value is None or value == PLACEHOLDER:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() == PLACEHOLDER
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def get_path(target, dotted):
    cursor = target
    for part in dotted.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor


def initial_result(case, task_path):
    cid = case_identifier(case)
    result = {
        "case_id": cid,
        "status": "partial",
        "synthetic_notice": "若处理合成示例：synthetic, illustrative；不代表真实研究结论。",
        "review": PLACEHOLDER,
        "screening": PLACEHOLDER,
        "search_strategy": PLACEHOLDER,
        "evidence_matrix": PLACEHOLDER,
        "quality_assessments": PLACEHOLDER,
        "claims": PLACEHOLDER,
        "conflicts": PLACEHOLDER,
        "research_gaps": PLACEHOLDER,
        "uncertainty": ["初始化时尚未完成筛选、质量评价与证据综合；当前结果不可视为 complete。"],
        "limitations": ["仅已创建 partial 保底结果；必须完成双人筛选、必要仲裁及最终校验。"],
        "sources": [],
        "validation_errors": [],
        "input": {"case_json": "/input/case.json", "task_md": str(task_path)},
    }
    contract = case.get("output_contract", [])
    fields = extract_contract_fields(contract)
    for path in fields:
        if path == "case_id":
            continue
        # A nested contract path may extend a canonical placeholder such as
        # review.__PENDING__. Replace placeholders/containers as needed rather
        # than failing on a scalar parent; initialization has no user results
        # to overwrite at this stage.
        set_path(result, path, PLACEHOLDER, overwrite=True)
    return result, fields


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args(argv)
    try:
        case_path = Path(args.case)
        task_path = Path(args.task)
        if not case_path.is_file() or not task_path.is_file():
            raise ValueError("必须提供实际存在的 case.json 与 task.md")
        case = load_json(case_path)
        output = Path(args.output_dir)
        work = Path(args.work_dir)
        output.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True, exist_ok=True)
        result, fields = initial_result(case, task_path)
        result["input"]["case_json"] = str(case_path)
        write_json(output / "result.json", result)
        write_json(work / "contract_fields.json", {"case_id": result["case_id"], "fields": fields})
        print(json.dumps({"status": "partial", "result": str(output / "result.json"),
                          "contract_fields": fields}, ensure_ascii=False))
        return 0
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
