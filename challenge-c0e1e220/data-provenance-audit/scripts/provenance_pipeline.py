#!/usr/bin/env python3
"""Reproducible upstream CSV/SQLite provenance and cleaning audit.

Standard library only.  This program deliberately performs no inferential tests.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import statistics
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

DATA_SUFFIXES = {".csv", ".sqlite", ".sqlite3", ".db"}
DEFAULT_MISSING = {"", "NA", "N/A", "null", "NULL", "None", "NaN", "nan"}
NON_INFERENCE_FIELDS = ("hypothesis_test", "effect_size", "confidence_interval")
CONTRACT_CONTAINER_KEYS = {
    "required_fields", "required", "fields", "properties", "schema", "outputs",
    "description", "version", "type", "title", "$schema", "additionalProperties",
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, help="Directory containing case.json and task.md")
    parser.add_argument("--work-dir", required=True, help="Directory for intermediate text state")
    parser.add_argument("--output-dir", required=True, help="Directory for final audit artifacts")
    parser.add_argument("--source", action="append", default=[], help="Override source path; repeatable")
    return parser.parse_args(argv)


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def exception_record(code, message, path=None, relation=None):
    record = {"code": code, "message": str(message)}
    if path is not None:
        record["path"] = str(path)
    if relation is not None:
        record["relation"] = relation
    return record


def base_result(case_id="unknown"):
    not_applicable = {
        "status": "not_applicable",
        "reason": "本技能仅执行上游数据溯源、质量与清洗审计，不选择或执行统计推断。",
    }
    return {
        "case_id": case_id,
        "status": "partial",
        "sources": [],
        "input_documents": [],
        "uncertainty": [],
        "exceptions": [],
        "limitations": [],
        "change_records": [],
        "cleaning": {},
        "descriptive": {},
        "hypothesis_test": dict(not_applicable),
        "effect_size": dict(not_applicable),
        "confidence_interval": dict(not_applicable),
        "interpretation": "尚未完成数据质量审计。",
        "datasets": [],
        "reconciliations": [],
        "artifacts": {},
    }


def save_state(result, work_dir, output_dir):
    write_json(Path(work_dir) / "run_state.json", {
        "case_id": result.get("case_id"), "status": result.get("status")
    })
    write_json(Path(output_dir) / "result.json", result)


def unique_append(items, value):
    if value not in items:
        items.append(value)


def contract_fields(contract):
    """Extract field names from common contract shapes without inventing values."""
    names = []

    def add(name):
        if isinstance(name, str) and name and name not in names:
            names.append(name)

    def visit(node, direct=False):
        if isinstance(node, list):
            for item in node:
                if isinstance(item, str):
                    add(item)
                elif isinstance(item, dict):
                    add(item.get("name") or item.get("field") or item.get("key"))
        elif isinstance(node, dict):
            for key in ("required_fields", "required"):
                if key in node:
                    visit(node[key])
            for key in ("fields", "outputs"):
                value = node.get(key)
                if isinstance(value, dict):
                    for name in value:
                        add(name)
                elif isinstance(value, list):
                    visit(value)
            properties = node.get("properties")
            if isinstance(properties, dict):
                for name in properties:
                    add(name)
            if isinstance(node.get("schema"), (dict, list)):
                visit(node["schema"])
            if direct:
                for key, value in node.items():
                    if key not in CONTRACT_CONTAINER_KEYS and isinstance(value, (str, dict)):
                        add(key)

    visit(contract, direct=True)
    return names


def load_output_contract(case, input_dir):
    """Load an inline contract or a case-relative/external contract document."""
    contract = case.get("output_contract", {})
    if isinstance(contract, dict) and contract:
        return contract
    if isinstance(contract, str) and contract.strip():
        path = Path(contract)
        if not path.is_absolute():
            path = input_dir / path
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError("output_contract 文件顶层必须是对象。")
        return value
    path = input_dir / "output_contract.json"
    if path.is_file():
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError("output_contract.json 顶层必须是对象。")
        return value
    return {}


def source_specs(case, input_dir, overrides):
    specs = []
    raw_sources = overrides if overrides else case.get("sources", case.get("materials", []))
    if isinstance(raw_sources, dict):
        raw_sources = list(raw_sources.values())
    if raw_sources:
        if not isinstance(raw_sources, list):
            raw_sources = [raw_sources]
        for item in raw_sources:
            if isinstance(item, str):
                item = {"path": item}
            if not isinstance(item, dict):
                continue
            raw_path = item.get("path") or item.get("file")
            if not raw_path:
                continue
            path = Path(raw_path)
            if not path.is_absolute():
                path = input_dir / path
            specs.append({
                "path": str(path.resolve()), "dataset": item.get("dataset"),
                "tables": item.get("tables") if isinstance(item.get("tables"), list) else None,
            })
    else:
        for path in sorted(input_dir.rglob("*")):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in DATA_SUFFIXES:
                continue
            specs.append({"path": str(path.resolve()), "dataset": None, "tables": None})
    unique = []
    seen = set()
    for spec in specs:
        if spec["path"] not in seen:
            seen.add(spec["path"])
            unique.append(spec)
    return unique


def missing_tokens(case):
    tokens = set(DEFAULT_MISSING)
    configured = case.get("missing_tokens", [])
    constraints = case.get("constraints") if isinstance(case.get("constraints"), dict) else {}
    if isinstance(constraints.get("missing_tokens"), list):
        configured = list(configured) + constraints["missing_tokens"] if isinstance(configured, list) else configured
    if isinstance(configured, list):
        tokens.update(str(value) for value in configured)
    return tokens


def is_missing(value, tokens):
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and value.strip() in tokens


def decimal_value(value, tokens):
    if is_missing(value, tokens) or isinstance(value, (bool, bytes)):
        return None
    try:
        if isinstance(value, Decimal):
            number = value
        elif isinstance(value, (int, float)):
            number = Decimal(str(value))
        elif isinstance(value, str):
            number = Decimal(value.strip())
        else:
            return None
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def display_value(value, tokens):
    if is_missing(value, tokens):
        return ""
    if isinstance(value, bytes):
        return "hex:" + value.hex()
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def raw_key(rows):
    return tuple((type(value).__name__, repr(value)) for value in rows)


def comparison_value(value, tokens):
    if is_missing(value, tokens):
        return ("missing", None)
    number = decimal_value(value, tokens)
    if number is not None:
        if number == 0:
            return ("number", "0")
        return ("number", format(number.normalize(), "f"))
    if isinstance(value, bytes):
        return ("bytes", value.hex())
    return (type(value).__name__, str(value))


def unique_headers(headers, width):
    headers = [str(value).strip() for value in headers]
    headers.extend("" for _ in range(width - len(headers)))
    used = set()
    result = []
    for index, header in enumerate(headers):
        candidate = header or "column_%d" % (index + 1)
        base = candidate
        suffix = 2
        while candidate in used:
            candidate = "%s__%d" % (base, suffix)
            suffix += 1
        used.add(candidate)
        result.append(candidate)
    return result


def read_csv_source(spec, tokens):
    path = Path(spec["path"])
    raw = path.read_bytes()
    encoding = None
    decode_warning = None
    encodings = ("utf-8-sig", "utf-8", "gb18030") if raw.startswith(b"\xef\xbb\xbf") else ("utf-8", "gb18030", "utf-8-sig")
    for candidate in encodings:
        try:
            text = raw.decode(candidate)
            encoding = candidate
            break
        except UnicodeDecodeError:
            continue
    if encoding is None:
        encoding = "utf-8"
        text = raw.decode("utf-8", errors="replace")
        decode_warning = "严格解码均失败，已用 UTF-8 replacement；替换字符可能损失信息。"
    try:
        dialect = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    records = list(reader)
    if not records:
        raise ValueError("CSV 没有标题或数据记录。")
    width = max([len(records[0])] + [len(row) for row in records[1:]])
    if width == 0:
        raise ValueError("CSV 没有可用列。")
    columns = unique_headers(records[0], width)
    rows = [list(row) + [""] * (width - len(row)) for row in records[1:]]
    warnings = []
    if decode_warning:
        warnings.append(decode_warning)
    if delimiter == ",":
        try:
            csv.Sniffer().sniff(text[:65536], delimiters=",;\t|")
        except csv.Error:
            warnings.append("分隔符嗅探失败，已回退为逗号。")
    if len(set(str(value).strip() for value in records[0])) != len(records[0]) or any(not str(v).strip() for v in records[0]):
        warnings.append("标题为空或重复，已生成唯一安全列名；原行值未改。")
    if any(len(row) > len(records[0]) for row in records[1:]):
        warnings.append("部分记录宽于标题，已补充 extra/column 列名以保留全部值。")
    dataset = {
        "name": spec.get("dataset") or path.stem,
        "source_path": str(path), "relation": path.name, "kind": "csv",
        "columns": columns, "rows": rows,
        "schema": [{"name": name, "declared_type": None} for name in columns],
        "encoding": encoding, "delimiter": delimiter, "warnings": warnings,
    }
    return dataset


def quote_identifier(identifier):
    return '"' + str(identifier).replace('"', '""') + '"'


def sqlite_cell(value):
    # BLOBs remain distinguishable and auditable without emitting binary JSON.
    if isinstance(value, bytes):
        return "hex:" + value.hex()
    return value


def read_sqlite_source(spec, tokens):
    path = Path(spec["path"])
    uri = "file:%s?mode=ro" % quote(str(path.resolve()), safe="/")
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.execute("PRAGMA query_only = ON")
        inventory_rows = connection.execute(
            "SELECT name, type FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        inventory = []
        datasets = []
        selected = set(spec["tables"]) if spec.get("tables") is not None else None
        for table_name, object_type in inventory_rows:
            table_info = []
            if object_type == "table":
                pragma_sql = "PRAGMA table_info(%s)" % quote_identifier(table_name)
                table_info = [
                    {"name": row[1], "declared_type": row[2], "not_null": bool(row[3]),
                     "primary_key_position": row[5]}
                    for row in connection.execute(pragma_sql).fetchall()
                ]
            inventory.append({"name": table_name, "type": object_type, "columns": table_info})
            if object_type != "table" or (selected is not None and table_name not in selected):
                continue
            sql = "SELECT * FROM %s" % quote_identifier(table_name)
            cursor = connection.execute(sql)
            columns = [item[0] for item in cursor.description or []]
            if not columns:
                continue
            rows = [[sqlite_cell(value) for value in row] for row in cursor.fetchall()]
            type_by_name = {item["name"]: item["declared_type"] for item in table_info}
            datasets.append({
                "name": spec.get("dataset") or table_name,
                "source_path": str(path), "relation": table_name, "kind": "sqlite",
                "columns": columns, "rows": rows,
                "schema": [{"name": name, "declared_type": type_by_name.get(name)} for name in columns],
                "encoding": None, "delimiter": None, "warnings": [],
            })
        if selected is not None:
            present = {item["name"] for item in inventory}
            missing = sorted(selected - present)
            if missing:
                raise ValueError("声明的 SQLite 表不存在: " + ", ".join(missing))
        if not datasets:
            raise ValueError("SQLite 没有选定且具列的可读表。")
        return datasets, inventory
    finally:
        connection.close()


def quantile(sorted_values, probability):
    if not sorted_values:
        return None
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return sorted_values[lower] * (1 - fraction) + sorted_values[upper] * fraction


def remove_duplicates_configured(case):
    drop_values = {"drop", "drop_beyond_first", "remove", "exclude", "deduplicate",
                   "removed_extra_occurrences"}
    if str(case.get("duplicate_policy", "")).lower() in drop_values:
        return True
    for key in ("constraints", "policy", "cleaning_policy"):
        section = case.get(key)
        if not isinstance(section, dict):
            continue
        if section.get("remove_exact_duplicates") is True:
            return True
        if str(section.get("duplicate_policy", "")).lower() in drop_values:
            return True
    return False


def profile_dataset(dataset, case, tokens):
    rows = dataset["rows"]
    columns = dataset["columns"]
    groups = {}
    for index, row in enumerate(rows):
        groups.setdefault(raw_key(row), []).append(index)
    duplicate_groups = [indices for indices in groups.values() if len(indices) > 1]
    duplicate_indices = {index for indices in duplicate_groups for index in indices[1:]}
    involved = sum(len(indices) for indices in duplicate_groups)
    remove = remove_duplicates_configured(case)
    kept_indices = [index for index in range(len(rows)) if not (remove and index in duplicate_indices)]

    units = case.get("units") if isinstance(case.get("units"), dict) else {}
    if isinstance(case.get("field_units"), dict):
        units = {**units, **case["field_units"]}
    fields = []
    outlier_fields_by_index = {index: [] for index in kept_indices}
    for column_index, name in enumerate(columns):
        raw_values = [row[column_index] for row in rows]
        values = [rows[index][column_index] for index in kept_indices]
        missing_count = sum(is_missing(value, tokens) for value in values)
        non_missing = [value for value in values if not is_missing(value, tokens)]
        numeric = [decimal_value(value, tokens) for value in non_missing]
        numeric = [value for value in numeric if value is not None]
        if not non_missing:
            inferred = "all_missing"
        elif len(numeric) == len(non_missing):
            inferred = "numeric"
        elif numeric:
            inferred = "mixed"
        else:
            inferred = "text"
        documented_unit = units.get(name)
        stat = {
            "field": name,
            "unit": documented_unit if isinstance(documented_unit, str) and documented_unit else None,
            "unit_status": "documented" if isinstance(documented_unit, str) and documented_unit else "undocumented",
            "raw_row_count": len(rows), "analyzed_row_count": len(kept_indices),
            "missing_count": missing_count,
            "missing_count_before_duplicate_policy": sum(is_missing(value, tokens) for value in raw_values),
            "non_missing_count": len(non_missing),
            "missing_fraction": (missing_count / len(values)) if values else None,
            "inferred_type": inferred, "numeric_count": len(numeric),
        }
        if numeric:
            floats = [float(value) for value in numeric]
            ordered = sorted(floats)
            q1 = quantile(ordered, 0.25)
            q3 = quantile(ordered, 0.75)
            iqr = q3 - q1
            lower = q1 - 1.5 * iqr
            upper = q3 + 1.5 * iqr
            stat.update({
                "n": len(floats), "mean": statistics.fmean(floats),
                "median": statistics.median(floats), "minimum": min(floats),
                "maximum": max(floats),
                "sample_sd": statistics.stdev(floats) if len(floats) >= 2 else None,
                "q1": q1, "q3": q3, "iqr": iqr,
                "outlier_lower_fence": lower, "outlier_upper_fence": upper,
            })
            outlier_count = 0
            for original_index in kept_indices:
                value = rows[original_index][column_index]
                number = decimal_value(value, tokens)
                if number is not None and (float(number) < lower or float(number) > upper):
                    outlier_fields_by_index[original_index].append(name)
                    outlier_count += 1
            stat["outlier_count"] = outlier_count
        else:
            stat.update({
                "n": 0, "mean": None, "median": None,
                "minimum": None, "maximum": None, "sample_sd": None,
                "q1": None, "q3": None, "iqr": None,
                "outlier_lower_fence": None, "outlier_upper_fence": None, "outlier_count": 0,
            })
            stat["unique_non_missing_count"] = len({display_value(value, tokens) for value in non_missing})
        fields.append(stat)

    duplicate_summary = {
        "group_count": len(duplicate_groups),
        "involved_row_count": involved,
        "extra_rows": len(duplicate_indices),
        "policy": "removed_extra_occurrences" if remove else "retained",
        "removed_row_count": len(duplicate_indices) if remove else 0,
        "raw_row_count": len(rows), "analyzed_row_count": len(kept_indices),
    }
    cleaning = {
        "dataset": dataset["name"], "relation": dataset["relation"],
        "source_path": dataset["source_path"], "exact_duplicates": duplicate_summary,
        "missing_policy": "blank_in_cleaned_csv_and_excluded_from_numeric_stats_never_zero",
        "outlier_policy": "flag_only_1.5_iqr_never_deleted",
        "outlier_flag_count": sum(len(value) for value in outlier_fields_by_index.values()),
    }
    return {
        "fields": fields, "cleaning": cleaning, "kept_indices": kept_indices,
        "duplicate_indices": duplicate_indices, "outliers": outlier_fields_by_index,
    }


def safe_filename(value):
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return (value or "dataset")[:60]


def write_cleaned(dataset, profile, output_dir, tokens, primary, sequence):
    if primary:
        filename = "cleaned.csv"
    else:
        filename = "cleaned_%03d_%s.csv" % (sequence, safe_filename(dataset["relation"]))
    path = output_dir / filename
    qa_headers = unique_headers(dataset["columns"] + ["__source_row__", "__exact_duplicate__", "__outlier_fields__"], len(dataset["columns"]) + 3)[-3:]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(dataset["columns"] + qa_headers)
        for index in profile["kept_indices"]:
            row = [display_value(value, tokens) for value in dataset["rows"][index]]
            writer.writerow(row + [
                str(index + 1), "true" if index in profile["duplicate_indices"] else "false",
                ";".join(profile["outliers"].get(index, [])),
            ])
    return str(path)


def reconcile_datasets(datasets, tokens):
    results = []
    csv_datasets = [item for item in datasets if item["kind"] == "csv"]
    sqlite_datasets = [item for item in datasets if item["kind"] == "sqlite"]
    for left in csv_datasets:
        for right in sqlite_datasets:
            if set(left["columns"]) != set(right["columns"]) or not left["columns"]:
                continue
            left_counter = Counter(
                tuple(comparison_value(value, tokens) for value in row) for row in left["rows"]
            )
            right_counter = Counter()
            for row in right["rows"]:
                by_name = dict(zip(right["columns"], row))
                right_counter[tuple(comparison_value(by_name[name], tokens) for name in left["columns"])] += 1
            shared = sum((left_counter & right_counter).values())
            left_only = sum((left_counter - right_counter).values())
            right_only = sum((right_counter - left_counter).values())
            match = left_counter == right_counter
            results.append({
                "csv": left["source_path"], "sqlite": right["source_path"],
                "sqlite_table": right["relation"], "dataset_basis": "identical_column_name_set",
                "candidate_same_dataset": True, "status": "match" if match else "mismatch",
                "csv_raw_rows": len(left["rows"]), "sqlite_raw_rows": len(right["rows"]),
                "shared_row_multiplicity": shared, "csv_only_rows": left_only,
                "sqlite_only_rows": right_only,
                "normalization": "缺失标记统一；数值及数值 TEXT 以十进制规范值比较；行按多重集合比较，列按 CSV 列序对齐。",
                "explanation": "规范化后行多重集合一致。" if match else "规范化后仍有行计数或内容差异；不能声称两个来源一致。",
            })
    return results


def svg_report(dataset_profiles):
    entries = []
    for dataset_name, profile in dataset_profiles:
        for field in profile["fields"]:
            entries.append((dataset_name, field))
    width = 960
    row_height = 46
    height = max(150, 100 + row_height * len(entries))
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (width, height, width, height),
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:Arial,"PingFang SC",sans-serif;fill:#17202a}.h{font-size:20px;font-weight:bold}.s{font-size:12px}.n{font-size:11px;fill:#4d5656}</style>',
        '<text x="24" y="32" class="h">Data quality: missing fraction and IQR outlier count</text>',
        '<text x="24" y="54" class="n">Bars show missing fraction (0–1); labels preserve documented units only.</text>',
    ]
    if not entries:
        parts.append('<text x="24" y="90" class="s">No analyzable fields / 无可用字段</text>')
    for index, (dataset_name, field) in enumerate(entries):
        y = 82 + index * row_height
        fraction = field.get("missing_fraction")
        fraction = max(0.0, min(1.0, fraction)) if fraction is not None else 0.0
        label = "%s / %s" % (dataset_name, field["field"])
        if field.get("unit"):
            label += " [%s]" % field["unit"]
        missing_text = "n/a" if field.get("missing_fraction") is None else "%.1f%%" % (fraction * 100)
        parts.extend([
            '<text x="24" y="%d" class="s">%s</text>' % (y + 11, xml_escape(label)),
            '<rect x="390" y="%d" width="360" height="16" fill="#ecf0f1"/>' % y,
            '<rect x="390" y="%d" width="%.2f" height="16" fill="#5b8ff9"/>' % (y, 360 * fraction),
            '<text x="765" y="%d" class="s">missing %s; outliers %d</text>' % (y + 12, missing_text, field.get("outlier_count", 0)),
        ])
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def markdown_report(result, source_ledger, quality_ledger, change_ledger):
    lines = [
        "# 上游数据溯源与清洗审计报告", "",
        "- case_id：`%s`" % result["case_id"],
        "- 状态：**%s**" % result["status"],
        "- 范围：来源、结构、缺失、精确重复、1.5×IQR 异常值与清洗变更；不执行统计检验。", "",
        "## 来源与 SHA256", "",
        "| 来源 | 关系 | 类型 | 原始行数 | SHA256 | 状态 |", "|---|---|---|---:|---|---|",
    ]
    if source_ledger:
        for item in source_ledger:
            lines.append("| %s | %s | %s | %s | `%s` | %s |" % (
                item.get("path", ""), item.get("relation", ""), item.get("kind", ""),
                item.get("raw_row_count", ""), item.get("sha256", ""), item.get("status", "")))
    else:
        lines.append("| 无 | 无 | 无 | 0 | 无 | failed |")
    lines.extend(["", "## 数据集与描述统计", ""])
    for dataset in result.get("datasets", []):
        lines.extend([
            "### %s / %s" % (dataset["name"], dataset["relation"]), "",
            "原始 %d 行，分析 %d 行；精确重复额外行 %d，策略 `%s`。" % (
                dataset["raw_row_count"], dataset["analyzed_row_count"],
                dataset["cleaning"]["exact_duplicates"]["extra_rows"],
                dataset["cleaning"]["exact_duplicates"]["policy"]), "",
            "| 字段 | 单位 | 类型 | 缺失 | 数值 n | 均值 | Q1 | Q3 | 异常值 |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|",
        ])
        for field in dataset["fields"]:
            unit = field["unit"] if field["unit"] is not None else "未记录"
            mean = "n/a" if field.get("mean") is None else "%.6g" % field["mean"]
            q1 = "n/a" if field.get("q1") is None else "%.6g" % field["q1"]
            q3 = "n/a" if field.get("q3") is None else "%.6g" % field["q3"]
            lines.append("| %s | %s | %s | %d | %d | %s | %s | %s | %d |" % (
                field["field"], unit, field["inferred_type"], field["missing_count"],
                field.get("numeric_count", 0), mean, q1, q3, field.get("outlier_count", 0)))
        lines.append("")
    lines.extend(["## CSV / SQLite 候选同数据集对照", ""])
    if result.get("reconciliations"):
        for item in result["reconciliations"]:
            lines.append("- `%s`：CSV %d 行，SQLite 表 `%s` %d 行；CSV 独有 %d，SQLite 独有 %d。%s" % (
                item["status"], item["csv_raw_rows"], item["sqlite_table"], item["sqlite_raw_rows"],
                item["csv_only_rows"], item["sqlite_only_rows"], item["explanation"]))
    else:
        lines.append("未识别到列名集合相同的 CSV/SQLite 候选同数据集。")
    lines.extend(["", "## 质量与变更", ""])
    for item in quality_ledger:
        lines.append("- **%s** `%s`：%s" % (item.get("severity", "info"), item.get("code", ""), item.get("message", "")))
    for item in change_ledger:
        lines.append("- %s / %s：%s" % (item.get("relation", ""), item.get("action", ""), item.get("details", "")))
    lines.extend(["", "## 异常、不确定性与限制", ""])
    for item in result.get("exceptions", []):
        lines.append("- 异常 `%s`：%s" % (item.get("code", ""), item.get("message", "")))
    for item in result.get("uncertainty", []):
        lines.append("- 不确定性：%s" % item)
    for item in result.get("limitations", []):
        lines.append("- 限制：%s" % item)
    lines.extend(["", "## 解释", "", result.get("interpretation", ""), "",
                  "假设检验、效应量和置信区间均为 `not_applicable`；本报告不提供统计显著性或因果结论。", ""])
    return "\n".join(lines)


def apply_output_contract(result, contract):
    names = contract_fields(contract)
    known_defaults = {
        "cleaned_csv": result.get("artifacts", {}).get("primary_cleaned_csv"),
        "source_ledger": result.get("artifacts", {}).get("sources"),
        "quality_ledger": result.get("artifacts", {}).get("quality"),
        "change_ledger": result.get("artifacts", {}).get("changes"),
        "report": result.get("artifacts", {}).get("report"),
        "visualization": result.get("artifacts", {}).get("visualization"),
        "changes": result.get("change_records"),
    }
    unknown = []
    for name in names:
        if name not in result and name in known_defaults:
            result[name] = known_defaults[name]
        elif name not in result:
            result[name] = None
            unknown.append(name)
    for name in unknown:
        unique_append(result["limitations"], "输出合同字段 `%s` 没有诚实、已实现的映射，已保留为 null；未编造内容。" % name)
    return unknown


def finalize_status(result, no_data=False, degraded=False, unknown_fields=None):
    if no_data:
        result["status"] = "failed"
    elif degraded or unknown_fields:
        result["status"] = "partial"
    else:
        result["status"] = "complete"


def run(args):
    input_dir = Path(args.input_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    result = base_result()
    save_state(result, work_dir, output_dir)  # partial exists before parsing external inputs

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层必须是对象。")
        task_text = task_path.read_text(encoding="utf-8")
        output_contract = load_output_contract(case, input_dir)
        result["case_id"] = case.get("case_id") or case.get("id") or "unknown"
        result["input_documents"] = [
            {"path": str(case_path), "sha256": sha256_file(case_path)},
            {"path": str(task_path), "sha256": sha256_file(task_path)},
        ]
        result["task_context"] = {"characters": len(task_text), "used_for_official_answers": False}
        save_state(result, work_dir, output_dir)  # early case-aware partial checkpoint
    except Exception as exc:
        result["status"] = "failed"
        result["exceptions"].append(exception_record("input_contract_unreadable", exc))
        result["limitations"].append("无法读取 case.json/task.md，未执行来源分析。")
        result["interpretation"] = "输入合同不可读，无法完成审计。"
        write_text(output_dir / "report.md", markdown_report(result, [], [], []))
        write_text(output_dir / "quality.svg", svg_report([]))
        save_state(result, work_dir, output_dir)
        return 2

    tokens = missing_tokens(case)
    specs = source_specs(case, input_dir, args.source)
    if not specs:
        result["exceptions"].append(exception_record("no_supported_sources", "未发现或声明 CSV/SQLite 来源。"))
    source_ledger = []
    quality_ledger = []
    change_ledger = []
    datasets = []
    degraded = False

    for spec in specs:
        path = Path(spec["path"])
        base = {"path": str(path), "kind": path.suffix.lower().lstrip("."), "dataset": spec.get("dataset")}
        try:
            base["sha256"] = sha256_file(path)
        except Exception as exc:
            base.update({"sha256": None, "status": "failed"})
            source_ledger.append(base)
            result["exceptions"].append(exception_record("source_hash_failed", exc, path))
            degraded = True
            continue
        try:
            if path.suffix.lower() == ".csv":
                dataset = read_csv_source(spec, tokens)
                datasets.append(dataset)
                base.update({
                    "status": "read", "relation": dataset["relation"],
                    "raw_row_count": len(dataset["rows"]), "schema": dataset["schema"],
                    "encoding": dataset["encoding"], "delimiter": dataset["delimiter"],
                })
                source_ledger.append(base)
                for warning in dataset["warnings"]:
                    quality_ledger.append({"severity": "warning", "code": "csv_decode_or_structure", "path": str(path), "message": warning})
            elif path.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
                sqlite_datasets, inventory = read_sqlite_source(spec, tokens)
                datasets.extend(sqlite_datasets)
                base.update({
                    "status": "read", "kind": "sqlite", "relation": "database",
                    "raw_row_count": sum(len(item["rows"]) for item in sqlite_datasets),
                    "schema": inventory,
                    "tables_read": [{"name": item["relation"], "raw_row_count": len(item["rows"])} for item in sqlite_datasets],
                })
                source_ledger.append(base)
            else:
                raise ValueError("不支持的来源扩展名；仅支持 CSV/SQLite。")
        except Exception as exc:
            base.update({"status": "failed"})
            source_ledger.append(base)
            result["exceptions"].append(exception_record("source_read_failed", exc, path))
            quality_ledger.append({"severity": "error", "code": "source_read_failed", "path": str(path), "message": str(exc)})
            degraded = True

    result["sources"] = source_ledger
    save_state(result, work_dir, output_dir)  # hashes/errors survive later failures

    required_columns = []
    if isinstance(case.get("constraints"), dict) and isinstance(case["constraints"].get("required_columns"), list):
        required_columns = [str(value) for value in case["constraints"]["required_columns"]]
    for dataset in datasets:
        missing_columns = sorted(set(required_columns) - set(dataset["columns"]))
        if missing_columns:
            degraded = True
            message = "数据集 %s 缺少必需列：%s" % (dataset["name"], ", ".join(missing_columns))
            result["exceptions"].append(exception_record("required_columns_missing", message, dataset["source_path"], dataset["relation"]))
            quality_ledger.append({"severity": "error", "code": "required_columns_missing", "path": dataset["source_path"], "message": message})
        if not dataset["rows"]:
            degraded = True
            quality_ledger.append({"severity": "error", "code": "empty_dataset", "path": dataset["source_path"], "message": "数据集只有结构、没有数据行。"})

    profiles = []
    dataset_profiles_for_svg = []
    total_rows = sum(len(dataset["rows"]) for dataset in datasets)
    primary_index = 0
    for index, dataset in enumerate(datasets):
        if dataset["kind"] == "csv":
            primary_index = index
            break
    if case.get("primary_dataset"):
        for index, dataset in enumerate(datasets):
            if case["primary_dataset"] in {dataset["name"], dataset["relation"]}:
                primary_index = index
                break

    for index, dataset in enumerate(datasets):
        profile = profile_dataset(dataset, case, tokens)
        cleaned_path = write_cleaned(dataset, profile, output_dir, tokens, index == primary_index, index + 1)
        public = {
            "name": dataset["name"], "relation": dataset["relation"], "kind": dataset["kind"],
            "source_path": dataset["source_path"], "schema": dataset["schema"],
            "raw_row_count": len(dataset["rows"]), "analyzed_row_count": len(profile["kept_indices"]),
            "is_primary": index == primary_index, "cleaned_csv": cleaned_path,
            "fields": profile["fields"], "cleaning": profile["cleaning"],
            "encoding": dataset["encoding"], "delimiter": dataset["delimiter"],
        }
        profiles.append(public)
        dataset_profiles_for_svg.append(("%s [%s]" % (dataset["name"], dataset["relation"]), profile))
        change_ledger.append({
            "path": dataset["source_path"], "relation": dataset["relation"], "action": "exact_duplicate_policy",
            "details": "发现 %d 个额外精确重复行；%s。" % (
                profile["cleaning"]["exact_duplicates"]["extra_rows"],
                "按明确策略删除额外出现" if remove_duplicates_configured(case) else "未配置删除，全部保留并在 QA 列标记"),
            "removed_rows": profile["cleaning"]["exact_duplicates"]["removed_row_count"],
        })
        change_ledger.append({
            "path": dataset["source_path"], "relation": dataset["relation"], "action": "missing_and_outliers",
            "details": "缺失在 cleaned CSV 中写空且绝不填零；1.5×IQR 异常只标记不删除。",
            "outlier_flags": profile["cleaning"]["outlier_flag_count"], "cleaned_csv": cleaned_path,
        })
        for field in profile["fields"]:
            if field["unit"] is None:
                unique_append(result["limitations"], "字段 `%s` 的单位未在 case 文档中记录，unit 保持 null。" % field["field"])
            if field["missing_count"]:
                quality_ledger.append({
                    "severity": "info", "code": "missing_values", "path": dataset["source_path"],
                    "relation": dataset["relation"], "field": field["field"],
                    "count": field["missing_count"], "message": "缺失保留为空，统计排除而非填零。",
                })
            if field.get("outlier_count"):
                quality_ledger.append({
                    "severity": "info", "code": "iqr_outliers", "path": dataset["source_path"],
                    "relation": dataset["relation"], "field": field["field"],
                    "count": field["outlier_count"], "message": "1.5×IQR 异常值仅标记，未删除。",
                })

    result["datasets"] = profiles
    if profiles:
        primary = profiles[primary_index]
        result["cleaning"] = {
            "primary_dataset": primary["name"], "exact_duplicates": primary["cleaning"]["exact_duplicates"],
            "missing_policy": primary["cleaning"]["missing_policy"],
            "outlier_policy": primary["cleaning"]["outlier_policy"], "datasets": profiles,
        }
        result["descriptive"] = {"primary_dataset": primary["name"], "fields": primary["fields"], "datasets": profiles}
    result["reconciliations"] = reconcile_datasets(datasets, tokens)
    for reconciliation in result["reconciliations"]:
        quality_ledger.append({
            "severity": "info" if reconciliation["status"] == "match" else "error",
            "code": "csv_sqlite_reconciliation", "status": reconciliation["status"],
            "path": reconciliation["sqlite"], "message": reconciliation["explanation"],
        })
        if reconciliation["status"] == "mismatch":
            degraded = True
            unique_append(result["uncertainty"], "候选同数据集的 CSV 与 SQLite 内容不一致，不能选择其一作为无争议真值。")
    if any(item["kind"] == "sqlite" for item in profiles):
        unique_append(result["uncertainty"], "SQLite 数值 TEXT 仅在比较与统计时解析；原始存储类型仍保留在模式台账中。")

    primary_cleaned = profiles[primary_index]["cleaned_csv"] if profiles else None
    result["artifacts"] = {
        "primary_cleaned_csv": primary_cleaned,
        "sources": str(output_dir / "sources.jsonl"), "quality": str(output_dir / "quality.jsonl"),
        "changes": str(output_dir / "changes.jsonl"), "report": str(output_dir / "report.md"),
        "visualization": str(output_dir / "quality.svg"),
    }
    no_data = total_rows == 0
    if no_data:
        result["exceptions"].append(exception_record("no_analyzable_rows", "没有可分析的数据行；未生成虚构描述统计。"))
        result["limitations"].append("无数据行，描述统计与清洗结论不可用。")
        result["interpretation"] = "没有可分析数据，审计失败；保留来源哈希、错误与已有台账。"
    elif degraded:
        result["interpretation"] = "已完成可用材料的质量审计，但存在来源、结构或一致性限制；结论为 partial。"
    else:
        result["interpretation"] = "来源哈希、结构与描述性质量审计完成；重复和异常依合同处理，未进行统计推断。"

    result["change_records"] = change_ledger
    result["reproducibility"] = {
        "python_version": sys.version.split()[0],
        "pipeline_sha256": sha256_file(Path(__file__).resolve()),
        "random_seed": None,
        "deterministic": True,
        "invocation": "python3 /skills/weekly-skill/scripts/provenance_pipeline.py --input-dir /input --work-dir /app/work --output-dir /app/output",
    }
    unknown_fields = apply_output_contract(result, output_contract)
    finalize_status(result, no_data=no_data, degraded=degraded, unknown_fields=unknown_fields)
    write_text(output_dir / "sources.jsonl", "".join(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n" for item in source_ledger))
    write_text(output_dir / "quality.jsonl", "".join(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n" for item in quality_ledger))
    write_text(output_dir / "changes.jsonl", "".join(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n" for item in change_ledger))
    write_text(output_dir / "quality.svg", svg_report(dataset_profiles_for_svg))
    write_text(output_dir / "report.md", markdown_report(result, source_ledger, quality_ledger, change_ledger))
    save_state(result, work_dir, output_dir)
    return 2 if no_data or not specs else 0


def main(argv=None):
    args = parse_args(argv)
    try:
        return run(args)
    except Exception as exc:
        # Last-resort honest failure; preserve any earlier partial result.
        output_dir = Path(args.output_dir).resolve()
        work_dir = Path(args.work_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)
        result_path = output_dir / "result.json"
        try:
            result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else base_result()
        except Exception:
            result = base_result()
        result["status"] = "failed"
        result.setdefault("exceptions", []).append(exception_record("unrecoverable_pipeline_error", exc))
        result.setdefault("limitations", []).append("流水线发生不可恢复错误；请依据异常与已保存的部分产物诊断。")
        save_state(result, work_dir, output_dir)
        return 2


if __name__ == "__main__":
    sys.exit(main())
