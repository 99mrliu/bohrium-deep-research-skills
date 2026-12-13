#!/usr/bin/env python3
"""Estimand-driven, standard-library inference and SVG reporting.

The report is rendered only from the result dictionary.  No third-party packages,
normality-test gates, outlier deletion, or independent auditor are used.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

MISSING = {"", "na", "n/a", "nan", "null", "none", "missing"}
BASE_FIELDS = [
    "case_id", "status", "design", "cleaning", "descriptive",
    "hypothesis_test", "effect_size", "confidence_interval", "multiplicity",
    "interpretation", "limitations", "uncertainty", "visualizations",
    "exceptions", "change_records", "sources", "artifacts", "reproducibility",
]
CONTRACT_META = {
    "required_fields", "required", "fields", "properties", "outputs", "type",
    "title", "description", "version", "$schema", "additionalProperties",
}
ALIASES = {
    "descriptives": "descriptive", "summary": "interpretation",
    "hypothesis_tests": "hypothesis_test", "tests": "hypothesis_test",
    "effect_sizes": "effect_size", "confidence_intervals": "confidence_interval",
    "plots": "visualizations", "figures": "visualizations", "changes": "change_records",
    "change_log": "change_records", "warnings": "exceptions", "source": "sources",
}


def fmt(value, digits=6):
    if value is None:
        return "NA"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "∞" if value > 0 else "−∞"
        return f"{value:.{digits}g}"
    return str(value)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def source_record(path, role):
    p = Path(path).resolve()
    return {"path": str(p), "role": role, "sha256": sha256(p)}


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def parse_value(text):
    text = text.strip().strip("`")
    if not text:
        return ""
    try:
        return json.loads(text)
    except Exception:
        if "," in text:
            return [x.strip() for x in text.split(",") if x.strip()]
        return text.strip("'\"")


def task_settings(text):
    """Read only explicit key: value lines; prose never triggers a design guess."""
    recognized = {"design", "group", "outcome", "outcomes", "pair", "id", "x", "y", "alpha",
                  "group_order", "duplicate_policy", "table", "unit", "units"}
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(?:[-*]\s*)?([A-Za-z_]+)\s*:\s*(.*?)\s*$", line)
        if m and m.group(1).lower() in recognized:
            out[m.group(1).lower()] = parse_value(m.group(2))
    return out


def merged_spec(case, task_text):
    spec = {}
    for key in ("analysis", "estimand", "specification"):
        if isinstance(case.get(key), dict):
            spec.update(case[key])
    for key, value in case.items():
        if key not in {"analysis", "estimand", "specification", "output_contract"}:
            spec[key] = value
    spec.update(task_settings(task_text))
    return spec


def contract_fields(contract):
    if not contract:
        return []
    fields = []

    def add(value):
        if isinstance(value, str):
            name = value
        elif isinstance(value, dict):
            name = value.get("name") or value.get("field") or value.get("key")
        else:
            name = None
        if name and name not in fields:
            fields.append(name)

    for key in ("required_fields", "required"):
        value = contract.get(key)
        if isinstance(value, list):
            for item in value:
                add(item)
    for key in ("fields", "outputs"):
        value = contract.get(key)
        if isinstance(value, dict):
            for name in value:
                add(name)
        elif isinstance(value, list):
            for item in value:
                add(item)
    if isinstance(contract.get("properties"), dict):
        for name in contract["properties"]:
            add(name)
    if not fields:
        for name in contract:
            if name not in CONTRACT_META:
                add(name)
    return fields


def empty_value(name):
    if name in {"status", "case_id", "design"}:
        return None
    if name in {"interpretation", "limitations", "uncertainty", "visualizations", "exceptions",
                "change_records", "sources", "descriptive", "hypothesis_test", "effect_size",
                "confidence_interval"} or name.endswith("s"):
        return []
    return {}


def initial_result(case_id, requested):
    result = {}
    for name in BASE_FIELDS + requested:
        if name not in result:
            result[name] = empty_value(name)
    result["case_id"] = case_id
    result["status"] = "partial"
    result["design"] = {"name": "not_yet_determined"}
    result["cleaning"] = {"analyses": [], "outlier_policy": "retain; no automatic deletion"}
    result["multiplicity"] = {"applied": False}
    result["exceptions"].append({"stage": "initialization", "message": "分析尚未完成；这是提前保存的部分结果。"})
    return result


def sync_contract(result, requested):
    for name in requested:
        if name in result and result[name] not in (None, {}, []):
            continue
        canonical = ALIASES.get(name.lower())
        if canonical in result:
            result[name] = result[canonical]


def json_safe(value):
    """Keep JSON strict even at mathematically infinite test-statistic boundaries."""
    if isinstance(value, float) and not math.isfinite(value):
        return "Infinity" if value > 0 else ("-Infinity" if value < 0 else "NaN")
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    return value


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(json_safe(value), f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def save_state(result, output_dir, work_dir, requested, early=False):
    sync_contract(result, requested)
    out = Path(output_dir)
    work = Path(work_dir)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    write_json(out / "result.json", result)
    write_json(work / ("partial_result.json" if early else "result.snapshot.json"), result)
    with open(out / "report.md", "w", encoding="utf-8") as f:
        f.write(render_report(result))


def is_missing(value):
    return value is None or (isinstance(value, str) and value.strip().lower() in MISSING)


def number(value):
    if is_missing(value) or isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def read_csv_rows(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(f, dialect=dialect)
        if not reader.fieldnames:
            raise ValueError(f"CSV 没有表头: {path}")
        return [dict(row) for row in reader]


def read_sqlite_rows(path, table=None):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if table is None:
            if len(names) != 1:
                raise ValueError(f"SQLite 含 {len(names)} 个用户表；必须在 case/task 中指定 table。")
            table = names[0]
        if table not in names:
            raise ValueError(f"SQLite 表不存在: {table}")
        safe = table.replace('"', '""')
        cur = con.execute(f'SELECT * FROM "{safe}"')
        columns = [d[0] for d in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]
    finally:
        con.close()


def deduplicate(rows, policy):
    normalized = [json.dumps(row, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":")) for row in rows]
    counts = Counter(normalized)
    duplicate_count = sum(n - 1 for n in counts.values())
    remove = str(policy or "keep").lower() in {"drop", "drop_beyond_first", "remove", "exclude", "deduplicate"}
    if not remove:
        return rows, {"count": duplicate_count, "policy": "keep", "removed": 0,
                      "definition": "整行所有字段完全相等；重复观测仍参与分析。"}
    seen = set()
    kept = []
    for row, key in zip(rows, normalized):
        if key not in seen:
            kept.append(row)
            seen.add(key)
    return kept, {"count": duplicate_count, "policy": "drop_beyond_first", "removed": duplicate_count,
                  "definition": "整行所有字段完全相等；每组完全重复行仅保留第一行。"}


def write_deduplicated_csv(path, rows):
    """Preserve post-policy raw values; analysis-specific exclusions stay in result.cleaning."""
    fields = []
    for row in rows:
        for name in row:
            if name not in fields:
                fields.append(name)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def numeric_records(rows, columns):
    clean, excluded, by_column = [], 0, {c: 0 for c in columns}
    nonnumeric = 0
    for row in rows:
        values = [number(row.get(c)) for c in columns]
        if any(v is None for v in values):
            excluded += 1
            for c, raw, val in zip(columns, [row.get(c) for c in columns], values):
                if val is None:
                    by_column[c] += 1
                    if not is_missing(raw):
                        nonnumeric += 1
        else:
            clean.append(values)
    return clean, {"rows_input": len(rows), "rows_used": len(clean), "rows_excluded": excluded,
                   "missing_or_nonnumeric_by_column": by_column, "nonnumeric_cells": nonnumeric,
                   "policy": "按当前分析所需字段逐行排除；不跨分析全局删行。"}


def describe(values):
    values = sorted(values)
    n = len(values)
    if not n:
        return {"n": 0}
    mean = math.fsum(values) / n
    var = math.fsum((x - mean) ** 2 for x in values) / (n - 1) if n > 1 else None

    def quantile(p):
        if n == 1:
            return values[0]
        pos = (n - 1) * p
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        return values[lo] + (values[hi] - values[lo]) * (pos - lo)

    return {"n": n, "mean": mean, "sd": math.sqrt(var) if var is not None else None,
            "variance": var, "min": values[0], "q1": quantile(.25), "median": quantile(.5),
            "q3": quantile(.75), "max": values[-1]}


def log_beta(a, b):
    return math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)


def beta_cf(a, b, x):
    # Continued fraction from Numerical Recipes, with FPMIN guarding division.
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    h = d
    for m in range(1, 301):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-14:
            return h
    raise ArithmeticError("incomplete beta continued fraction did not converge")


def regularized_beta(x, a, b):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.log(x) * a + math.log1p(-x) * b - log_beta(a, b)) / a
    if x < (a + 1.0) / (a + b + 2.0):
        return front * beta_cf(a, b, x)
    return 1.0 - math.exp(math.log1p(-x) * b + math.log(x) * a - log_beta(b, a)) / b * beta_cf(b, a, 1.0 - x)


def t_cdf(t, df):
    if df <= 0:
        return float("nan")
    if math.isinf(t):
        return 1.0 if t > 0 else 0.0
    ib = regularized_beta(df / (df + t * t), df / 2.0, .5)
    return 1.0 - .5 * ib if t >= 0 else .5 * ib


def t_two_sided_p(t, df):
    return min(1.0, max(0.0, 2.0 * (1.0 - t_cdf(abs(t), df))))


def normal_cdf(x):
    return .5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def quantile_from_cdf(p, cdf):
    if not 0 < p < 1:
        raise ValueError("quantile probability must be in (0,1)")
    lo, hi = -1.0, 1.0
    while cdf(lo) > p:
        lo *= 2
    while cdf(hi) < p:
        hi *= 2
    for _ in range(140):
        mid = (lo + hi) / 2
        if cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def t_quantile(p, df):
    return quantile_from_cdf(p, lambda x: t_cdf(x, df))


def normal_quantile(p):
    return quantile_from_cdf(p, normal_cdf)


def pearson(xs, ys):
    mx, my = math.fsum(xs) / len(xs), math.fsum(ys) / len(ys)
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    syy = math.fsum((y - my) ** 2 for y in ys)
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 0 or syy <= 0:
        return None, sxx, syy, sxy
    return sxy / math.sqrt(sxx * syy), sxx, syy, sxy


def group_levels(rows, group, requested=None):
    observed = sorted({str(r.get(group)) for r in rows if not is_missing(r.get(group))})
    if requested:
        order = [str(x) for x in requested]
        if set(order) != set(observed):
            raise ValueError(f"group_order {order} 与观测水平 {observed} 不一致。")
        return order
    return observed


def unit_for(spec, outcome):
    units = spec.get("units")
    if isinstance(units, dict):
        return units.get(outcome) or spec.get("unit")
    return spec.get("unit")


def analyze_independent(result, rows, spec, outcome, alpha, svg_requests):
    group = spec.get("group")
    if not group:
        raise ValueError("independent 设计需要 group。")
    levels = group_levels(rows, group, spec.get("group_order"))
    unit = unit_for(spec, outcome)
    groups = {}
    cleaning = {"analysis": f"independent:{outcome}", "group": group}
    for level in levels:
        selected = [r for r in rows if str(r.get(group)) == level]
        clean, miss = numeric_records(selected, [outcome])
        groups[level] = [v[0] for v in clean]
        cleaning[level] = miss
    missing_group = sum(1 for r in rows if is_missing(r.get(group)))
    cleaning["missing_group_rows"] = missing_group
    result["cleaning"]["analyses"].append(cleaning)
    result["descriptive"].append({"analysis": "independent", "outcome": outcome, "unit": unit,
                                  "groups": {k: describe(v) for k, v in groups.items()}})
    svg_requests.append(("group", {"levels": levels, "groups": groups, "outcome": outcome, "unit": unit,
                                   "paired": False, "effect": None}))
    if len(levels) != 2:
        result["exceptions"].append({"stage": "inference", "outcome": outcome,
                                     "message": f"检测到 {len(levels)} 个组；已提供各组描述统计，但本 Skill 仅实现两独立组 Welch 比较。"})
        result["interpretation"].append(f"{outcome}：仅报告 {len(levels)} 组描述统计；未把两两检验冒充整体 k 组推断。")
        return
    a, b = levels[1], levels[0]
    xs, ys = groups[a], groups[b]
    n1, n0 = len(xs), len(ys)
    if n1 < 2 or n0 < 2:
        raise ValueError(f"{outcome}: 每个独立组至少需要 2 个有效观测。")
    m1, m0 = math.fsum(xs) / n1, math.fsum(ys) / n0
    v1 = math.fsum((x - m1) ** 2 for x in xs) / (n1 - 1)
    v0 = math.fsum((x - m0) ** 2 for x in ys) / (n0 - 1)
    estimate = m1 - m0
    se2 = v1 / n1 + v0 / n0
    se = math.sqrt(se2)
    if se2 == 0:
        raise ValueError(f"{outcome}: 两组方差均为零，Welch 自由度与区间不可估计。")
    df = se2 ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v0 / n0) ** 2 / (n0 - 1))
    t = estimate / se
    critical = t_quantile(1 - alpha / 2, df)
    p = t_two_sided_p(t, df)
    test = {"design": "independent", "outcome": outcome, "method": "Welch two-sample t (unequal variances)",
            "contrast": f"{a} - {b}", "n": {a: n1, b: n0}, "estimate": estimate, "se": se,
            "statistic": t, "df": df, "p_value": p, "alpha": alpha}
    result["hypothesis_test"].append(test)
    pooled = ((n1 - 1) * v1 + (n0 - 1) * v0) / (n1 + n0 - 2)
    if pooled > 0:
        d = estimate / math.sqrt(pooled)
        correction = 1 - 3 / (4 * (n1 + n0 - 2) - 1)
        result["effect_size"].append({"outcome": outcome, "measure": "Hedges g", "estimate": d * correction,
                                      "uncorrected_cohen_d": d, "small_sample_correction": correction,
                                      "contrast": f"{a} - {b}"})
    else:
        result["effect_size"].append({"outcome": outcome, "measure": "Hedges g", "estimate": None,
                                      "reason": "pooled SD is zero"})
    ci = {"design": "independent", "outcome": outcome, "estimand": "difference of population means",
          "contrast": f"{a} - {b}", "estimate": estimate, "lower": estimate - critical * se,
          "upper": estimate + critical * se, "level": 1 - alpha, "unit": unit,
          "method": "Welch-Satterthwaite t interval"}
    result["confidence_interval"].append(ci)
    svg_requests[-1][1]["effect"] = ci


def paired_columns(rows, spec):
    pair = spec.get("pair")
    if isinstance(pair, dict):
        candidates = [pair.get("before"), pair.get("after"), pair.get("a"), pair.get("b")]
        candidates = [x for x in candidates if x]
        if len(candidates) == 2:
            return candidates
    if isinstance(pair, (list, tuple)) and len(pair) == 2:
        return list(pair)
    if isinstance(pair, str):
        parts = [x.strip() for x in pair.split(",")]
        if len(parts) == 2 and all(p in rows[0] for p in parts):
            return parts
    return None


def analyze_paired(result, rows, spec, outcome, alpha, svg_requests):
    wide = paired_columns(rows, spec)
    id_col = spec.get("id")
    if wide:
        before, after = wide
        clean, miss = numeric_records(rows, [before, after])
        pairs = [(v[0], v[1], str(i + 1)) for i, v in enumerate(clean)]
        label = f"{after} - {before}"
        unit = unit_for(spec, after)
        result["descriptive"].append({"analysis": "paired", "before": {"name": before, **describe([p[0] for p in pairs])},
                                      "after": {"name": after, **describe([p[1] for p in pairs])},
                                      "difference": {"name": label, **describe([p[1] - p[0] for p in pairs])}, "unit": unit})
    else:
        group = spec.get("group")
        pair_id = spec.get("pair") if isinstance(spec.get("pair"), str) else id_col
        if not group or not pair_id or not outcome:
            raise ValueError("paired 需要 pair=[前测列,后测列]，或 group + outcome + pair/id（长表配对标识）。")
        levels = group_levels(rows, group, spec.get("group_order"))
        if len(levels) != 2:
            raise ValueError("paired 长表要求恰好两个条件水平。")
        indexed = {}
        excluded = 0
        for r in rows:
            key = r.get(pair_id)
            cond = r.get(group)
            value = number(r.get(outcome))
            if is_missing(key) or is_missing(cond) or value is None:
                excluded += 1
                continue
            k = (str(key), str(cond))
            if k in indexed:
                raise ValueError(f"配对长表中标识重复: {k}")
            indexed[k] = value
        pairs = []
        ids = sorted({str(r.get(pair_id)) for r in rows if not is_missing(r.get(pair_id))})
        for key in ids:
            if (key, levels[0]) in indexed and (key, levels[1]) in indexed:
                pairs.append((indexed[(key, levels[0])], indexed[(key, levels[1])], key))
        miss = {"rows_input": len(rows), "rows_excluded_unmatched_or_missing": len(rows) - 2 * len(pairs),
                "invalid_cells_excluded_before_matching": excluded, "complete_pairs": len(pairs),
                "policy": "仅使用两个条件都有数值的配对；重复 pair-condition 报错。"}
        label = f"{levels[1]} - {levels[0]}"
        unit = unit_for(spec, outcome)
        result["descriptive"].append({"analysis": "paired", "before": {"name": levels[0], **describe([p[0] for p in pairs])},
                                      "after": {"name": levels[1], **describe([p[1] for p in pairs])},
                                      "difference": {"name": label, **describe([p[1] - p[0] for p in pairs])}, "unit": unit})
    result["cleaning"]["analyses"].append({"analysis": f"paired:{label}", **miss})
    diffs = [after - before for before, after, _ in pairs]
    n = len(diffs)
    if n < 2:
        raise ValueError("paired 至少需要 2 个完整配对。")
    mean = math.fsum(diffs) / n
    var = math.fsum((d - mean) ** 2 for d in diffs) / (n - 1)
    se = math.sqrt(var / n)
    df = n - 1
    t = mean / se if se > 0 else (math.copysign(math.inf, mean) if mean else 0.0)
    p = t_two_sided_p(t, df) if se > 0 else (0.0 if mean else 1.0)
    critical = t_quantile(1 - alpha / 2, df)
    ci = {"design": "paired", "outcome": label, "estimand": "mean within-pair difference",
          "contrast": label, "estimate": mean, "lower": mean - critical * se, "upper": mean + critical * se,
          "level": 1 - alpha, "unit": unit, "method": "paired t interval"}
    result["hypothesis_test"].append({"design": "paired", "outcome": label, "method": "paired t test",
                                      "contrast": label, "n_pairs": n, "estimate": mean, "se": se,
                                      "statistic": t, "df": df, "p_value": p, "alpha": alpha})
    result["effect_size"].append({"outcome": label, "measure": "Cohen dz", "estimate": mean / math.sqrt(var) if var > 0 else None,
                                  "reason": None if var > 0 else "SD of paired differences is zero"})
    result["confidence_interval"].append(ci)
    svg_requests.append(("group", {"levels": ["before", "after"], "groups": {"before": [p[0] for p in pairs],
                         "after": [p[1] for p in pairs]}, "pairs": pairs, "outcome": label, "unit": unit,
                         "paired": True, "effect": ci}))


def analyze_correlation(result, rows, spec, alpha, svg_requests):
    xcol, ycol = spec.get("x"), spec.get("y")
    if not xcol or not ycol:
        raise ValueError("correlation 需要 x 和 y。")
    clean, miss = numeric_records(rows, [xcol, ycol])
    result["cleaning"]["analyses"].append({"analysis": "correlation", **miss})
    xs, ys = [v[0] for v in clean], [v[1] for v in clean]
    result["descriptive"].append({"analysis": "correlation", "x": {"name": xcol, **describe(xs)},
                                  "y": {"name": ycol, **describe(ys)}})
    if len(xs) < 3:
        raise ValueError("correlation 至少需要 3 个完整观测。")
    r, sxx, syy, _ = pearson(xs, ys)
    if r is None:
        raise ValueError("correlation 要求 x 与 y 均有非零样本方差。")
    n, df = len(xs), len(xs) - 2
    t = r * math.sqrt(df / (1 - r * r)) if abs(r) < 1 else math.copysign(math.inf, r)
    p = t_two_sided_p(t, df)
    result["hypothesis_test"].append({"design": "correlation", "method": "Pearson correlation; t test of rho=0",
                                      "x": xcol, "y": ycol, "n": n, "estimate": r, "statistic": t,
                                      "df": df, "p_value": p, "alpha": alpha})
    result["effect_size"].append({"measure": "Pearson r", "x": xcol, "y": ycol, "estimate": r})
    ci = None
    if n > 3 and abs(r) < 1:
        z = math.atanh(r)
        se = 1 / math.sqrt(n - 3)
        critical = normal_quantile(1 - alpha / 2)
        ci = {"design": "correlation", "estimand": "Pearson population correlation", "x": xcol, "y": ycol,
              "estimate": r, "lower": math.tanh(z - critical * se), "upper": math.tanh(z + critical * se),
              "level": 1 - alpha, "method": "Fisher z back-transformed interval"}
        result["confidence_interval"].append(ci)
    else:
        result["confidence_interval"].append({"design": "correlation", "x": xcol, "y": ycol, "estimate": r,
                                              "lower": None, "upper": None,
                                              "reason": "Fisher-z requires n>3 and |r|<1"})
        result["exceptions"].append({"stage": "correlation", "message": "Fisher-z 区间无效；未伪造相关系数区间。"})
    units = spec.get("units") if isinstance(spec.get("units"), dict) else {}
    svg_requests.append(("correlation", {"xs": xs, "ys": ys, "x": xcol, "y": ycol, "effect": ci,
                         "x_unit": units.get(xcol), "y_unit": units.get(ycol)}))


def analyze_regression(result, rows, spec, alpha, svg_requests):
    xcol, ycol = spec.get("x"), spec.get("y")
    if not xcol or not ycol:
        raise ValueError("regression 需要 x 和 y。")
    clean, miss = numeric_records(rows, [xcol, ycol])
    result["cleaning"]["analyses"].append({"analysis": "simple_linear_regression", **miss})
    xs, ys = [v[0] for v in clean], [v[1] for v in clean]
    result["descriptive"].append({"analysis": "simple_linear_regression", "x": {"name": xcol, **describe(xs)},
                                  "y": {"name": ycol, **describe(ys)}})
    n = len(xs)
    if n < 3:
        raise ValueError("regression 至少需要 3 个完整观测。")
    mx, my = math.fsum(xs) / n, math.fsum(ys) / n
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 0:
        raise ValueError("regression 要求 x 有非零样本方差。")
    slope = sxy / sxx
    intercept = my - slope * mx
    fitted = [intercept + slope * x for x in xs]
    residuals = [y - f for y, f in zip(ys, fitted)]
    sse = math.fsum(e * e for e in residuals)
    sst = math.fsum((y - my) ** 2 for y in ys)
    df = n - 2
    mse = sse / df
    se_slope = math.sqrt(mse / sxx)
    se_intercept = math.sqrt(mse * (1 / n + mx * mx / sxx))
    critical = t_quantile(1 - alpha / 2, df)
    t_slope = slope / se_slope if se_slope > 0 else (math.copysign(math.inf, slope) if slope else 0.0)
    p_slope = t_two_sided_p(t_slope, df) if se_slope > 0 else (0.0 if slope else 1.0)
    t_intercept = intercept / se_intercept if se_intercept > 0 else (math.copysign(math.inf, intercept) if intercept else 0.0)
    p_intercept = t_two_sided_p(t_intercept, df) if se_intercept > 0 else (0.0 if intercept else 1.0)
    unit = unit_for(spec, ycol)
    result["hypothesis_test"].append({"design": "simple_linear_regression", "method": "OLS slope t test; H0 slope=0",
                                      "x": xcol, "y": ycol, "n": n, "estimate": slope, "se": se_slope,
                                      "statistic": t_slope, "df": df, "p_value": p_slope, "alpha": alpha})
    result["effect_size"].append({"design": "simple_linear_regression", "measure": "R2", "estimate": 1 - sse / sst if sst > 0 else None,
                                  "reason": None if sst > 0 else "total sum of squares is zero"})
    for name, estimate, se, t, p in (("slope", slope, se_slope, t_slope, p_slope),
                                     ("intercept", intercept, se_intercept, t_intercept, p_intercept)):
        result["confidence_interval"].append({"design": "simple_linear_regression", "parameter": name,
            "x": xcol, "y": ycol, "estimate": estimate, "se": se, "lower": estimate - critical * se,
            "upper": estimate + critical * se, "level": 1 - alpha, "unit": unit if name == "slope" else None,
            "statistic": t, "p_value": p, "df": df, "method": "OLS t interval"})
    residual_r, _, _, _ = pearson(fitted, residuals) if len(set(fitted)) > 1 and sse > 0 else (None, None, None, None)
    result.setdefault("diagnostics", {})["simple_linear_regression"] = {
        "n": n, "df_residual": df, "residual_mean": math.fsum(residuals) / n,
        "residual_sd": math.sqrt(sse / (n - 1)) if n > 1 else None, "rmse_residual_df": math.sqrt(mse),
        "max_abs_residual": max(abs(e) for e in residuals), "residual_fitted_pearson_r": residual_r,
        "sse": sse, "sst": sst,
        "caution": "残差图用于发现非线性、异方差和影响点；不是自动删点或正态性门槛。"}
    units = spec.get("units") if isinstance(spec.get("units"), dict) else {}
    svg_requests.append(("regression", {"xs": xs, "ys": ys, "fitted": fitted, "residuals": residuals,
                         "slope": slope, "intercept": intercept, "x": xcol, "y": ycol, "unit": unit,
                         "x_unit": units.get(xcol), "y_unit": units.get(ycol) or unit}))


def bh_adjust(result):
    tests = [t for t in result["hypothesis_test"] if t.get("p_value") is not None]
    outcomes = {t.get("outcome") or f"{t.get('y')}~{t.get('x')}" for t in tests}
    if len(tests) <= 1 or len(outcomes) <= 1:
        result["multiplicity"] = {"applied": False, "reason": "仅一个结局/检验，未做事后多重性调整。"}
        return
    m = len(tests)
    ordered = sorted(enumerate(tests), key=lambda item: item[1]["p_value"])
    adjusted = {}
    running = 1.0
    for rank_index in range(m - 1, -1, -1):
        original_index, test = ordered[rank_index]
        rank = rank_index + 1
        running = min(running, test["p_value"] * m / rank)
        adjusted[original_index] = min(1.0, running)
    records = []
    for i, test in enumerate(tests):
        test["p_adjusted_BH"] = adjusted[i]
        records.append({"outcome": test.get("outcome"), "raw_p": test["p_value"], "BH_adjusted_p": adjusted[i]})
    result["multiplicity"] = {"applied": True, "method": "Benjamini-Hochberg FDR",
                              "scope": "本次实际产生 p 值的多个结局检验", "m": m, "tests": records,
                              "emphasis": "控制期望错误发现比例；不是 Holm 的族系错误率控制，也不替代预先指定主要结局。"}


def xml_text(x, y, text, size=13, anchor="start", extra=""):
    return f'<text x="{fmt(x)}" y="{fmt(y)}" font-size="{size}" text-anchor="{anchor}" {extra}>{html.escape(str(text))}</text>'


def linear_scale(values, lo, hi, pad=.08):
    vmin, vmax = min(values), max(values)
    if vmin == vmax:
        delta = abs(vmin) or 1
        vmin, vmax = vmin - delta, vmax + delta
    else:
        delta = (vmax - vmin) * pad
        vmin, vmax = vmin - delta, vmax + delta

    def scale(v):
        return hi - (v - vmin) / (vmax - vmin) * (hi - lo)
    return scale, vmin, vmax


def axes(parts, x0, y0, x1, y1, sx, sy, xmin, xmax, ymin, ymax, xlabel, ylabel):
    parts.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="#263238"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="#263238"/>')
    for i in range(5):
        value = ymin + (ymax - ymin) * i / 4
        y = sy(value)
        parts.append(f'<line x1="{x0-4}" y1="{fmt(y)}" x2="{x1}" y2="{fmt(y)}" stroke="#e0e6e8"/>')
        parts.append(xml_text(x0 - 8, y + 4, fmt(value, 4), 11, "end"))
    for i in range(5):
        value = xmin + (xmax - xmin) * i / 4
        x = sx(value)
        parts.append(f'<line x1="{fmt(x)}" y1="{y1}" x2="{fmt(x)}" y2="{y1+4}" stroke="#263238"/>')
        parts.append(xml_text(x, y1 + 18, fmt(value, 4), 11, "middle"))
    parts.append(xml_text((x0 + x1) / 2, y1 + 42, xlabel, 13, "middle"))
    parts.append(xml_text(x0 - 52, (y0 + y1) / 2, ylabel, 13, "middle", f'transform="rotate(-90 {x0-52} {(y0+y1)/2})"'))


def svg_document(title, body, width=1100, height=560):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n'
            f'<rect width="100%" height="100%" fill="white"/>\n'
            f'<style>text{{font-family:Arial,Helvetica,sans-serif;fill:#263238}} .note{{fill:#546e7a}}</style>\n'
            + xml_text(width / 2, 28, title, 19, "middle") + "\n" + "\n".join(body) + "\n</svg>\n")


def group_svg(data):
    levels, groups = data["levels"], data["groups"]
    all_values = [v for level in levels for v in groups[level]]
    if not all_values:
        return svg_document("No numeric observations", [xml_text(550, 280, "No numeric observations", 18, "middle")])
    p = []
    x0, x1, y0, y1 = 90, 600, 65, 455
    sy, ymin, ymax = linear_scale(all_values, y0, y1)
    positions = {level: x0 + (i + .5) * (x1 - x0) / len(levels) for i, level in enumerate(levels)}
    p.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="#263238"/>')
    p.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="#263238"/>')
    for i in range(5):
        value = ymin + (ymax - ymin) * i / 4
        y = sy(value)
        p.append(f'<line x1="{x0-4}" y1="{fmt(y)}" x2="{x1}" y2="{fmt(y)}" stroke="#e0e6e8"/>')
        p.append(xml_text(x0 - 8, y + 4, fmt(value, 4), 11, "end"))
    colors = ["#0072b2", "#d55e00", "#009e73", "#cc79a7", "#6a51a3"]
    for level in levels:
        vals = groups[level]
        x = positions[level]
        p.append(xml_text(x, y1 + 24, f"{level} (n={len(vals)})", 12, "middle"))
        for i, value in enumerate(vals):
            jitter = ((i % 7) - 3) * 5
            cy = sy(value)
            p.append(f'<circle cx="{fmt(x+jitter)}" cy="{fmt(cy)}" r="5" fill="{colors[levels.index(level)%len(colors)]}" fill-opacity="0.72"/>')
            if data.get("paired") and i < len(data.get("pairs", [])):
                pass
        if vals:
            mean = math.fsum(vals) / len(vals)
            p.append(f'<line x1="{fmt(x-25)}" y1="{fmt(sy(mean))}" x2="{fmt(x+25)}" y2="{fmt(sy(mean))}" stroke="#111" stroke-width="3"/>')
    if data.get("paired"):
        for before, after, _ in data["pairs"]:
            p.append(f'<line x1="{fmt(positions["before"])}" y1="{fmt(sy(before))}" x2="{fmt(positions["after"])}" y2="{fmt(sy(after))}" stroke="#78909c" stroke-opacity=".45"/>')
    ylabel = data["outcome"] + (f" ({data['unit']})" if data.get("unit") else "")
    p.append(xml_text(35, (y0 + y1) / 2, ylabel, 13, "middle", f'transform="rotate(-90 35 {(y0+y1)/2})"'))
    p.append(xml_text((x0 + x1) / 2, 510, "Raw observations; horizontal bars are arithmetic means", 12, "middle"))
    effect = data.get("effect")
    ex0, ex1 = 690, 1040
    p.append(xml_text((ex0 + ex1) / 2, 80, "Effect and confidence interval", 15, "middle"))
    if effect and effect.get("lower") is not None:
        vals = [effect["lower"], effect["upper"], effect["estimate"], 0.0]
        sx, emin, emax = linear_scale(vals, ex1, ex0, .16)  # horizontal map reversed below
        # Use an explicit horizontal scale rather than the vertical helper.
        lo, hi = min(vals), max(vals)
        span = hi - lo or 1
        lo -= .16 * span
        hi += .16 * span
        hx = lambda v: ex0 + (v - lo) / (hi - lo) * (ex1 - ex0)
        y = 250
        p.append(f'<line x1="{ex0}" y1="{y}" x2="{ex1}" y2="{y}" stroke="#b0bec5"/>')
        zero_x = hx(0)
        p.append(f'<line x1="{fmt(zero_x)}" y1="120" x2="{fmt(zero_x)}" y2="390" stroke="#90a4ae" stroke-dasharray="5,4"/>')
        p.append(f'<line x1="{fmt(hx(effect["lower"]))}" y1="{y}" x2="{fmt(hx(effect["upper"]))}" y2="{y}" stroke="#0072b2" stroke-width="5"/>')
        for value in (effect["lower"], effect["upper"]):
            p.append(f'<line x1="{fmt(hx(value))}" y1="{y-13}" x2="{fmt(hx(value))}" y2="{y+13}" stroke="#0072b2" stroke-width="3"/>')
        p.append(f'<circle cx="{fmt(hx(effect["estimate"]))}" cy="{y}" r="7" fill="#d55e00"/>')
        p.append(xml_text((ex0 + ex1) / 2, 300, f"{effect['contrast']}: {fmt(effect['estimate'])}", 13, "middle"))
        p.append(xml_text((ex0 + ex1) / 2, 325, f"{fmt(100*effect['level'])}% CI [{fmt(effect['lower'])}, {fmt(effect['upper'])}]", 13, "middle"))
        p.append(xml_text((ex0 + ex1) / 2, 350, "Dashed reference = 0", 12, "middle"))
        for value in (lo, hi):
            p.append(xml_text(hx(value), 395, fmt(value, 4), 11, "middle"))
    else:
        p.append(xml_text((ex0 + ex1) / 2, 245, "No two-group effect interval", 13, "middle"))
        p.append(xml_text((ex0 + ex1) / 2, 275, "Descriptive output only", 12, "middle"))
    return svg_document(f"Estimand view: {data['outcome']}", p)


def correlation_svg(data):
    p = []
    x0, x1, y0, y1 = 85, 590, 65, 455
    sx, xmin, xmax = linear_scale(data["xs"], x1, x0)
    # Explicit numeric scales for scatterplot.
    def scales(xs, ys):
        xlo, xhi = min(xs), max(xs)
        ylo, yhi = min(ys), max(ys)
        xpad = (xhi - xlo or abs(xhi) or 1) * .08
        ypad = (yhi - ylo or abs(yhi) or 1) * .08
        xlo, xhi, ylo, yhi = xlo - xpad, xhi + xpad, ylo - ypad, yhi + ypad
        return (lambda v: x0 + (v - xlo) / (xhi - xlo) * (x1 - x0),
                lambda v: y1 - (v - ylo) / (yhi - ylo) * (y1 - y0), xlo, xhi, ylo, yhi)
    sx, sy, xmin, xmax, ymin, ymax = scales(data["xs"], data["ys"])
    xlabel = data["x"] + (f" ({data['x_unit']})" if data.get("x_unit") else "")
    ylabel = data["y"] + (f" ({data['y_unit']})" if data.get("y_unit") else "")
    axes(p, x0, y0, x1, y1, sx, sy, xmin, xmax, ymin, ymax, xlabel, ylabel)
    for x, y in zip(data["xs"], data["ys"]):
        p.append(f'<circle cx="{fmt(sx(x))}" cy="{fmt(sy(y))}" r="5" fill="#0072b2" fill-opacity=".72"/>')
    effect = data.get("effect")
    p.append(xml_text(825, 80, "Pearson r and Fisher-z CI", 15, "middle"))
    if effect and effect.get("lower") is not None:
        lo, hi = min(-1.0, effect["lower"]), max(1.0, effect["upper"])
        hx = lambda v: 690 + (v - lo) / (hi - lo) * 350
        y = 250
        p.append(f'<line x1="690" y1="{y}" x2="1040" y2="{y}" stroke="#b0bec5"/>')
        p.append(f'<line x1="{fmt(hx(0))}" y1="120" x2="{fmt(hx(0))}" y2="390" stroke="#90a4ae" stroke-dasharray="5,4"/>')
        p.append(f'<line x1="{fmt(hx(effect["lower"]))}" y1="{y}" x2="{fmt(hx(effect["upper"]))}" y2="{y}" stroke="#0072b2" stroke-width="5"/>')
        p.append(f'<circle cx="{fmt(hx(effect["estimate"]))}" cy="{y}" r="7" fill="#d55e00"/>')
        p.append(xml_text(825, 300, f"r = {fmt(effect['estimate'])}", 13, "middle"))
        p.append(xml_text(825, 325, f"[{fmt(effect['lower'])}, {fmt(effect['upper'])}]", 13, "middle"))
    else:
        p.append(xml_text(825, 250, "CI not estimable", 13, "middle"))
    return svg_document(f"Correlation: {data['x']} and {data['y']}", p)


def regression_svg(data):
    p = []
    xlabel = data["x"] + (f" ({data['x_unit']})" if data.get("x_unit") else "")
    ylabel = data["y"] + (f" ({data['y_unit']})" if data.get("y_unit") else "")
    fitted_label = "Fitted value" + (f" ({data['y_unit']})" if data.get("y_unit") else "")
    residual_label = "Residual" + (f" ({data['y_unit']})" if data.get("y_unit") else "")
    panels = [(80, 515, data["xs"], data["ys"], "Observed and fitted", xlabel, ylabel),
              (650, 1035, data["fitted"], data["residuals"], "Residual diagnostics", fitted_label, residual_label)]
    for panel_index, (x0, x1, xs, ys, title, xlabel, ylabel) in enumerate(panels):
        y0, y1 = 70, 450
        xlo, xhi, ylo, yhi = min(xs), max(xs), min(ys), max(ys)
        xpad = (xhi - xlo or abs(xhi) or 1) * .08
        ypad = (yhi - ylo or abs(yhi) or 1) * .12
        xlo, xhi, ylo, yhi = xlo - xpad, xhi + xpad, ylo - ypad, yhi + ypad
        if panel_index == 1 and ylo > 0:
            ylo = 0
        if panel_index == 1 and yhi < 0:
            yhi = 0
        sx = lambda v: x0 + (v - xlo) / (xhi - xlo) * (x1 - x0)
        sy = lambda v: y1 - (v - ylo) / (yhi - ylo) * (y1 - y0)
        p.append(xml_text((x0 + x1) / 2, 55, title, 15, "middle"))
        axes(p, x0, y0, x1, y1, sx, sy, xlo, xhi, ylo, yhi, xlabel, ylabel)
        if panel_index == 0:
            ordered = sorted(zip(data["xs"], data["fitted"]))
            p.append(f'<polyline points="' + " ".join(f"{fmt(sx(x))},{fmt(sy(y))}" for x, y in ordered) +
                     '" fill="none" stroke="#d55e00" stroke-width="3"/>')
            for x, y in zip(data["xs"], data["ys"]):
                p.append(f'<circle cx="{fmt(sx(x))}" cy="{fmt(sy(y))}" r="5" fill="#0072b2" fill-opacity=".75"/>')
        else:
            if ylo <= 0 <= yhi:
                p.append(f'<line x1="{x0}" y1="{fmt(sy(0))}" x2="{x1}" y2="{fmt(sy(0))}" stroke="#607d8b" stroke-dasharray="5,4"/>')
            for x, y in zip(data["fitted"], data["residuals"]):
                p.append(f'<line x1="{fmt(sx(x))}" y1="{fmt(sy(0))}" x2="{fmt(sx(x))}" y2="{fmt(sy(y))}" stroke="#90a4ae"/>')
                p.append(f'<circle cx="{fmt(sx(x))}" cy="{fmt(sy(y))}" r="5" fill="#0072b2" fill-opacity=".75"/>')
    p.append(xml_text(295, 520, f"Fitted y = {fmt(data['intercept'])} + {fmt(data['slope'])} × {data['x']}", 13, "middle"))
    return svg_document(f"Simple linear regression: {data['y']} ~ {data['x']}", p, height=550)


def build_interpretations(result):
    notes = []
    for ci in result["confidence_interval"]:
        if ci.get("lower") is None:
            continue
        level = fmt(100 * ci["level"]) + "%"
        if ci["design"] == "independent":
            notes.append(f"{ci['outcome']}：{ci['contrast']} 的总体均值差估计为 {fmt(ci['estimate'])}，{level} CI [{fmt(ci['lower'])}, {fmt(ci['upper'])}]。")
        elif ci["design"] == "paired":
            notes.append(f"{ci['contrast']}：个体内部差值的总体均值估计为 {fmt(ci['estimate'])}，{level} CI [{fmt(ci['lower'])}, {fmt(ci['upper'])}]。")
        elif ci["design"] == "correlation":
            notes.append(f"{ci['x']} 与 {ci['y']}：Pearson r={fmt(ci['estimate'])}，Fisher-z {level} CI [{fmt(ci['lower'])}, {fmt(ci['upper'])}]。")
        elif ci["design"] == "simple_linear_regression" and ci["parameter"] == "slope":
            notes.append(f"回归斜率：{ci['x']} 每增加 1 单位，{ci['y']} 的条件均值估计改变 {fmt(ci['estimate'])}，{level} CI [{fmt(ci['lower'])}, {fmt(ci['upper'])}]。")
    if notes:
        result["interpretation"] = notes + [x for x in result["interpretation"] if x not in notes]


def render_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines.extend("| " + " | ".join(str(x).replace("|", "\\|") for x in row) + " |" for row in rows)
    return "\n".join(lines)


def render_report(result):
    lines = ["# Estimand-driven inference report", "", f"- case_id: `{result.get('case_id')}`",
             f"- status: **{result.get('status')}**", f"- design: `{json.dumps(result.get('design'), ensure_ascii=False)}`", "",
             "本报告由 `result.json` 的同一结果对象直接渲染；SVG 是文本矢量图。", "", "## Cleaning", ""]
    cleaning = result.get("cleaning") or {}
    dup = cleaning.get("exact_duplicates")
    if dup:
        lines += [f"完全重复行：{dup['count']}；政策：`{dup['policy']}`；删除：{dup['removed']}。", dup["definition"], ""]
    lines += [f"异常值政策：{cleaning.get('outlier_policy', 'retain')}。", ""]
    for item in cleaning.get("analyses", []):
        lines.append(f"- `{item.get('analysis')}`: `{json.dumps(item, ensure_ascii=False)}`")
    lines += ["", "## Descriptive statistics", ""]
    for block in result.get("descriptive") or []:
        lines.append(f"### {block.get('analysis')}")
        lines.append("")
        if "groups" in block:
            rows = []
            for name, stats in block["groups"].items():
                rows.append([name, stats.get("n"), fmt(stats.get("mean")), fmt(stats.get("sd")), fmt(stats.get("median")),
                             fmt(stats.get("min")), fmt(stats.get("max"))])
            lines += [render_table(["group", "n", "mean", "SD", "median", "min", "max"], rows), ""]
        else:
            for key, stats in block.items():
                if isinstance(stats, dict) and "n" in stats:
                    lines.append(f"- {stats.get('name', key)}: n={stats['n']}, mean={fmt(stats.get('mean'))}, SD={fmt(stats.get('sd'))}, median={fmt(stats.get('median'))}, range=[{fmt(stats.get('min'))}, {fmt(stats.get('max'))}]")
            lines.append("")
    lines += ["## Hypothesis tests", ""]
    test_rows = []
    for t in result.get("hypothesis_test") or []:
        test_rows.append([t.get("design"), t.get("outcome") or f"{t.get('y')}~{t.get('x')}", t.get("method"),
                          fmt(t.get("statistic")), fmt(t.get("df")), fmt(t.get("p_value")), fmt(t.get("p_adjusted_BH"))])
    lines += [render_table(["design", "outcome", "method", "t", "df", "raw p", "BH p"], test_rows) if test_rows else "未执行可识别的假设检验。", "",
              "## Effect sizes", ""]
    for e in result.get("effect_size") or []:
        lines.append(f"- {e.get('measure')}: **{fmt(e.get('estimate'))}**; `{json.dumps(e, ensure_ascii=False)}`")
    if not result.get("effect_size"):
        lines.append("不可估计或未执行。")
    lines += ["", "## Confidence intervals", ""]
    for ci in result.get("confidence_interval") or []:
        lines.append(f"- `{json.dumps(ci, ensure_ascii=False)}`")
    if not result.get("confidence_interval"):
        lines.append("不可估计或未执行。")
    lines += ["", "## Multiplicity", "", f"`{json.dumps(result.get('multiplicity'), ensure_ascii=False)}`", "",
              "## Interpretation", ""]
    lines += [f"- {x}" for x in result.get("interpretation") or ["尚无解释；请先解决 exceptions。"]]
    lines += ["", "区间包含零不等同于证明无效，区间不包含零也不证明因果、临床意义或实际重要性。", "",
              "## Visualizations", ""]
    for v in result.get("visualizations") or []:
        lines += [f"### {v.get('kind')}", "", f"![{v.get('kind')}]({v.get('path')})", ""]
    if not result.get("visualizations"):
        lines.append("无可用图。")
    if result.get("diagnostics"):
        lines += ["## Residual diagnostics", "", f"`{json.dumps(result['diagnostics'], ensure_ascii=False)}`", ""]
    for heading, key in (("Uncertainty", "uncertainty"), ("Limitations", "limitations"),
                         ("Exceptions", "exceptions"), ("Change records", "change_records")):
        lines += [f"## {heading}", ""]
        values = result.get(key) or []
        lines += [f"- {json.dumps(x, ensure_ascii=False)}" for x in values] or ["无。"]
        lines.append("")
    lines += ["## Sources and SHA256", ""]
    for source in result.get("sources") or []:
        lines.append(f"- `{source.get('role')}` `{source.get('path')}`")
        lines.append(f"  SHA256 `{source.get('sha256')}`")
    lines += ["", "数值方法：t 分布使用正则化不完全 Beta 连分式；分位数使用二分反解。详见 `references/estimands-and-intervals.md`。", ""]
    return "\n".join(lines)


def load_contract(case, args, case_path):
    if args.output_contract:
        return read_json(args.output_contract), args.output_contract
    value = case.get("output_contract")
    if isinstance(value, dict):
        return value, None
    if isinstance(value, str):
        path = Path(value)
        if not path.is_absolute():
            path = case_path.parent / path
        return read_json(path), str(path)
    return {}, None


def run(args):
    case_path = Path(args.case)
    task_path = Path(args.task)
    case, task_text, contract, contract_path = {}, "", {}, None
    requested = []
    result = initial_result(str(args.case_id or "unknown"), requested)
    save_state(result, args.output_dir, args.work_dir, requested, early=True)
    try:
        case = read_json(case_path)
        task_text = Path(task_path).read_text(encoding="utf-8-sig")
        contract, contract_path = load_contract(case, args, case_path)
        requested = contract_fields(contract)
        case_id = str(args.case_id or case.get("case_id") or case.get("id") or "unknown")
        result = initial_result(case_id, requested)
        result["exceptions"] = []
        spec = merged_spec(case, task_text)
        alpha = float(spec.get("alpha", .05))
        if not 0 < alpha < 1:
            raise ValueError("alpha 必须在 (0,1) 内。")
        data_paths = list(args.data or [])
        if not data_paths:
            candidate = spec.get("data") or spec.get("data_file") or spec.get("dataset")
            candidates = candidate if isinstance(candidate, list) else ([candidate] if candidate else [])
            declared = spec.get("sources") or spec.get("materials") or []
            if isinstance(declared, dict):
                declared = list(declared.values())
            if not isinstance(declared, list):
                declared = [declared]
            for item in declared:
                if isinstance(item, str):
                    candidates.append(item)
                elif isinstance(item, dict) and (item.get("path") or item.get("file")):
                    candidates.append(item.get("path") or item.get("file"))
            for value in candidates:
                if not isinstance(value, str):
                    continue
                p = Path(value)
                p = p if p.is_absolute() else case_path.parent / p
                if p.suffix.lower() in {".csv", ".sqlite", ".sqlite3", ".db"}:
                    data_paths.append(str(p))
        if not data_paths:
            discovered = sorted(p for p in case_path.parent.iterdir()
                                if p.is_file() and p.suffix.lower() in {".csv", ".sqlite", ".sqlite3", ".db"})
            if len(discovered) == 1:
                data_paths = [str(discovered[0])]
            elif len(discovered) > 1:
                raise ValueError("发现多个数据源；请用 --data 明确选择，避免把不同数据集按行拼接。")
        if not data_paths:
            raise ValueError("没有数据；使用 --data 指定 CSV/SQLite，或在 case 中指定 data_file。")
        sources = [source_record(case_path, "case"), source_record(task_path, "task")]
        if contract_path:
            sources.append(source_record(contract_path, "output_contract"))
        rows = []
        for data_path in data_paths:
            path = Path(data_path)
            suffix = path.suffix.lower()
            if suffix in {".sqlite", ".sqlite3", ".db"}:
                loaded = read_sqlite_rows(path, spec.get("table"))
            elif suffix == ".csv":
                loaded = read_csv_rows(path)
            else:
                raise ValueError(f"不支持的数据格式: {path.suffix}")
            rows.extend(loaded)
            record = source_record(path, "data")
            record["rows_read"] = len(loaded)
            sources.append(record)
        result["sources"] = sources
        if not rows:
            raise ValueError("数据源没有观测行。")
        rows, duplicate_info = deduplicate(rows, spec.get("duplicate_policy", "keep"))
        result["cleaning"]["exact_duplicates"] = duplicate_info
        result["cleaning"]["rows_after_duplicate_policy"] = len(rows)
        deduplicated_path = Path(args.output_dir) / "deduplicated.csv"
        deduplicated_path.parent.mkdir(parents=True, exist_ok=True)
        write_deduplicated_csv(deduplicated_path, rows)
        result["artifacts"] = {
            "deduplicated_csv": "deduplicated.csv",
            "deduplicated_csv_sha256": sha256(deduplicated_path),
            "report": "report.md",
            "note": "快照仅应用整行重复政策；缺失/非数值按各分析字段排除，详见 cleaning.analyses。",
        }
        result["reproducibility"] = {
            "python_version": sys.version.split()[0],
            "pipeline_sha256": sha256(Path(__file__).resolve()),
            "random_seed": None,
            "deterministic": True,
        }
        result["change_records"].append({"stage": "cleaning", "action": "exact_duplicate_policy",
                                         "count": duplicate_info["count"], "removed": duplicate_info["removed"],
                                         "artifact": "deduplicated.csv"})
        design = str(spec.get("design") or "").lower().replace("-", "_").replace(" ", "_")
        inferred = False
        if not design:
            inferred = True
            if spec.get("pair") or spec.get("id") and spec.get("group"):
                design = "paired"
            elif spec.get("group"):
                design = "independent"
            elif spec.get("x") and spec.get("y"):
                design = "correlation"
            else:
                design = "descriptive"
            result["limitations"].append("未显式给出 design；仅按字段作保守推断。相关而非回归是 x/y 的默认方向无关选择；请确认设计。")
        aliases = {"welch": "independent", "two_group": "independent", "two_independent_groups": "independent",
                   "independent_two_group": "independent", "paired_t": "paired", "pearson": "correlation",
                   "linear_regression": "simple_linear_regression", "regression": "simple_linear_regression",
                   "k_group": "independent", "multi_group": "independent"}
        design = aliases.get(design, design)
        result["design"] = {"name": design, "inferred": inferred, "alpha": alpha,
                            "group": spec.get("group"), "outcome": spec.get("outcome") or spec.get("outcomes"),
                            "pair": spec.get("pair"), "id": spec.get("id"), "x": spec.get("x"), "y": spec.get("y")}
        result["uncertainty"] = [
            "区间与 p 值是模型条件下的频率学不确定性，不是参数落在本次区间内的后验概率。",
            "t 分布 CDF 由标准库不完全 Beta 连分式近似，分位数由二分反解；未使用第三方统计包。",
            "缺失/非数值按分析排除；样本量变化会影响代表性与精度。"]
        result["limitations"] += [
            "不执行 D'Agostino/Levene 或任何正态性/方差齐性门槛；独立两组默认 Welch。",
            "原始观测全部保留绘图；没有自动异常值删除。小样本、重尾、异方差和相依性仍可能影响覆盖率。",
            "观察性比较、相关和回归不自动支持因果解释；回归诊断不能证明模型正确。"]
        if inferred:
            result["exceptions"].append({"stage": "design", "message": "设计由字段推断，结果标为 partial；请在 task/case 显式指定 design。"})
        outcomes = spec.get("outcomes") or spec.get("outcome")
        if isinstance(outcomes, str):
            outcomes = [x.strip() for x in outcomes.split(",") if x.strip()]
        if not outcomes:
            outcomes = [None]
        svg_requests = []
        if design == "independent":
            if not outcomes or outcomes == [None]:
                raise ValueError("independent 设计需要 outcome 或 outcomes。")
            for outcome in outcomes:
                try:
                    analyze_independent(result, rows, spec, outcome, alpha, svg_requests)
                except Exception as exc:
                    result["exceptions"].append({"stage": "independent", "outcome": outcome, "message": str(exc)})
        elif design == "paired":
            analyze_paired(result, rows, spec, outcomes[0], alpha, svg_requests)
        elif design == "correlation":
            analyze_correlation(result, rows, spec, alpha, svg_requests)
        elif design == "simple_linear_regression":
            analyze_regression(result, rows, spec, alpha, svg_requests)
        elif design == "descriptive":
            result["limitations"].append("信息不足以识别支持的 estimand；仅保存数据与清洗信息，未执行推断。")
            result["exceptions"].append({"stage": "design", "message": "需要 design 及相应字段。"})
        else:
            result["exceptions"].append({"stage": "design", "message": f"未实现 design={design}；没有以其他检验替代。"})
        bh_adjust(result)
        build_interpretations(result)
        visualizations = []
        if svg_requests:
            # Multiple outcomes receive separate, deterministic SVG files.
            for i, (kind, data) in enumerate(svg_requests):
                if kind == "group":
                    content = group_svg(data)
                elif kind == "correlation":
                    content = correlation_svg(data)
                else:
                    content = regression_svg(data)
                filename = "analysis.svg" if len(svg_requests) == 1 else f"analysis_{i+1}.svg"
                path = Path(args.output_dir) / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                visualizations.append({"kind": kind, "path": filename, "sha256": sha256(path),
                                       "outcome": data.get("outcome") or data.get("y")})
            result["visualizations"] = visualizations
            result["artifacts"]["visualizations"] = visualizations
        sync_contract(result, requested)
        known_contract_names = set(BASE_FIELDS) | set(ALIASES)
        unknown = [name for name in requested if name not in known_contract_names and name.lower() not in ALIASES]
        for name in unknown:
            result[name] = None
        for name in requested:
            if name not in result:
                result[name] = None
                if name not in unknown:
                    unknown.append(name)
        if unknown:
            result["exceptions"].append({"stage": "output_contract", "message": "未识别的合同字段保留为 null", "fields": unknown})
        has_failure = bool(result["exceptions"])
        if not result["hypothesis_test"] and design != "descriptive":
            has_failure = True
        result["status"] = "partial" if has_failure else "complete"
        result["change_records"].append({"stage": "reporting", "action": "rendered_from_result_object",
                                         "svg_count": len(visualizations), "numeric_binding": "same in-memory values"})
        save_state(result, args.output_dir, args.work_dir, requested)
        return 2 if result["status"] == "partial" else 0
    except Exception as exc:
        result["status"] = "failed" if not result.get("descriptive") else "partial"
        result["exceptions"].append({"stage": "runtime", "message": f"{type(exc).__name__}: {exc}"})
        result["change_records"].append({"stage": "termination", "action": "saved honest non-complete output"})
        for name in requested:
            if name not in result:
                result[name] = None
        save_state(result, args.output_dir, args.work_dir, requested)
        return 1 if result["status"] == "failed" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description="Estimand-driven inference with direct JSON-to-report/SVG numeric bindings.")
    parser.add_argument("--case", default="/input/case.json", help="case JSON (default: /input/case.json)")
    parser.add_argument("--task", default="/input/task.md", help="task Markdown (default: /input/task.md)")
    parser.add_argument("--data", action="append", help="CSV or SQLite path; repeat to concatenate inputs")
    parser.add_argument("--output-contract", help="optional output contract JSON; otherwise case.output_contract")
    parser.add_argument("--case-id", help="override case_id")
    parser.add_argument("--work-dir", default="/app/work", help="partial/snapshot directory (default: /app/work)")
    parser.add_argument("--output-dir", default="/app/output", help="final output directory (default: /app/output)")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
