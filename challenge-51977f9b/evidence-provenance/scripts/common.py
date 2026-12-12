#!/usr/bin/env python3
"""evidence-provenance 的共享标准库工具；不处理科研事实。"""

import json
import os
import tempfile
from pathlib import Path


class ToolError(Exception):
    """可预期、应向调用者报告的输入或运行错误。"""


def load_json(path, label="JSON"):
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ToolError(f"无法读取 {label} {p}: {exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ToolError(f"{label} 不是合法 JSON: {p}:{exc.lineno}:{exc.colno}: {exc.msg}") from exc


def write_json(path, value):
    """以 UTF-8 原子写入 JSON；失败时保留原文件。"""
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_name, p)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise ToolError(f"无法写入 JSON {p}: {exc}") from exc


def write_text(path, text):
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ToolError(f"无法写入文本 {p}: {exc}") from exc


def _add_field(fields, value):
    if isinstance(value, str) and value.strip():
        name = value.strip()
        if name not in fields:
            fields.append(name)


def extract_contract_fields(contract):
    """提取列表、字段规范对象、JSON Schema 及任意嵌套包装中的字段。

    返回 (有序字段列表, 警告列表)。不会把普通 description/name 元数据误认为字段；
    非空但完全无法识别的结构会产生警告，最终校验据此拒绝 complete。
    """
    fields = []
    warnings = []
    if contract is None or contract == {} or contract == []:
        return fields, warnings

    field_containers = {
        "fields", "required", "required_fields", "output_fields",
        "result_fields", "columns", "field_list",
    }
    wrappers = {"output_contract", "contract", "result", "output", "schema", "sections"}
    spec_keys = {"type", "description", "required", "properties", "items", "format", "default"}
    scalar_types = {"string", "array", "object", "number", "integer", "boolean", "null", "any"}
    visited = set()

    def visit(node, path, in_field_list=False):
        if id(node) in visited and isinstance(node, (dict, list)):
            warnings.append(f"{path}: 检测到重复/循环引用，已跳过重复分支")
            return
        if isinstance(node, (dict, list)):
            visited.add(id(node))
        if isinstance(node, str):
            if in_field_list:
                _add_field(fields, node)
            return
        if isinstance(node, list):
            for index, item in enumerate(node):
                visit(item, f"{path}[{index}]", in_field_list=in_field_list)
            return
        if not isinstance(node, dict):
            warnings.append(f"{path}: 不支持的契约值类型 {type(node).__name__}")
            return

        # 常见单字段规范：{"name": "...", "type": "..."}。
        direct_name = node.get("field", node.get("name", node.get("key")))
        if isinstance(direct_name, str) and (in_field_list or spec_keys.intersection(node)):
            _add_field(fields, direct_name)
            return

        handled = set()
        for key in field_containers:
            if key in node:
                handled.add(key)
                visit(node[key], f"{path}.{key}", in_field_list=True)

        # JSON Schema properties 的键就是字段名。
        properties = node.get("properties")
        if isinstance(properties, dict):
            handled.add("properties")
            for key, spec in properties.items():
                # 仅当前 properties 层是结果字段；字段内部对象的属性不是顶层键。
                _add_field(fields, key)

        # 支持 {"review": {"type": "string"}, "custom": "string"} 形式。
        for key, value in node.items():
            if key in handled or key in wrappers or key in spec_keys:
                continue
            if isinstance(value, dict) and spec_keys.intersection(value):
                _add_field(fields, key)
                handled.add(key)
            elif isinstance(value, str) and value.strip().lower() in scalar_types:
                _add_field(fields, key)
                handled.add(key)

        # 继续查看未知包装，确保嵌套自定义字段不会被静默遗漏。
        for key, value in node.items():
            if key in handled or key in spec_keys:
                continue
            if isinstance(value, (dict, list)):
                child_is_fields = key in wrappers and isinstance(value, list)
                visit(value, f"{path}.{key}", in_field_list=child_is_fields)

    visit(contract, "output_contract", in_field_list=isinstance(contract, list))
    if contract and not fields:
        warnings.append("output_contract 非空但未识别出字段；请改为字段名列表、字段规范或 JSON Schema properties")
    return fields, warnings


def as_list(value):
    return value if isinstance(value, list) else []


def json_brief(value, limit=500):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= limit else text[: limit - 1] + "…"
