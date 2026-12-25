#!/usr/bin/env python3
"""Evidence-locked scientific visualization. Standard library + numpy + matplotlib."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import sys
import traceback
from collections import Counter, defaultdict

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

VERSION = "1.0.0"
NUM_TOL_ABS = 1e-12
NUM_TOL_REL = 1e-9
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#999999"]
MISSING = {"", "na", "n/a", "nan", "null", "none", "missing", "."}
GROUP_WORDS = ["group", "species", "class", "category", "condition", "treatment", "cohort", "type", "分组", "类别", "品种", "处理", "组别"]
SCATTER_WORDS = ["scatter", "散点", "相关", "relationship", "correlation"]
LOG_WORDS = ["log", "对数", "logarith"]
DEDUP_WORDS = ["deduplicat", "remove duplicate", "去重", "删除重复", "移除重复"]


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def json_value(v):
    if v is None or isinstance(v, (str, bool, int)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v) if math.isfinite(v) else None
    return str(v)


def blank(v):
    return v is None or (isinstance(v, str) and v.strip().lower() in MISSING)


def number(v):
    if blank(v) or isinstance(v, bool):
        return None
    if isinstance(v, (int, float, np.integer, np.floating)):
        try:
            f = float(v)
            return f if math.isfinite(f) else None
        except (ValueError, TypeError, OverflowError):
            return None
    s = str(v).strip()
    # Commas are accepted only as thousands separators, never silently as decimals.
    if re.fullmatch(r"[-+]?\d{1,3}(,\d{3})+(\.\d+)?([eE][-+]?\d+)?", s):
        s = s.replace(",", "")
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except (ValueError, TypeError, OverflowError):
        return None


def placeholder(spec):
    if isinstance(spec, dict):
        typ = spec.get("type")
        if typ == "array":
            return []
        if typ == "object":
            return {}
        if typ == "boolean":
            return False
        if typ == "number":
            return None
        if typ == "string":
            return ""
        if "required" in spec and isinstance(spec["required"], list):
            return {str(k): None for k in spec["required"]}
        return None
    if isinstance(spec, list):
        return []
    return None


def preserve_contract(result, contract):
    """Retain the original contract and expose every declared field recursively.

    Supports field lists, {field: specification} maps and JSON-Schema properties.
    Contract text/specifications remain available under output_contract; placeholders
    never overwrite values produced by the run.
    """
    result["output_contract"] = contract

    def visit(target, spec):
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str) and item not in target:
                    target[item] = None
                elif isinstance(item, dict):
                    key = item.get("name", item.get("field", item.get("key")))
                    if key is not None and key not in target:
                        target[str(key)] = placeholder(item)
            return
        if not isinstance(spec, dict):
            return
        if isinstance(spec.get("properties"), dict):
            for key, sub in spec["properties"].items():
                if key not in target or target[key] is None:
                    target[key] = placeholder(sub)
                if isinstance(sub, dict) and (sub.get("type") == "object" or "properties" in sub):
                    if not isinstance(target.get(key), dict):
                        target[key] = {}
                    visit(target[key], sub)
                elif isinstance(sub, dict):
                    visit(target[key], sub)
        reserved = {"type", "description", "title", "properties", "required", "items", "$schema", "additionalProperties", "examples"}
        for key, sub in spec.items():
            if key in reserved:
                continue
            if key not in target:
                target[key] = placeholder(sub)
            if isinstance(sub, dict) and target.get(key) is None and ("properties" in sub or "required" in sub or any(isinstance(v, dict) for v in sub.values())):
                target[key] = {}
            if isinstance(sub, (dict, list)):
                if isinstance(target[key], dict) and isinstance(sub, dict):
                    visit(target[key], sub)
                elif key in {"fields", "outputs", "artifacts"}:
                    visit(target, sub)
    visit(result, contract)


def read_case(path):
    if not path or not Path(path).is_file():
        return {}, ["case.json 缺失，case_id 无法确定。"]
    try:
        with open(path, encoding="utf-8-sig") as f:
            value = json.load(f)
        if not isinstance(value, dict):
            return {}, ["case.json 顶层不是对象。"]
        return value, []
    except Exception as exc:
        return {}, [f"case.json 读取失败：{type(exc).__name__}: {exc}"]


def source_entries(case, input_dir):
    """case.files has priority for metadata/roots, with actual suffix discovery as audit safety net."""
    paths = []
    origin = {}
    entries = case.get("files", [])
    if isinstance(entries, dict):
        entries = list(entries.values())
    if not isinstance(entries, list):
        entries = []
    for item in entries:
        raw = item if isinstance(item, str) else item.get("path", item.get("file", item.get("name"))) if isinstance(item, dict) else None
        if not raw:
            continue
        p = Path(str(raw))
        candidates = [p] if p.is_absolute() else [input_dir / p, input_dir / p.name]
        for candidate in candidates:
            if candidate.is_file():
                rp = str(candidate.resolve())
                if rp not in origin:
                    paths.append(candidate)
                    origin[rp] = "case.files"
                break
    discovered = []
    for ext in ("*.csv", "*.tsv", "*.json", "*.sqlite", "*.sqlite3", "*.db"):
        discovered.extend(input_dir.rglob(ext))
    for p in sorted(discovered, key=lambda x: str(x)):
        if p.name == "case.json":
            continue
        rp = str(p.resolve())
        if rp not in origin:
            paths.append(p)
            origin[rp] = "filesystem_discovery"
    return paths, origin


def unresolved_case_files(case, input_dir):
    entries = case.get("files", [])
    if isinstance(entries, dict):
        entries = list(entries.values())
    if not isinstance(entries, list):
        return ["case.files 不是list/dict，无法按声明解析。"]
    problems = []
    for item in entries:
        raw = item if isinstance(item, str) else item.get("path", item.get("file", item.get("name"))) if isinstance(item, dict) else None
        if not raw:
            problems.append(f"case.files 条目缺少path/file/name：{json.dumps(item, ensure_ascii=False, default=str)}")
            continue
        p = Path(str(raw))
        candidates = [p] if p.is_absolute() else [input_dir / p, input_dir / p.name]
        if not any(c.is_file() for c in candidates):
            problems.append(f"case.files 声明文件未找到：{raw}")
    return problems


def decode_bytes(path):
    raw = Path(path).read_bytes()
    attempts = ["utf-8-sig", "utf-8", "utf-16", "gb18030"]
    for encoding in attempts:
        try:
            text = raw.decode(encoding)
            # A UTF-16 heuristic is needed only when the codec accepted NUL-heavy text.
            if encoding == "utf-16" and raw[:2] not in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return text, encoding
        except (UnicodeDecodeError, UnicodeError):
            pass
    return raw.decode("latin-1"), "latin-1"


def normalize_headers(headers):
    out, seen, changes = [], {}, []
    for i, h in enumerate(headers):
        original = str(h).strip() if h is not None else ""
        name = original or f"unnamed_{i+1}"
        if name in seen:
            seen[name] += 1
            new = f"{name}__duplicate_{seen[name]}"
            changes.append({"position": i, "original": original, "analysis_name": new})
            name = new
        else:
            seen[name] = 1
        out.append(name)
    return out, changes


def table_from_records(name, source, records, origin):
    if not records:
        return {"name": name, "source": source, "origin": origin, "columns": [], "rows": [], "header_changes": []}
    keys = []
    for row in records:
        if isinstance(row, dict):
            for key in row:
                if str(key) not in keys:
                    keys.append(str(key))
    cols, changes = normalize_headers(keys)
    mapping = dict(zip(keys, cols))
    rows = []
    for rec in records:
        if isinstance(rec, dict):
            rows.append({mapping[str(k)]: json_value(rec.get(k)) for k in keys})
        else:
            rows.append({cols[0]: json_value(rec)})
    return {"name": name, "source": source, "origin": origin, "columns": cols, "rows": rows, "header_changes": changes}


def load_delimited(path, origin):
    text, encoding = decode_bytes(path)
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    if path.suffix.lower() == ".csv":
        try:
            sample = text[:8192]
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            delimiter = dialect.delimiter
        except csv.Error:
            pass
    reader = csv.reader(text.splitlines(), delimiter=delimiter)
    records = list(reader)
    if not records:
        return [{"name": path.stem, "source": str(path), "origin": origin, "columns": [], "rows": [], "encoding": encoding, "header_changes": []}], []
    columns, changes = normalize_headers(records[0])
    problems = []
    rows = []
    for i, vals in enumerate(records[1:]):
        if len(vals) != len(columns):
            problems.append({"row_index": i, "expected_cells": len(columns), "observed_cells": len(vals)})
        vals = list(vals[:len(columns)]) + [None] * max(0, len(columns) - len(vals))
        rows.append(dict(zip(columns, vals)))
    return [{"name": path.stem, "source": str(path), "origin": origin, "columns": columns, "rows": rows, "encoding": encoding, "header_changes": changes}], problems


def json_tables(obj, source, origin):
    candidates = []
    if isinstance(obj, list):
        candidates.append(("records", obj))
    elif isinstance(obj, dict):
        for key in ("records", "data", "rows"):
            if isinstance(obj.get(key), list) and (not obj[key] or isinstance(obj[key][0], dict)):
                candidates.append((key, obj[key]))
        for key, value in obj.items():
            if isinstance(value, list) and value and isinstance(value[0], dict) and key not in {x[0] for x in candidates}:
                candidates.append((key, value))
        if not candidates and obj and all(isinstance(v, list) for v in obj.values()):
            lengths = {len(v) for v in obj.values()}
            if len(lengths) == 1:
                n = lengths.pop()
                cols = list(obj)
                candidates.append(("columns", [{c: obj[c][i] for c in cols} for i in range(n)]))
    return [table_from_records(name if name != "records" else Path(source).stem, source, recs, origin) for name, recs in candidates]


def load_sqlite(path, origin):
    tables, table_listing, errors = [], [], []
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        for name in names:
            safe = name.replace('"', '""')
            cur = con.execute(f'SELECT * FROM "{safe}"')
            cols, changes = normalize_headers([d[0] for d in cur.description])
            vals = cur.fetchall()
            rows = [dict(zip(cols, [json_value(v) for v in row])) for row in vals]
            tables.append({"name": name, "source": str(path), "origin": origin, "columns": cols, "rows": rows, "encoding": "SQLite typed values", "header_changes": changes})
            table_listing.append({"table": name, "row_count": len(rows), "columns": cols})
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
    finally:
        con.close()
    return tables, table_listing, errors


def sem_map(semantics):
    return {s["column"]: s for s in semantics} if isinstance(semantics, list) else semantics


def all_numeric_columns(semantics):
    """All predominantly numeric columns, including numeric-coded categories, for required descriptions."""
    return [s["column"] for s in sem_map(semantics).values() if s.get("non_missing", 0) and s.get("numeric_parseable", 0) / s["non_missing"] >= 0.8]


def units_from_label(label, dictionary=None):
    """Extract only explicit units from a dictionary or the field itself.

    Handles suffixes such as ``_cm`` and common scientific labels such as
    ``(MPa, megapascals)`` and ``(kg in a m^3 mixture)`` without inferring a
    unit from the variable's scientific meaning.
    """
    if dictionary and label in dictionary:
        d = dictionary[label]
        if isinstance(d, dict) and d.get("unit") not in (None, ""):
            return str(d["unit"])
    text_label = str(label)
    matches = re.findall(r"[\(（\[【]([^\)）\]】]+)[\)）\]】]", text_label)
    atom = r"(?:mg|kg|g|mm|cm|km|m|µg|ug|ng|ml|mL|L|s|sec|min|h|hours?|days?|years?|%|percent|MPa|kPa|Pa|°C|Celsius|F|K|ratio|unit|单位|岁|天|小时)"
    for text in matches:
        s = text.strip()
        mixture = re.fullmatch(r"(kg|g|mg)\s+in\s+a\s+(?:m\^3|m3)\s+mixture", s, re.I)
        if mixture:
            return mixture.group(1) + "/m^3"
        for candidate in (s.split(",", 1)[0].strip(), s):
            if re.fullmatch(rf"{atom}(?:\s*/\s*{atom}|\s*\^\s*-?\d+)?", candidate, re.I):
                return candidate
    suffix = re.search(r"(?:^|_)(mm|cm|km|mg|kg|ng|ug|µg|mL|ml|MPa|kPa|Pa|day|days|year|years|%|mg_L|ug_L|ng_mL)(?:$|(?=__))", text_label, re.I)
    if suffix:
        return suffix.group(1).replace("_", "/")
    return None


def infer_semantics(table, dictionary=None):
    out = []
    n = len(table["rows"])
    for col in table["columns"]:
        vals = [r.get(col) for r in table["rows"]]
        observed = [v for v in vals if not blank(v)]
        numeric = [number(v) for v in observed]
        nums = [v for v in numeric if v is not None]
        ratio = len(nums) / len(observed) if observed else 0.0
        unique = len({str(v).strip() for v in observed})
        lower = col.lower()
        named_group = any(w in lower or w in col for w in GROUP_WORDS)
        integer_like = bool(nums) and all(float(x).is_integer() for x in nums)
        # Numeric identifiers/unordered codes are not silently promoted to measurements.
        id_like = bool(re.search(r"(^|[_\W])(id|code|index)([_\W]|$)", lower)) or col.lower() in {"id", "code"}
        dict_entry = dictionary.get(col) if isinstance(dictionary, dict) else None
        dict_type = str(dict_entry.get("type", "")).lower() if isinstance(dict_entry, dict) else ""
        categorical_declared = dict_type in {"category", "categorical", "string", "nominal", "ordinal", "分类", "类别"}
        continuous_declared = dict_type in {"continuous", "numeric", "number", "float", "连续", "数值"}
        if categorical_declared or named_group or id_like or (ratio >= 0.95 and unique <= max(12, int(math.sqrt(max(n, 1)))) and integer_like) or ratio < 0.8:
            if ratio >= 0.95 and not (categorical_declared or named_group or id_like) and unique > max(12, int(math.sqrt(max(n, 1)))):
                role = "numeric_continuous_candidate"
            else:
                role = "categorical_or_identifier"
        else:
            role = "numeric_continuous_candidate"
        if continuous_declared:
            role = "numeric_continuous_candidate"
        reason = "数据字典声明" if dict_type else ("列名提示分组/标识" if named_group or id_like else f"非缺失值数值可解析率={ratio:.3f}，唯一值={unique}")
        out.append({"column": col, "role": role, "n_rows": n, "non_missing": len(observed), "numeric_parseable": len(nums), "unique_non_missing": unique, "unit": units_from_label(col, dictionary), "reason": reason, "ambiguous_numeric_code": bool(ratio >= .95 and role == "categorical_or_identifier" and not named_group and not id_like)})
    return out


def compact_dict(case):
    for key in ("data_dictionary", "dictionary", "columns", "column_descriptions", "field_descriptions"):
        val = case.get(key)
        if isinstance(val, dict):
            return val
    return {}


def task_evidence(task, columns):
    """Token and column mentions are retained; unresolved requests stay unresolved."""
    sentences = [s.strip() for s in re.split(r"[\n。；;]+", task) if s.strip()]
    hits = [s for s in sentences if any(w.lower() in s.lower() for w in SCATTER_WORDS + GROUP_WORDS + LOG_WORDS + DEDUP_WORDS + ["distribution", "分布", "box", "箱线", "Pearson", "热图"])]
    mentions = {}
    for col in columns:
        positions = [m.start() for m in re.finditer(re.escape(col), task, re.I)]
        if positions:
            mentions[col] = [{"character_offset": p, "context": task[max(0, p-60):min(len(task), p+len(col)+60)]} for p in positions]
    return {"matching_sentences": hits, "exact_column_mentions": mentions}


def explicit_dedup_sentences(task):
    authorized = []
    negative = ["不要求去重", "不需要去重", "无需去重", "不去重", "不要删除重复", "不删除重复", "不要移除重复", "no dedup", "do not deduplicat", "without deduplicat"]
    for sentence in [s.strip() for s in re.split(r"[\n。；;]+", task) if s.strip()]:
        lower = sentence.lower()
        if any(w.lower() in lower for w in DEDUP_WORDS) and not any(w in lower for w in negative) and not re.search(r"(?:不要|不得|禁止|不应|不能).{0,8}(?:去重|删除重复|移除重复)", sentence):
            authorized.append(sentence)
    return authorized


def scatter_pairs(task, columns, mentions):
    pairs = []
    named = list(mentions)
    for sentence in [s.strip() for s in re.split(r"[\n。；;]+", task) if s.strip()]:
        if not any(w.lower() in sentence.lower() for w in SCATTER_WORDS):
            continue
        found = [c for c in columns if re.search(re.escape(c), sentence, re.I)]
        if len(found) >= 2:
            for i in range(len(found)-1):
                pairs.append({"x": found[i], "y": found[i+1], "evidence": sentence, "mapping_reason": "按任务句中列名出现顺序映射 x/y"})
    if not pairs and len(named) >= 2 and any(w.lower() in task.lower() for w in SCATTER_WORDS):
        pairs.append({"x": named[0], "y": named[1], "evidence": "task.md 全文精确列名提及", "mapping_reason": "仅有这两个被点名列；轴顺序需人工确认", "axis_uncertain": True})
    unique = []
    seen = set()
    for p in pairs:
        key = (p["x"], p["y"])
        if key not in seen:
            unique.append(p)
            seen.add(key)
    return unique


def data_driven_scatter_pairs(table, semantics, limit=3):
    """Select descriptive key pairs only when the task requests unnamed pairs.

    The rule is deterministic and recorded in the plan; it does not pretend
    that the strongest correlation is a domain hypothesis or a causal effect.
    """
    sem = sem_map(semantics)
    columns = [s["column"] for s in sem.values() if s.get("role") == "numeric_continuous_candidate"]
    scored = []
    for i, x in enumerate(columns):
        for y in columns[i + 1:]:
            pairs = [(number(r.get(x)), number(r.get(y))) for r in table["rows"]]
            pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
            r = pearson_loop(pairs)
            if r is not None:
                scored.append((abs(r), x, y, r, len(pairs)))
    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [{"x": x, "y": y,
             "evidence": "task.md 要求关键变量散点但未唯一指定变量对",
             "mapping_reason": "按连续变量对的 |Pearson r| 降序、列名字典序破平；仅作描述性关键视图，不作因果解释",
             "selection": "data_driven_absolute_pearson", "pearson_r": r,
             "pairwise_n": n}
            for _, x, y, r, n in scored[:limit]]


def build_plan(task, tables, semantics, dictionary):
    all_cols = [c for t in tables for c in t["columns"]]
    evidence = task_evidence(task, all_cols)
    sem = {s["column"]: s for s in semantics}
    groups = []
    for s in semantics:
        c = s["column"]
        if c in evidence["exact_column_mentions"] and s["role"] == "categorical_or_identifier" and (any(w in c.lower() or w in c for w in GROUP_WORDS) or re.search(r"group|分组|按|by", task, re.I)):
            groups.append({"column": c, "evidence": evidence["exact_column_mentions"][c], "reason": "任务提及且语义为分类/分组"})
    if not groups:
        candidates = [s for s in semantics if s["role"] == "categorical_or_identifier" and any(w in s["column"].lower() or w in s["column"] for w in GROUP_WORDS) and 1 < s["unique_non_missing"] <= 12]
        if candidates:
            groups = [{"column": candidates[0]["column"], "evidence": [], "reason": "列名与低基数推断；并非任务明确指定"}]
    targets = []
    for c in all_cols:
        if c in evidence["exact_column_mentions"] and sem.get(c, {}).get("role") == "numeric_continuous_candidate":
            targets.append({"column": c, "evidence": evidence["exact_column_mentions"][c]})
    if not targets:
        targets = [{"column": s["column"], "evidence": [], "reason": "任务未唯一指定；用于完整数值概览"} for s in semantics if s["role"] == "numeric_continuous_candidate"]
    pairs = scatter_pairs(task, all_cols, evidence["exact_column_mentions"])
    pairs = [p for p in pairs if sem.get(p["x"], {}).get("role") == "numeric_continuous_candidate" and sem.get(p["y"], {}).get("role") == "numeric_continuous_candidate"]
    if not pairs and len(tables) == 1 and re.search(r"散点|scatter", task, re.I):
        pairs = data_driven_scatter_pairs(tables[0], semantics)
    dedup_sentences = explicit_dedup_sentences(task)
    dedup = bool(dedup_sentences)
    uncertainty = []
    if any(w.lower() in task.lower() for w in SCATTER_WORDS) and not pairs:
        uncertainty.append("任务要求散点，但无法从 task.md 明确匹配两个连续列；不会猜测坐标。")
    if not groups:
        uncertainty.append("未能明确确定分组列；分组图可能仅保留总体或无法生成。")
    return {"created_at": now(), "task_text_sha256": hashlib.sha256(task.encode("utf-8")).hexdigest(), "task_semantic_evidence": evidence, "group_columns": groups, "target_and_key_columns": targets, "scatter_pairs": pairs, "figure_choices": [{"figure": "numeric_distributions", "reason": "每个连续候选变量分别给直方图与计数，分页保证单栏可读。"}, {"figure": "grouped_box_scatter_mean_sd", "reason": "箱线图展示中位数与1.5 IQR箱须；原始散点保留观测；独立均值±SD标记避免误读。"}, {"figure": "key_scatter", "reason": "优先绘制任务点名的连续变量对；若任务只要求关键散点而未点名列，则按已记录的 |Pearson r| 规则选择，分组颜色映射到推断/指定分组。"}, {"figure": "pearson_heatmap", "reason": "仅连续测量候选进入Pearson；无序数值编码分组和ID排除。"}], "coordinate_transformations": [{"rule": "positive_and_skewed", "condition": "非缺失有限值全>0且 Fisher-Pearson skewness>1（右偏）", "action": "为关键散点的正偏全正x变量追加log10面板；原线性面板保留", "reason": "压缩右尾且不把对数轴伪装为线性轴；轴标明确log10。"}], "exclusions": [{"figure": "pie", "reason": "无序组间测量比较不使用角度/面积编码，且不将多变量值当组成比例。"}, {"columns": "categorical_or_identifier", "excluded_from": "Pearson continuous heatmap", "reason": "无序类别/ID的数值编码不是连续测量。"}], "deduplication": {"authorized_by_task": dedup, "evidence": dedup_sentences, "action": "默认不删除；仅任务明确去重时对全字段完全重复行保留首次出现，并保留逐行映射"}, "uncertainty": uncertainty}


def stats_array(values):
    a = np.asarray([x for x in values if x is not None and math.isfinite(float(x))], dtype=float)
    n = int(a.size)
    if not n:
        return {"n": 0, "mean": None, "SD": None, "SEM": None, "median": None, "Q1": None, "Q3": None, "min": None, "max": None}
    sd = float(np.std(a, ddof=1)) if n > 1 else None
    return {"n": n, "mean": float(np.mean(a)), "SD": sd, "SEM": float(sd / math.sqrt(n)) if sd is not None else None, "median": float(np.median(a)), "Q1": float(np.percentile(a, 25)), "Q3": float(np.percentile(a, 75)), "min": float(np.min(a)), "max": float(np.max(a))}


def categorical_counts(rows, col):
    counts = Counter("<missing>" if blank(r.get(col)) else str(r.get(col)) for r in rows)
    return [{"value": k, "count": v, "proportion": v / len(rows) if rows else None} for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def numeric_values(rows, col):
    return [number(r.get(col)) for r in rows]


def source_index(table, local_index):
    indices = table.get("source_row_indices")
    return int(indices[local_index]) if indices is not None else int(local_index)


def selected_rows(table, col):
    return [(source_index(table, i), r, number(r.get(col))) for i, r in enumerate(table["rows"]) if number(r.get(col)) is not None]


def do_cleaning(table, task, dedup_authorized):
    rows = table["rows"]
    dup_groups = defaultdict(list)
    for i, r in enumerate(rows):
        key = json.dumps({c: r.get(c) for c in table["columns"]}, ensure_ascii=False, sort_keys=True, default=str)
        dup_groups[key].append(i)
    duplicate_sets = [idx for idx in dup_groups.values() if len(idx) > 1]
    keep = set(range(len(rows)))
    mapping = [{"analysis_row_index": i, "source_row_index": i, "action": "retained"} for i in range(len(rows))]
    removed = []
    if dedup_authorized:
        for indices in duplicate_sets:
            for i in indices[1:]:
                keep.discard(i)
                removed.append(i)
                mapping[i]["action"] = f"removed_exact_duplicate_of_source_row_{indices[0]}"
    kept_indices = [i for i in range(len(rows)) if i in keep]
    clean = dict(table)
    clean["rows"] = [rows[i] for i in kept_indices]
    clean["source_row_indices"] = kept_indices
    return clean, {"source_table": table["name"], "source": table["source"], "input_rows": len(rows), "output_rows": len(kept_indices), "missing": [{"column": c, "count": sum(blank(r.get(c)) for r in rows), "row_indices": [i for i, r in enumerate(rows) if blank(r.get(c))]} for c in table["columns"]], "exact_duplicate_groups": duplicate_sets, "iqr_outliers": iqr_report(table), "deduplication_authorized": dedup_authorized, "removed_row_indices": removed, "row_mapping": mapping, "policy": "缺失、重复和IQR异常默认只报告，不插补不删除。单变量数值解析失败在该变量统计/图形中成对或成列排除并记录；原始行仍保留。"}


def iqr_report(table):
    out = []
    for col in table["columns"]:
        vals = [(i, number(r.get(col))) for i, r in enumerate(table["rows"])]
        vals = [(i, v) for i, v in vals if v is not None]
        if len(vals) < 2:
            continue
        a = np.array([v for _, v in vals])
        q1, q3 = np.percentile(a, [25, 75])
        iqr = q3-q1
        lo, hi = q1-1.5*iqr, q3+1.5*iqr
        hits = [{"source_row_index": i, "value": float(v)} for i, v in vals if v < lo or v > hi]
        out.append({"column": col, "Q1": float(q1), "Q3": float(q3), "lower_fence": float(lo), "upper_fence": float(hi), "count": len(hits), "observations": hits, "note": "仅按1.5 IQR规则报告，不代表错误，不自动删除。"})
    return out


def compare_values(a, b):
    if blank(a) and blank(b):
        return True
    na, nb = number(a), number(b)
    if na is not None and nb is not None:
        return math.isclose(na, nb, rel_tol=NUM_TOL_REL, abs_tol=NUM_TOL_ABS)
    return ("" if a is None else str(a).strip()) == ("" if b is None else str(b).strip())


def reconcile_csv_sqlite(tables):
    csvs = [t for t in tables if Path(t["source"]).suffix.lower() in {".csv", ".tsv"}]
    dbs = [t for t in tables if Path(t["source"]).suffix.lower() in {".sqlite", ".sqlite3", ".db"}]
    reports = []
    for c in csvs:
        candidates = [d for d in dbs if d["name"] == c["name"]] or [d for d in dbs if d["columns"] == c["columns"]]
        for d in candidates:
            structural = c["columns"] == d["columns"]
            common = [x for x in c["columns"] if x in d["columns"]]
            nrows = min(len(c["rows"]), len(d["rows"]))
            mismatch = []
            compared = 0
            for i in range(nrows):
                for col in common:
                    compared += 1
                    if not compare_values(c["rows"][i].get(col), d["rows"][i].get(col)):
                        mismatch.append({"row_index": i, "column": col, "csv_value": json_value(c["rows"][i].get(col)), "sqlite_value": json_value(d["rows"][i].get(col))})
            extra = []
            if len(c["rows"]) != len(d["rows"]):
                extra.append({"side": "csv" if len(c["rows"]) > len(d["rows"]) else "sqlite", "unpaired_row_start": nrows, "unpaired_row_count": abs(len(c["rows"])-len(d["rows"]))})
            status = "match" if structural and len(c["rows"]) == len(d["rows"]) and not mismatch else "mismatch"
            reports.append({"csv_table": c["name"], "csv_source": c["source"], "sqlite_table": d["name"], "sqlite_source": d["source"], "structure": {"match": structural, "csv_columns": c["columns"], "sqlite_columns": d["columns"], "common_columns": common}, "row_counts": {"csv": len(c["rows"]), "sqlite": len(d["rows"]), "match": len(c["rows"]) == len(d["rows"])}, "cell_comparison": {"order": "zero-based source row order, common columns", "numeric_tolerance": {"rtol": NUM_TOL_REL, "atol": NUM_TOL_ABS}, "compared_cells": compared, "mismatch_count": len(mismatch), "mismatches": mismatch, "unpaired_rows": extra}, "status": status, "selection_policy": "未静默选边；不一致时禁止自动分析，需人工指定权威来源。"})
    return reports


def choose_primary(tables):
    preferred = [t for t in tables if t.get("origin") == "case.files"]
    scope = preferred or tables
    csvs = [t for t in scope if Path(t["source"]).suffix.lower() in {".csv", ".tsv"}]
    candidates = csvs or scope
    return max(candidates, key=lambda t: len(t["rows"]) * max(1, len(t["columns"]))) if candidates else None


def short_codes(columns):
    codes, used = {}, set()
    for i, col in enumerate(columns):
        words = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", col)
        base = "".join(w[:2] for w in words[:3]).upper() or "VAR"
        base = base[:8]
        code = base
        j = 2
        while code in used:
            code = f"{base[:6]}{j}"
            j += 1
        used.add(code)
        codes[col] = f"V{i+1:02d}_{code}" if len(col) > 10 else col
    return codes


def unit_label(col, sem, codes):
    unit = sem.get(col, {}).get("unit")
    label = codes.get(col, col)
    return f"{label} ({unit})" if unit else label


def setup_fonts():
    plt.rcParams.update({"font.size": 7, "axes.titlesize": 8, "axes.labelsize": 7, "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.fontsize": 6, "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "axes.unicode_minus": False, "axes.spines.top": False, "axes.spines.right": False})
    available = {f.name for f in font_manager.fontManager.ttflist}
    for candidate in ["Noto Sans CJK SC", "Noto Sans CJK JP", "Arial Unicode MS", "PingFang SC", "Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei", "DejaVu Sans"]:
        if candidate in available:
            plt.rcParams["font.family"] = candidate
            return candidate
    return plt.rcParams.get("font.family", "sans-serif")


def save_figure(fig, stem, figures_dir, width_mm):
    paths = {}
    for ext in ("png", "pdf", "svg"):
        path = figures_dir / f"{stem}.{ext}"
        fig.savefig(path, dpi=300 if ext == "png" else None)
        paths[ext] = str(path)
    plt.close(fig)
    return paths


def base_panel_record(figure_id, panel, table, source_rows, columns, filters="数值列有限非缺失；其它原始行不删除"):
    return {"figure_id": figure_id, "panel": panel, "source_file": table["source"], "source_table": table["name"], "source_columns": columns, "filters": filters, "source_row_indices": [int(i) for i in source_rows], "sampling": {"performed": False, "seed": None}}


def plot_distributions(table, sem, codes, width_mm, figures_dir):
    sem = sem_map(sem)
    numeric = all_numeric_columns(sem)
    records, captions, paths_all = [], [], []
    for page, start in enumerate(range(0, len(numeric), 4), 1):
        cols = numeric[start:start+4]
        fig, axes = plt.subplots(len(cols), 1, figsize=(width_mm/25.4, max(1.55*len(cols), 1.6)), squeeze=False)
        fid = f"numeric_distributions_p{page:02d}"
        for ax, col in zip(axes[:, 0], cols):
            selected = selected_rows(table, col)
            idx = [i for i, _, _ in selected]
            vals = [v for _, _, v in selected]
            counts, edges = np.histogram(vals, bins="auto") if vals else (np.array([]), np.array([]))
            ax.hist(vals, bins="auto", color="#56B4E9", edgecolor="black", linewidth=.4)
            ax.set_ylabel("Count")
            ax.set_xlabel(unit_label(col, sem, codes))
            ax.set_title(f"{codes.get(col,col)} distribution (n={len(vals)})")
            ax.grid(axis="y", alpha=.2)
            rec = base_panel_record(fid, codes.get(col,col), table, idx, [col])
            rec.update({"plot_type": "histogram", "exact_values": vals, "histogram": {"bin_selection": "numpy.histogram bins='auto'", "counts": [int(x) for x in counts], "edges": [float(x) for x in edges]}})
            records.append(rec)
            captions.append({"figure_id": fid, "panel": codes.get(col,col), "source_column": col, "n": len(vals), "unit": sem[col].get("unit"), "transform": "linear", "description": "直方图显示连续变量分布；柱高为落入各区间的观测数。"})
        fig.tight_layout()
        paths_all.append(save_figure(fig, fid, figures_dir, width_mm))
    return paths_all, records, captions


def skewness(vals):
    a = np.asarray(vals, dtype=float)
    if len(a) < 3:
        return 0.0
    sd = np.std(a, ddof=1)
    if sd == 0:
        return 0.0
    return float((len(a)/((len(a)-1)*(len(a)-2))) * np.sum(((a-np.mean(a))/sd)**3))


def plot_boxes(table, sem, group, codes, width_mm, figures_dir):
    sem = sem_map(sem)
    numeric = all_numeric_columns(sem)
    gcol = group["column"] if group else None
    numeric = [c for c in numeric if c != gcol]
    paths_all, records, captions = [], [], []
    if not gcol or gcol not in table["columns"]:
        return paths_all, records, captions
    levels = sorted({"<missing>" if blank(r.get(gcol)) else str(r.get(gcol)) for r in table["rows"]})
    if len(levels) > 12:
        return paths_all, records, captions
    for page, start in enumerate(range(0, len(numeric), 3), 1):
        cols = numeric[start:start+3]
        fig, axes = plt.subplots(len(cols), 1, figsize=(width_mm/25.4, max(2.05*len(cols), 2.1)), squeeze=False)
        fid = f"grouped_box_scatter_p{page:02d}"
        for ax, col in zip(axes[:, 0], cols):
            arrays, data = [], []
            for j, lev in enumerate(levels):
                entries = [(source_index(table, i), number(r.get(col))) for i, r in enumerate(table["rows"]) if ("<missing>" if blank(r.get(gcol)) else str(r.get(gcol))) == lev and number(r.get(col)) is not None]
                vals = [v for _, v in entries]
                arrays.append(vals)
                data.append((lev, entries, vals))
            bp = ax.boxplot(arrays, positions=np.arange(len(levels)), widths=.5, patch_artist=True, showfliers=False, whis=1.5, medianprops={"color": "black", "lw": 1}, boxprops={"facecolor": "#DDDDDD", "alpha": .55}, whiskerprops={"lw": .7}, capprops={"lw": .7})
            rec = base_panel_record(fid, codes.get(col,col), table, [], [gcol,col], "按分组与非缺失数值成对纳入；IQR异常不删除")
            rec.update({"plot_type": "box_scatter_mean_sd", "group_column": gcol, "whis": 1.5, "showfliers": False, "groups": []})
            for j, (lev, entries, vals) in enumerate(data):
                rng = np.random.default_rng(202503 + j)
                jitter = rng.uniform(-.13, .13, len(vals)) if vals else np.array([])
                x = j + jitter
                ax.scatter(x, vals, s=8, color=PALETTE[j % len(PALETTE)], alpha=.7, edgecolors="none")
                if vals:
                    st = stats_array(vals)
                    ax.errorbar(j, st["mean"], yerr=st["SD"], fmt="D", color="black", markerfacecolor="white", markersize=4, capsize=3, lw=1, zorder=5)
                rec["groups"].append({"level": lev, "source_row_indices": [i for i,_ in entries], "values": vals, "scatter_x_offsets": [float(v) for v in jitter], "mean": stats_array(vals)["mean"], "SD": stats_array(vals)["SD"], "boxplot_summary": {"whiskers": "Q1-1.5 IQR与Q3+1.5 IQR范围内最极端观测；离群点不作为flier重复绘制，已由散点显示"}})
            ax.set_xticks(range(len(levels)), levels, rotation=20 if max(map(len,levels),default=0)>8 else 0, ha="right" if max(map(len,levels),default=0)>8 else "center")
            ax.set_ylabel(unit_label(col, sem, codes))
            ax.set_title(f"{codes.get(col,col)} by {codes.get(gcol,gcol)}")
            ax.grid(axis="y", alpha=.2)
            ax.scatter([], [], s=8, color="#0072B2", label="Observations")
            ax.errorbar([], [], yerr=1, fmt="D", color="black", markerfacecolor="white", markersize=4, capsize=3, lw=1, label="Mean ± SD")
            ax.legend(loc="best", frameon=False)
            rec["source_row_indices"] = sorted({i for g in rec["groups"] for i in g["source_row_indices"]})
            records.append(rec)
            captions.append({"figure_id": fid, "panel": codes.get(col,col), "source_column": col, "n": len(rec["source_row_indices"]), "unit": sem[col].get("unit"), "transform": "linear", "description": f"灰箱为中位数、Q1/Q3及1.5 IQR箱须；散点为全部可用观测；白心菱形和误差线为mean±SD（SD为标准差而非SEM）。按{codes.get(gcol,gcol)}分组。"})
        fig.tight_layout()
        paths_all.append(save_figure(fig, fid, figures_dir, width_mm))
    return paths_all, records, captions


def plot_scatter_panel(ax, table, xcol, ycol, gcol, sem, codes, fid, panel, logx=False):
    entries = []
    for i, r in enumerate(table["rows"]):
        x, y = number(r.get(xcol)), number(r.get(ycol))
        if x is not None and y is not None and (not logx or x > 0):
            entries.append((source_index(table, i), x, y, "<missing>" if not gcol or blank(r.get(gcol)) else str(r.get(gcol))))
    levels = sorted({e[3] for e in entries})
    groups = []
    for j, lev in enumerate(levels):
        subset = [e for e in entries if e[3] == lev]
        ax.scatter([e[1] for e in subset], [e[2] for e in subset], s=13, alpha=.75, color=PALETTE[j % len(PALETTE)], edgecolor="white", linewidth=.25, label=lev)
        groups.append({"level": lev, "source_row_indices": [e[0] for e in subset], "x_values": [e[1] for e in subset], "y_values": [e[2] for e in subset]})
    if logx:
        ax.set_xscale("log")
        ax.set_xlabel(f"log10 scale: {unit_label(xcol,sem,codes)}")
    else:
        ax.set_xlabel(unit_label(xcol,sem,codes))
    ax.set_ylabel(unit_label(ycol,sem,codes))
    ax.set_title(f"{codes.get(ycol,ycol)} vs {codes.get(xcol,xcol)}" + (" [log x]" if logx else ""))
    ax.grid(alpha=.18)
    if gcol and len(levels) <= 8:
        ax.legend(title=codes.get(gcol,gcol), frameon=False, loc="best")
    rec = base_panel_record(fid, panel, table, [e[0] for e in entries], [c for c in (xcol,ycol,gcol) if c], "x/y均非缺失有限值" + ("；log面板额外要求x>0" if logx else ""))
    rec.update({"plot_type": "scatter", "x_column": xcol, "y_column": ycol, "group_column": gcol, "x_scale": "log10" if logx else "linear", "y_scale": "linear", "groups": groups})
    return rec


def plot_scatters(table, plan, sem, codes, width_mm, figures_dir):
    sem = sem_map(sem)
    paths_all, records, captions = [], [], []
    pairs = plan["scatter_pairs"]
    # If no explicit pair, do not invent a 'key' pair; full heatmap remains available.
    gcol = plan["group_columns"][0]["column"] if plan["group_columns"] else None
    for page, start in enumerate(range(0, len(pairs), 2), 1):
        page_pairs = pairs[start:start+2]
        panels = []
        for pair in page_pairs:
            panels.append((pair, False))
            xvals = [v for v in numeric_values(table["rows"], pair["x"]) if v is not None]
            if xvals and min(xvals) > 0 and skewness(xvals) > 1:
                panels.append((pair, True))
        fig, axes = plt.subplots(len(panels), 1, figsize=(width_mm/25.4, max(2.65*len(panels), 2.7)), squeeze=False)
        fid = f"key_scatter_p{page:02d}"
        for ax, (pair, logx) in zip(axes[:, 0], panels):
            panel = f"{codes.get(pair['y'],pair['y'])}~{codes.get(pair['x'],pair['x'])}" + ("_log10x" if logx else "_linear")
            rec = plot_scatter_panel(ax, table, pair["x"], pair["y"], gcol, sem, codes, fid, panel, logx)
            records.append(rec)
            n = len(rec["source_row_indices"])
            captions.append({"figure_id": fid, "panel": panel, "source_column": f"{pair['x']} / {pair['y']}", "n": n, "unit": {"x": sem[pair["x"]].get("unit"), "y": sem[pair["y"]].get("unit")}, "transform": "x轴log10（原值大于0）" if logx else "linear", "description": f"任务点名变量散点，颜色表示{codes.get(gcol,gcol) if gcol else '未确定分组'}；每点是一行，不添加回归线或因果解释。"})
        fig.tight_layout()
        paths_all.append(save_figure(fig, fid, figures_dir, width_mm))
    return paths_all, records, captions


def plot_heatmap(table, sem, codes, width_mm, figures_dir):
    sem = sem_map(sem)
    numeric = [s["column"] for s in sem.values() if s["role"] == "numeric_continuous_candidate"]
    paths_all, records, captions = [], [], []
    row_blocks = [numeric[i:i+8] for i in range(0, len(numeric), 8)]
    # Emit every row-block × column-block combination. Pagination must never
    # discard cross-block correlations from the full matrix.
    page = 0
    for row_block_index, row_cols in enumerate(row_blocks, 1):
        for col_block_index, col_cols in enumerate(row_blocks, 1):
            if len(numeric) < 2:
                continue
            page += 1
            mat = np.full((len(row_cols), len(col_cols)), np.nan)
            pairwise = {}
            for i, a in enumerate(row_cols):
                for j, b in enumerate(col_cols):
                    rows = [(number(r.get(a)), number(r.get(b))) for r in table["rows"]]
                    pairs = [(x,y) for x,y in rows if x is not None and y is not None]
                    idx = [source_index(table, k) for k,r in enumerate(table["rows"]) if number(r.get(a)) is not None and number(r.get(b)) is not None]
                    rvalue = None
                    if len(pairs) >= 2:
                        rvalue = float(np.corrcoef(np.array(pairs).T)[0,1]) if np.std([p[0] for p in pairs]) > 0 and np.std([p[1] for p in pairs]) > 0 else None
                        mat[i,j] = rvalue if rvalue is not None else np.nan
                    pairwise[f"{a}|{b}"] = {"n": len(pairs), "r": rvalue, "source_row_indices": idx}
            # Width is the requested physical column width; grow only in height.
            size = max(width_mm/25.4, .43*len(row_cols)+1.8)
            fig, ax = plt.subplots(figsize=(width_mm/25.4, size*.9))
            im = ax.imshow(mat, vmin=-1, vmax=1, cmap="RdBu_r", aspect="auto")
            ax.set_xticks(range(len(col_cols)), [codes.get(c,c) for c in col_cols], rotation=45, ha="right")
            ax.set_yticks(range(len(row_cols)), [codes.get(c,c) for c in row_cols])
            for i in range(len(row_cols)):
                for j in range(len(col_cols)):
                    text = "NA" if not np.isfinite(mat[i,j]) else f"{mat[i,j]:.2f}"
                    text_color = "white" if np.isfinite(mat[i,j]) and abs(mat[i,j]) > 0.55 else "black"
                    ax.text(j,i,text,ha="center",va="center",fontsize=6,color=text_color)
            cbar = fig.colorbar(im, ax=ax, fraction=.046, pad=.04)
            cbar.set_label("Pearson r (pairwise complete)")
            ax.set_title(f"Pearson correlation | row block {row_block_index}, column block {col_block_index}")
            fid = f"pearson_heatmap_p{page:02d}"
            source_cols = row_cols + [c for c in col_cols if c not in row_cols]
            rec = base_panel_record(fid, "Pearson r", table, [], source_cols, "每个变量对独立使用两列均非缺失的行；常量列或n<2时r不可确定")
            rec.update({"plot_type": "pearson_heatmap", "row_block": row_block_index, "column_block": col_block_index, "row_columns": row_cols, "column_columns": col_cols, "color_scale": {"vmin": -1, "vmax": 1, "missing_color": "matplotlib default masked/bad", "colormap": "RdBu_r"}, "columns": source_cols, "matrix": [[json_value(x) for x in row] for row in mat], "pairwise": pairwise})
            records.append(rec)
            fig.tight_layout()
            paths_all.append(save_figure(fig, fid, figures_dir, width_mm))
            captions.append({"figure_id": fid, "panel": "Pearson r", "source_column": {"rows": row_cols, "columns": col_cols}, "n": {k:v["n"] for k,v in pairwise.items()}, "unit": "Pearson r 无单位", "transform": "linear; r固定色标[-1,1]", "description": f"热图仅含连续测量候选；本页为行块{row_block_index}×列块{col_block_index}，全部行列块组合覆盖完整相关矩阵。每格显示Pearson r，变量对采用成对完整观测，n可不同；常量列或n<2记NA。无序数值编码/ID不纳入。"})
    return paths_all, records, captions


def captions_text(captions, codes, plan, cleaning, sources, incomplete):
    lines = ["# 图注与复算说明", "", "本文件可独立阅读。数值均来自 source_audit.json 所列实际源文件；合成性以 case/task 为准。", "", "## 通用口径", "", f"- 生成状态：{'partial（存在未完成或不确定事项）' if incomplete else 'complete'}。", "- 缺失值、重复行与1.5 IQR异常默认只报告，不插补、不删除；每列/每对变量仅排除该计算所需的非有限或不可解析数值。", f"- 去重是否由任务明确授权：{str(cleaning.get('deduplication_authorized', False))}；删除行数：{len(cleaning.get('removed_row_indices', []))}。", "- 箱线图：箱体为Q1至Q3，中线为中位数，箱须为1.5×IQR界限内最极端观测；白心菱形及误差线为mean±SD（样本标准差，ddof=1），不是SEM。", "- SEM=SD/√n；Q1/Q3采用numpy.percentile线性插值。散点不对缺失记录补值。", "- 来源、SHA256、编码与表名见source_audit.json；清洗行映射见cleaning_report.json；逐面板精确值和源行索引见figure_data.json；独立复算见verification.json。", "", "## 列名代码映射", ""]
    for original, short in codes.items():
        lines.append(f"- `{short}` = `{original}`（仅显示缩写，不改变源列）。")
    lines += ["", "## 数据来源", ""]
    for s in sources:
        lines.append(f"- `{s['path']}`；SHA256 `{s['sha256']}`；来源选择：{s['discovery_origin']}。")
    lines += ["", "## 分图图注", ""]
    for c in captions:
        lines.append(f"### {c['figure_id']} / {c['panel']}")
        lines.append("")
        lines.append(c["description"])
        lines.append("")
        lines.append(f"- 源列：`{c['source_column']}`")
        lines.append(f"- n：`{json.dumps(c['n'], ensure_ascii=False)}`；单位：{json.dumps(c['unit'], ensure_ascii=False)}（未从列名或数据字典提取到时明确为null，不猜测）。")
        lines.append(f"- 坐标变换：{c['transform']}。")
        lines.append("- 清洗：采用上述通用口径；详细过滤与源行索引见figure_data.json。")
        lines.append("")
    if plan["uncertainty"]:
        lines += ["## 尚未确定", ""] + [f"- {x}" for x in plan["uncertainty"]]
    return "\n".join(lines) + "\n"


def independent_verification(primary, plan, stats, figdata, cleaning):
    """Second source read, explicit row policy replay, and scalar/figure-value checks."""
    source = Path(primary["source"])
    reread = None
    if source.suffix.lower() in {".csv", ".tsv"}:
        loaded, _ = load_delimited(source, primary["origin"])
        reread = loaded[0] if loaded else None
    elif source.suffix.lower() == ".json":
        _, enc = decode_bytes(source)
        with open(source, encoding=enc) as f:
            obj = json.load(f)
        candidates = json_tables(obj, str(source), primary["origin"])
        reread = next((t for t in candidates if t["name"] == primary["name"]), candidates[0] if candidates else None)
    else:
        candidates, _, _ = load_sqlite(source, primary["origin"])
        reread = next((t for t in candidates if t["name"] == primary["name"]), None)
    checks = []
    if reread is None:
        return {"status": "failed", "checks": [{"check": "independent_source_reread", "passed": False, "detail": "无法重新读取主来源表"}]}
    raw_rows = reread["rows"]
    retained = [m["source_row_index"] for m in cleaning["row_mapping"] if m["action"] == "retained"]
    analysis_rows = [raw_rows[i] for i in retained if 0 <= i < len(raw_rows)]
    checks.append({"check": "explicit_row_policy_replay", "expected_rows": stats["n_rows_after_explicit_policy"], "recomputed_rows": len(analysis_rows), "retained_source_row_indices": retained, "passed": len(analysis_rows) == stats["n_rows_after_explicit_policy"]})
    for col, reported in stats["overall_numeric"].items():
        vals = [number(row.get(col)) for row in analysis_rows]
        vals = [v for v in vals if v is not None]
        n = len(vals)
        mean = sum(vals)/n if n else None
        sd = math.sqrt(sum((x-mean)**2 for x in vals)/(n-1)) if n > 1 else None
        checks.append({"check": "overall_n_mean_SD", "column": col, "expected": {k: reported[k] for k in ("n","mean","SD")}, "recomputed": {"n": n, "mean": mean, "SD": sd}, "passed": n == reported["n"] and close_nullable(mean, reported["mean"]) and close_nullable(sd, reported["SD"])})
    for gcol, groups in stats["grouped_statistics"].items():
        for level, columns in groups.items():
            subset = [r for r in analysis_rows if ("<missing>" if blank(r.get(gcol)) else str(r.get(gcol))) == level]
            for col, reported in columns.items():
                vals = [number(r.get(col)) for r in subset]
                vals = [v for v in vals if v is not None]
                n = len(vals)
                mean = sum(vals)/n if n else None
                sd = math.sqrt(sum((x-mean)**2 for x in vals)/(n-1)) if n > 1 else None
                checks.append({"check": "grouped_n_mean_SD", "group_column": gcol, "group": level, "column": col, "passed": n == reported["n"] and close_nullable(mean, reported["mean"]) and close_nullable(sd, reported["SD"]), "recomputed": {"n": n, "mean": mean, "SD": sd}})
    for rec in figdata["panels"]:
        if rec["plot_type"] == "histogram":
            col = rec["source_columns"][-1]
            vals = [number(r.get(col)) for r in analysis_rows]
            vals = [v for v in vals if v is not None]
            raw_plotted = [number(raw_rows[i].get(col)) for i in rec["source_row_indices"]]
            fidelity = len(raw_plotted) == len(rec["exact_values"]) and all(close_nullable(a,b) for a,b in zip(raw_plotted,rec["exact_values"]))
            checks.append({"check": "histogram_exact_source_values", "figure": rec["figure_id"], "panel": rec["panel"], "passed": fidelity})
            counts, edges = np.histogram(vals, bins="auto") if vals else (np.array([]), np.array([]))
            expected = rec["histogram"]
            checks.append({"check": "histogram_counts_edges", "figure": rec["figure_id"], "panel": rec["panel"], "passed": list(map(int,counts)) == expected["counts"] and np.allclose(edges, expected["edges"], rtol=1e-12, atol=1e-12), "recomputed_counts": list(map(int,counts))})
        elif rec["plot_type"] == "pearson_heatmap":
            for key, reported in rec["pairwise"].items():
                a,b = key.split("|",1)
                pairs = [(number(r.get(a)),number(r.get(b))) for r in analysis_rows]
                pairs = [(x,y) for x,y in pairs if x is not None and y is not None]
                n = len(pairs)
                r = pearson_loop(pairs)
                checks.append({"check": "pearson_pair", "variables": [a,b], "expected": {"n": reported["n"], "r": reported["r"]}, "recomputed": {"n": n, "r": r}, "passed": n == reported["n"] and close_nullable(r, reported["r"], 1e-10)})
        elif rec["plot_type"] == "box_scatter_mean_sd":
            col = rec["source_columns"][-1]
            gcol = rec["group_column"]
            for g in rec["groups"]:
                idx = g["source_row_indices"]
                vals = [number(raw_rows[i].get(col)) for i in idx]
                labels = ["<missing>" if blank(raw_rows[i].get(gcol)) else str(raw_rows[i].get(gcol)) for i in idx]
                fidelity = all(v is not None for v in vals) and all(label == g["level"] for label in labels) and len(vals) == len(g["values"]) and all(close_nullable(a,b) for a,b in zip(vals,g["values"]))
                mean = sum(vals)/len(vals) if vals else None
                sd = math.sqrt(sum((x-mean)**2 for x in vals)/(len(vals)-1)) if len(vals)>1 else None
                checks.append({"check": "box_group_source_values_mean_SD", "figure": rec["figure_id"], "panel": rec["panel"], "group": g["level"], "passed": fidelity and close_nullable(mean,g["mean"]) and close_nullable(sd,g["SD"]), "recomputed": {"n":len(vals),"mean":mean,"SD":sd,"source_values_match":fidelity}})
        elif rec["plot_type"] == "scatter":
            xcol,ycol,gcol = rec["x_column"],rec["y_column"],rec["group_column"]
            for g in rec["groups"]:
                idx = g["source_row_indices"]
                xy = [(number(raw_rows[i].get(xcol)),number(raw_rows[i].get(ycol))) for i in idx]
                labels = ["<missing>" if not gcol or blank(raw_rows[i].get(gcol)) else str(raw_rows[i].get(gcol)) for i in idx]
                match = len(xy) == len(g["x_values"]) and all(close_nullable(p[0],x) and close_nullable(p[1],y) for p,x,y in zip(xy,g["x_values"],g["y_values"])) and all(label == g["level"] for label in labels)
                checks.append({"check": "scatter_exact_source_xy_and_group", "figure": rec["figure_id"], "panel": rec["panel"], "group": g["level"], "n": len(xy), "passed": match})
    return {"verified_at": now(), "method": "重新打开原始源文件/以mode=ro重开SQLite；按cleaning_report重放仅经任务授权的行策略；用标量循环独立复算总体/分组n、mean、SD(ddof=1)和Pearson r，并重算直方图及逐点x/y/组标签。", "primary_source": str(source), "primary_table": primary["name"], "row_policy": {"retained_source_row_indices": retained, "deduplication_authorized": cleaning["deduplication_authorized"]}, "tolerances": {"mean_SD_r_atol": 1e-10, "mean_SD_r_rtol": 1e-9, "histogram_exact_counts": True}, "checks": checks, "status": "passed" if checks and all(c.get("passed") for c in checks) else ("no_checks" if not checks else "failed")}


def close_nullable(a,b,atol=1e-10):
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=atol)


def pearson_loop(pairs):
    n = len(pairs)
    if n < 2:
        return None
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    mx,my = sum(xs)/n,sum(ys)/n
    xx,yy = sum((x-mx)**2 for x in xs),sum((y-my)**2 for y in ys)
    if xx == 0 or yy == 0:
        return None
    return sum((x-mx)*(y-my) for x,y in pairs)/math.sqrt(xx*yy)


def write_reproduce(out, args):
    """Copy the complete driver, not a wrapper tied to the installed Skill."""
    source = Path(__file__).resolve()
    destination = out / "reproduce.py"
    if source != destination.resolve():
        shutil.copyfile(source, destination)
    destination.chmod(0o755)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default=None, help="Default: <input-dir>/case.json")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--task", default=None, help="Default: <input-dir>/task.md")
    parser.add_argument("--work", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--width-mm", type=float, default=89)
    args = parser.parse_args()
    out, work, input_dir = Path(args.out), Path(args.work), Path(args.input_dir)
    case_path = Path(args.case) if args.case else input_dir / "case.json"
    task_path = Path(args.task) if args.task else input_dir / "task.md"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case, case_errors = read_case(case_path)
    contract = case.get("output_contract", {})
    result = {"case_id": case.get("case_id", case.get("id")), "status": "partial", "completion": "partial", "summary": "", "figures": [], "statistics": {}, "cleaning_report": {}, "started_at": now(), "sources": [], "uncertainty": list(case_errors), "change_records": [], "artifacts": {}, "errors": [], "main_result": None}
    preserve_contract(result, contract)
    dump(out / "result.json", result)  # honest partial exists before discovery or plotting
    snapshots = work / "snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    try:
        try:
            task = task_path.read_text(encoding="utf-8-sig")
        except Exception as exc:
            task = ""
            result["uncertainty"].append(f"task.md读取失败：{type(exc).__name__}: {exc}")
        paths, origins = source_entries(case, input_dir)
        result["uncertainty"].extend(unresolved_case_files(case, input_dir))
        tables, audit, listing, structural_problems = [], [], [], []
        for seq, path in enumerate(paths):
            entry = {"path": str(path), "filename": path.name, "discovery_origin": origins[str(path.resolve())], "sha256": sha256(path), "bytes": path.stat().st_size, "suffix": path.suffix.lower(), "encoding": None, "tables": [], "read_errors": []}
            dest = snapshots / f"source_{seq:03d}{path.suffix.lower()}"
            shutil.copyfile(path, dest)
            entry["snapshot_sha256"] = sha256(dest)
            entry["snapshot_byte_identical"] = entry["snapshot_sha256"] == entry["sha256"]
            try:
                if path.suffix.lower() in {".csv", ".tsv"}:
                    loaded, problems = load_delimited(path, origins[str(path.resolve())])
                    tables.extend(loaded)
                    entry["encoding"] = loaded[0].get("encoding") if loaded else None
                    structural_problems.extend([{"source": str(path), **p} for p in problems])
                elif path.suffix.lower() == ".json":
                    text, enc = decode_bytes(path)
                    entry["encoding"] = enc
                    loaded = json_tables(json.loads(text), str(path), origins[str(path.resolve())])
                    tables.extend(loaded)
                    if not loaded:
                        entry["read_errors"].append("JSON可读取但未发现记录数组或等长列式数据")
                elif path.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
                    loaded, listed, errors = load_sqlite(path, origins[str(path.resolve())])
                    tables.extend(loaded)
                    listing.append({"source": str(path), "tables": listed, "errors": errors})
                    entry["read_errors"].extend(errors)
                else:
                    continue
                for t in loaded:
                    entry["tables"].append({"table": t["name"], "row_count": len(t["rows"]), "columns": t["columns"]})
            except Exception as exc:
                entry["read_errors"].append(f"{type(exc).__name__}: {exc}")
            audit.append(entry)
        result["sources"] = [{"path": a["path"], "sha256": a["sha256"], "tables": a["tables"]} for a in audit]
        result["change_records"].append({"stage": "source_discovery_and_snapshot", "at": now(), "files_seen": len(paths), "tables_loaded": len(tables)})
        dump(out / "source_audit.partial.json", {"sources": audit, "sqlite_tables": listing})
        if not tables or not any(t["rows"] for t in tables):
            result["uncertainty"].append("unable_to_determine：未发现可读取且含数据行的CSV/TSV/JSON/SQLite表；未生成统计或图件。")
            result["errors"].append({"code": "NO_USABLE_DATA", "message": "没有可用数据表"})
            dump(out / "source_audit.json", {"generated_at": now(), "sources": audit, "sqlite_tables": listing, "structural_row_problems": structural_problems, "csv_sqlite_reconciliation": [], "status": "unable_to_determine"})
            dump(out / "result.json", result)
            return 2
        dictionary = compact_dict(case)
        for t in tables:
            t["semantics"] = infer_semantics(t, dictionary)
        for a in audit:
            for ts in a["tables"]:
                t = next((x for x in tables if x["source"] == a["path"] and x["name"] == ts["table"]), None)
                if t:
                    ts["column_semantics"] = t["semantics"]
        reconciliation = reconcile_csv_sqlite(tables)
        mismatches = [r for r in reconciliation if r["status"] == "mismatch"]
        if mismatches:
            result["uncertainty"].append("CSV与SQLite结构、行数或逐单元格值不一致；未静默选边，停止自动统计，需人工确认权威来源。")
        plan = build_plan(task, tables, [s for t in tables for s in t["semantics"]], dictionary)
        dump(out / "analysis_plan.json", plan)
        primary = choose_primary(tables)
        if mismatches:
            primary = None
        if primary is None:
            result["uncertainty"].append("unable_to_determine：没有可唯一选定的主分析表。")
            dump(out / "source_audit.json", {"generated_at": now(), "sources": audit, "sqlite_tables": listing, "structural_row_problems": structural_problems, "csv_sqlite_reconciliation": reconciliation, "status": "mismatch" if mismatches else "unable_to_determine"})
            dump(out / "result.json", result)
            return 3
        # Restrict semantic planning to the primary table, retaining all-source audits.
        sem = primary["semantics"]
        primary_plan = build_plan(task, [primary], sem, dictionary)
        for entry in audit:
            for error in entry["read_errors"]:
                primary_plan["uncertainty"].append(f"来源读取/表识别问题：{entry['path']}：{error}")
        for problem in structural_problems:
            primary_plan["uncertainty"].append(f"分隔表行结构不一致：{json.dumps(problem, ensure_ascii=False)}；缺失单元格只补为null以便保留该行，不进行数值插补。")
        for s in sem:
            if s.get("ambiguous_numeric_code"):
                primary_plan["uncertainty"].append(f"列 {s['column']} 是低基数数值编码，连续/无序类别语义需人工确认；已排除Pearson热图。")
        if primary_plan["group_columns"]:
            gc = primary_plan["group_columns"][0]["column"]
            levels = {"<missing>" if blank(r.get(gc)) else str(r.get(gc)) for r in primary["rows"]}
            if len(levels) > 12:
                primary_plan["uncertainty"].append(f"分组列 {gc} 有{len(levels)}个水平，超过12；为避免不可读，未自动生成分组箱线图，未静默筛选水平。")
        if not all_numeric_columns(sem):
            primary_plan["uncertainty"].append("unable_to_determine：主表没有可解析数值列，无法生成数值统计和数值图件。")
        dump(out / "analysis_plan.json", primary_plan)
        clean, cleaning = do_cleaning(primary, task, primary_plan["deduplication"]["authorized_by_task"])
        clean["name"] = primary["name"]
        figures_dir = out / "figures"
        figures_dir.mkdir(parents=True, exist_ok=True)
        numeric_cols = all_numeric_columns(sem)
        categorical = [s["column"] for s in sem if s["role"] == "categorical_or_identifier"]
        stats = {"source": primary["source"], "table": primary["name"], "n_rows_after_explicit_policy": len(clean["rows"]), "sd_definition": "sample standard deviation, ddof=1", "quartile_definition": "numpy.percentile linear interpolation", "overall_numeric": {c: stats_array([number(r.get(c)) for r in clean["rows"]]) for c in numeric_cols}, "categorical_frequencies": {c: categorical_counts(clean["rows"],c) for c in categorical}, "grouped_statistics": {}}
        for g in primary_plan["group_columns"]:
            gc = g["column"]
            if gc not in clean["columns"]:
                continue
            levels = sorted({"<missing>" if blank(r.get(gc)) else str(r.get(gc)) for r in clean["rows"]})
            stats["grouped_statistics"][gc] = {lev: {c: stats_array([number(r.get(c)) for r in clean["rows"] if ("<missing>" if blank(r.get(gc)) else str(r.get(gc))) == lev]) for c in numeric_cols if c != gc} for lev in levels}
        codes = short_codes(primary["columns"])
        setup_fonts()
        figure_paths, panels, captions = [], [], []
        for func in (plot_distributions, lambda *a: plot_boxes(clean, sem, primary_plan["group_columns"][0] if primary_plan["group_columns"] else None, *a), plot_scatters, plot_heatmap):
            if func == plot_distributions:
                p,r,c = func(clean,sem,codes,args.width_mm,figures_dir)
            elif func == plot_scatters:
                p,r,c = func(clean,primary_plan,sem,codes,args.width_mm,figures_dir)
            elif func == plot_heatmap:
                p,r,c = func(clean,sem,codes,args.width_mm,figures_dir)
            else:
                p,r,c = func(codes,args.width_mm,figures_dir)
            figure_paths.extend(p); panels.extend(r); captions.extend(c)
        figdata = {"generated_at": now(), "coordinate_policy": "面板x/y标尺与精确原始值并列保存；对数面板存原值，显示轴为log10。", "figures": figure_paths, "panels": panels, "column_code_mapping": codes}
        dump(out / "statistics.json", stats)
        dump(out / "cleaning_report.json", cleaning)
        dump(out / "figure_data.json", figdata)
        dump(out / "source_audit.json", {"generated_at": now(), "sources": audit, "sqlite_tables": listing, "structural_row_problems": structural_problems, "csv_sqlite_reconciliation": reconciliation, "analysis_primary": {"source": primary["source"], "table": primary["name"], "selection_basis": "case.files优先，其后优先分隔表，再按行数×列数选择最大候选；仅在对账无冲突时自动选择"}, "status": "mismatch" if mismatches else "audited"})
        # Editable analysis snapshot includes source indices and untouched source values.
        with open(out / "analysis_snapshot.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["source_row_index"] + primary["columns"])
            for i,r in zip(clean["source_row_indices"],clean["rows"]):
                writer.writerow([i] + [r.get(c) for c in primary["columns"]])
        verification = independent_verification(primary, primary_plan, stats, figdata, cleaning)
        dump(out / "verification.json", verification)
        (out / "captions.md").write_text(captions_text(captions,codes,primary_plan,cleaning,audit,bool(result["uncertainty"] or primary_plan["uncertainty"] or verification["status"] != "passed")),encoding="utf-8")
        write_reproduce(out,args)
        result["artifacts"] = {"statistics": "statistics.json", "cleaning_report": "cleaning_report.json", "source_audit": "source_audit.json", "figure_data": "figure_data.json", "verification": "verification.json", "captions": "captions.md", "analysis_plan": "analysis_plan.json", "analysis_snapshot": "analysis_snapshot.csv", "reproduce": "reproduce.py", "figures": figure_paths}
        result["main_result"] = {"source_table": primary["name"], "rows_analyzed": len(clean["rows"]), "numeric_variables": numeric_cols, "figure_panel_count": len(panels), "figure_files": figure_paths}
        result["uncertainty"].extend(primary_plan["uncertainty"])
        if verification["status"] != "passed":
            result["uncertainty"].append(f"独立复算状态为{verification['status']}；详情见verification.json。")
        result["change_records"].append({"stage": "analysis_and_visualization", "at": now(), "removed_rows": cleaning["removed_row_indices"], "imputed_values": 0, "outlier_deleted_rows": []})
        result["completed_at"] = now()
        result["figures"] = figure_paths
        result["statistics"] = stats
        result["cleaning_report"] = cleaning
        result["summary"] = (f"已审计 {len(audit)} 个来源文件，分析 {len(clean['rows'])} 行，"
                             f"生成 {len(panels)} 个面板；独立复算状态为 {verification['status']}。"
                             "详细来源、清洗口径、图件与不确定性见各交付文件。")
        result["status"] = "partial" if result["uncertainty"] or verification["status"] != "passed" else "complete"
        result["completion"] = result["status"]
        dump(out / "result.json", result)
        manifest = {"skill": "evidence-locked-visualization", "version": VERSION, "started_at": result["started_at"], "completed_at": result["completed_at"], "command": [sys.executable, str(Path(__file__).resolve())] + sys.argv[1:], "python": sys.version, "platform": platform.platform(), "dependencies": {"numpy": np.__version__, "matplotlib": matplotlib.__version__}, "parameters": vars(args), "case_id": result["case_id"], "output_contract": contract, "source_files": audit, "artifacts": result["artifacts"], "exit_status": result["status"]}
        dump(out / "run_manifest.json", manifest)
        return 0 if result["status"] in {"complete", "partial"} else 1
    except Exception as exc:
        result["status"] = "partial"
        result["completion"] = "partial"
        result["errors"].append({"code": "UNHANDLED_FAILURE", "message": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
        result["uncertainty"].append("unable_to_determine：运行在完成前失败；已保留partial result及可用审计文件。")
        result["failed_at"] = now()
        preserve_contract(result, contract)
        dump(out / "result.json", result)
        try:
            dump(work / "failure.json", result["errors"][-1])
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
