#!/usr/bin/env python3
"""Estimand-first independent-group inference with cross-artifact evidence IDs.

Python 3.10+. No normality-test gate is used. The primary analysis is declared
before distribution diagnostics: Welch mean differences for two groups and
Welch omnibus plus all pairwise Welch contrasts for three or more groups.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import re
import sqlite3
import sys
import traceback
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import scipy
from scipy import stats

PIPELINE_VERSION = "1.1.0"
DEFAULT_SEED = 20261225
SYNTHETIC_NOTICE = "合成示例：仅用于验证 Skill 流程，不是正式案例答案。"
DATA_SUFFIXES = {".csv", ".tsv", ".txt", ".sqlite", ".sqlite3", ".db"}
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1")


class InputError(RuntimeError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def stable_id(*parts: Any) -> str:
    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return "EV-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def clean_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): clean_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, Path):
        return str(value)
    return value


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(clean_json(value), ensure_ascii=False, indent=2,
                               allow_nan=False) + "\n", encoding="utf-8")


def fmt(value: Any) -> str:
    if value is None:
        return "不可估计"
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(x):
        return "不可估计"
    return f"{x:.6g}"


def p_fmt(value: Any) -> str:
    if value is None:
        return "不可估计"
    x = float(value)
    return "<0.0001" if x < 0.0001 else fmt(x)


def deep_values(obj: Any, keys: Iterable[str]) -> list[Any]:
    wanted = {k.lower() for k in keys}
    found: list[Any] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in wanted:
                found.append(value)
            found.extend(deep_values(value, wanted))
    elif isinstance(obj, list):
        for value in obj:
            found.extend(deep_values(value, wanted))
    return found


def first_string(obj: Any, keys: Iterable[str]) -> str | None:
    for value in deep_values(obj, keys):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def role_from_dictionary(case: dict[str, Any], role: str) -> str | None:
    aliases = {
        "group": {"group", "grouping", "factor", "class", "categorical_predictor"},
        "outcome": {"outcome", "response", "dependent", "endpoint", "target"},
    }[role]
    answer: str | None = None

    def visit(x: Any) -> None:
        nonlocal answer
        if answer is not None:
            return
        if isinstance(x, dict):
            name = next((x.get(k) for k in ("name", "column", "field", "variable")
                         if isinstance(x.get(k), str)), None)
            r = x.get("role", x.get("type"))
            if name and isinstance(r, str) and r.lower() in aliases:
                answer = name
                return
            for v in x.values():
                visit(v)
        elif isinstance(x, list):
            for v in x:
                visit(v)
    visit(case)
    return answer


def unit_from_dictionary(case: dict[str, Any], outcome: str) -> str | None:
    answer: str | None = None

    def visit(x: Any) -> None:
        nonlocal answer
        if answer is not None:
            return
        if isinstance(x, dict):
            name = next((x.get(k) for k in ("name", "column", "field", "variable")
                         if isinstance(x.get(k), str)), None)
            if name == outcome:
                unit = next((x.get(k) for k in ("unit", "units", "uom")
                             if isinstance(x.get(k), str) and x.get(k).strip()), None)
                if unit:
                    answer = unit.strip()
                    return
            for value in x.values():
                visit(value)
        elif isinstance(x, list):
            for value in x:
                visit(value)
    visit(case)
    return answer


GENERIC_FIELD_PARTS = {"cm", "kg", "m3", "mpa", "days", "of", "the", "and"}


def field_parts(column: str) -> list[str]:
    """Return meaningful underscore/space-separated field tokens for task matching."""
    return [part for part in re.split(r"[_\s\-]+", column.lower())
            if len(part) >= 2 and part not in GENERIC_FIELD_PARTS]


def field_match_spans(task: str, column: str) -> list[re.Match[str]]:
    patterns = [re.escape(column)] + [re.escape(part) for part in field_parts(column)]
    matches: list[re.Match[str]] = []
    for pattern in dict.fromkeys(patterns):
        matches.extend(re.finditer(r"(?<![A-Za-z0-9_])" + pattern + r"(?![A-Za-z0-9_])",
                                   task, flags=re.I))
    return matches


def task_mentions_field(task: str, column: str) -> bool:
    return bool(field_match_spans(task, column))


def resolve_column_segment(value: str, columns: list[str]) -> tuple[str, bool]:
    if value in columns:
        return value, False
    matches = [column for column in columns if value.lower() in field_parts(column)]
    return (matches[0], True) if len(matches) == 1 else (value, False)


def configured_role(case: dict[str, Any], task: str, columns: list[str], role: str) -> tuple[str | None, str]:
    keys = {
        "group": ("group_column", "group_field", "grouping_variable", "group",
                  "factor_column", "class_column", "treatment_column"),
        "outcome": ("outcome_column", "outcome_field", "outcome", "response_column",
                    "response", "dependent_variable", "value_column", "endpoint",
                    "target_column"),
    }[role]
    value = first_string(case, keys) or role_from_dictionary(case, role)
    if value:
        resolved, segment_match = resolve_column_segment(value, columns)
        return resolved, "case_constraints_or_data_dictionary" + ("_underscore_segment" if segment_match else "")
    # A field explicitly printed in task.md next to a role word outranks inference.
    # Match both the full name and meaningful underscore-separated segments, so a
    # task saying "age" or "strength" can select age_days/compressive_strength_mpa.
    words = (("group", "分组", "组别", "类别", "factor", "class", "species")
             if role == "group" else
             ("outcome", "结局", "响应", "因变量", "测量", "比较", "response", "target", "strength"))
    lowered_words = {word.lower() for word in words}
    # Prefer a field token that is itself role-defining (class/species/strength)
    # over a nearby token merely sharing the same 100-character window.
    for direct_pass in (True, False):
        for col in columns:
            for match in field_match_spans(task, col):
                if (match.group(0).lower() in lowered_words) != direct_pass:
                    continue
                window = task[max(0, match.start() - 100):match.end() + 100].lower()
                if any(w.lower() in window for w in words):
                    return col, "task_explicit_field"
    return None, "not_declared"


def infer_roles(df: pd.DataFrame, case: dict[str, Any], task: str) -> tuple[str, str, list[str], dict[str, str]]:
    columns = [str(c) for c in df.columns]
    df.columns = columns
    group, group_method = configured_role(case, task, columns, "group")
    outcome, outcome_method = configured_role(case, task, columns, "outcome")
    uncertainty: list[str] = []
    if group and group not in columns:
        raise InputError(f"Declared group field {group!r} is absent from selected data columns: {columns}")
    if outcome and outcome not in columns:
        raise InputError(f"Declared outcome field {outcome!r} is absent from selected data columns: {columns}")
    if not group:
        candidates = []
        for col in columns:
            nunique = int(df[col].nunique(dropna=True))
            if 2 <= nunique <= 10:
                if not pd.api.types.is_numeric_dtype(df[col]) or nunique <= 6:
                    counts = df[col].value_counts(dropna=True)
                    if len(counts) >= 2 and int(counts.min()) >= 2:
                        task_bonus = 1 if task_mentions_field(task, col) else 0
                        candidates.append((task_bonus, -nunique, col))
        if not candidates:
            raise InputError("No defensible independent grouping field was declared or inferred; continuous outcomes are not silently discretized.")
        group = sorted(candidates)[-1][2]
        group_method = "automatic_inference_unconfirmed"
        uncertainty.append(f"分组字段 {group!r} 为自动推断，须由研究者结合数据字典确认；未对连续变量自动分组。")
    if not outcome:
        candidates = []
        for col in columns:
            if col == group:
                continue
            numeric = pd.to_numeric(df[col], errors="coerce")
            if int(numeric.notna().sum()) >= 4 and int(numeric.nunique(dropna=True)) > 1:
                task_bonus = 1 if task_mentions_field(task, col) else 0
                candidates.append((task_bonus, col))
        if not candidates:
            raise InputError("No numeric outcome field was declared or inferable.")
        outcome = sorted(candidates, reverse=True)[0][1]
        outcome_method = "automatic_inference_unconfirmed"
        uncertainty.append(f"结局字段 {outcome!r} 为自动推断，须由研究者确认方向、单位和科学意义。")
    return group, outcome, uncertainty, {"group": group_method, "outcome": outcome_method}


def declared_path_strings(case: Any) -> list[str]:
    paths: list[str] = []
    path_keys = {"path", "file", "filename", "data_file", "database_file", "sqlite_file", "csv_file"}

    def visit(x: Any, parent_key: str = "") -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                visit(v, str(k).lower())
        elif isinstance(x, list):
            for v in x:
                visit(v, parent_key)
        elif isinstance(x, str) and parent_key in path_keys:
            if Path(x).suffix.lower() in DATA_SUFFIXES:
                paths.append(x)
    visit(case)
    return paths


def resolve_declared(case_path: Path, materials: Path, raw: str) -> Path | None:
    p = Path(raw).expanduser()
    candidates = [p] if p.is_absolute() else [case_path.parent / p, materials / p]
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.is_file() and resolved.suffix.lower() in DATA_SUFFIXES:
            return resolved
    return None


def dictionary_field_names(case: dict[str, Any]) -> list[str]:
    """Extract field order only from data-dictionary-like case structures."""
    names: list[str] = []
    dictionary_keys = {"data_dictionary", "data_dict", "data_dictionary_fields",
                       "variables", "fields", "columns"}
    name_keys = ("name", "column", "field", "variable", "column_name", "field_name")

    def add(value: Any) -> None:
        if isinstance(value, str) and value.strip():
            names.append(value.strip())

    def extract(value: Any, explicit_dictionary: bool) -> None:
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    add(next((item.get(key) for key in name_keys
                              if isinstance(item.get(key), str)), None))
                else:
                    add(item)
        elif isinstance(value, dict):
            direct = next((value.get(key) for key in name_keys
                           if isinstance(value.get(key), str)), None)
            if direct:
                add(direct)
            else:
                wrappers = [key for key in ("fields", "columns", "variables") if key in value]
                if wrappers:
                    for key in wrappers:
                        extract(value[key], explicit_dictionary)
                    return
                for key, descriptor in value.items():
                    # Scalar mappings are accepted only for an explicitly named
                    # data dictionary; otherwise require descriptor objects so
                    # constraints.fields={group: arm, outcome: y} is not misread.
                    if isinstance(descriptor, dict) or explicit_dictionary:
                        add(key)

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = str(key).lower()
                if normalized == "output_contract":
                    continue
                if normalized in dictionary_keys:
                    extract(child, normalized.startswith("data_"))
                if isinstance(child, (dict, list)):
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(case)
    return list(dict.fromkeys(names))


def numeric_column(series: pd.Series) -> bool:
    present = series.notna() & series.astype("string").str.strip().ne("")
    if not bool(present.any()):
        return False
    converted = pd.to_numeric(series.loc[present], errors="coerce")
    return bool(converted.notna().all() and np.isfinite(converted.to_numpy(float)).all())


def looks_like_header(raw: pd.DataFrame) -> bool:
    """Use column type transitions, never a dataset filename, to detect a header."""
    if len(raw) < 2:
        return True
    first = raw.iloc[0]
    rest = raw.iloc[1:]
    data_votes = 0
    header_votes = 0
    first_values: list[str] = []
    for column in raw.columns:
        value = "" if pd.isna(first[column]) else str(first[column]).strip()
        first_values.append(value)
        first_numeric = _is_number(value)
        remaining = rest[column]
        present = remaining.notna() & remaining.astype("string").str.strip().ne("")
        numeric_ratio = (float(pd.to_numeric(remaining.loc[present], errors="coerce").notna().mean())
                         if bool(present.any()) else 0.0)
        if numeric_ratio >= 0.8:
            if first_numeric:
                data_votes += 1
            elif value:
                header_votes += 1
    if data_votes:
        return False
    if header_votes:
        return True
    # Preserve the old interpretation for all-text files: nonnumeric first-row
    # identifiers are a header. Mixed numeric/data-shaped rows were handled above.
    return bool(all(first_values) and all(not _is_number(value) for value in first_values))


def _is_number(value: str) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def standard_no_header_names(raw: pd.DataFrame, case: dict[str, Any]) -> tuple[list[str], str]:
    width = raw.shape[1]
    dictionary_names = dictionary_field_names(case)
    if len(dictionary_names) == width and len(set(dictionary_names)) == width:
        return dictionary_names, "case_data_dictionary_order"

    if width == 5 and all(numeric_column(raw.iloc[:, i]) for i in range(4)):
        labels = raw.iloc[:, 4].dropna().astype("string").str.strip()
        if len(labels) and bool(labels.str.match(r"^Iris-.+").all()) and labels.nunique() >= 2:
            return ["sepal_length", "sepal_width", "petal_length", "petal_width", "species"], "uci_iris_structure"

    if width == 14 and all(numeric_column(raw.iloc[:, i]) for i in range(width)):
        classes = pd.to_numeric(raw.iloc[:, 0], errors="coerce").dropna().to_numpy(float)
        if (len(classes) and np.allclose(classes, np.round(classes))
                and 2 <= len(np.unique(classes)) <= 10):
            return ["class", "alcohol", "malic_acid", "ash", "alcalinity_of_ash", "magnesium",
                    "total_phenols", "flavanoids", "nonflavanoid_phenols", "proanthocyanins",
                    "color_intensity", "hue", "od280_od315_of_diluted_wines", "proline"], "uci_wine_structure"

    if width == 9 and all(numeric_column(raw.iloc[:, i]) for i in range(width)):
        values = raw.apply(pd.to_numeric, errors="coerce").to_numpy(float)
        ages = pd.to_numeric(raw.iloc[:, 7], errors="coerce").dropna().to_numpy(float)
        if (np.isfinite(values).all() and (values >= 0).all() and len(ages)
                and np.allclose(ages, np.round(ages)) and (ages > 0).all()):
            return ["cement", "blast_furnace_slag", "fly_ash", "water", "superplasticizer",
                    "coarse_aggregate", "fine_aggregate", "age_days",
                    "compressive_strength_mpa"], "uci_concrete_structure"

    return [f"column_{i + 1}" for i in range(width)], "positional_fallback_unconfirmed"


def read_delimited(path: Path, case: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    errors = []
    for encoding in ENCODINGS:
        try:
            def parse(header: int | None) -> pd.DataFrame:
                if path.suffix.lower() == ".tsv":
                    return pd.read_csv(path, sep="\t", encoding=encoding, header=header)
                return pd.read_csv(path, sep=None, engine="python", encoding=encoding, header=header)

            delimiter = "\\t" if path.suffix.lower() == ".tsv" else "sniffed"
            raw = parse(None)
            if raw.shape[1] < 2:
                raise ValueError("fewer than two parsed columns")
            header_detected = looks_like_header(raw)
            parse_info: dict[str, Any] = {
                "encoding": encoding, "delimiter": delimiter, "parse_errors": errors,
                "header_detected": header_detected,
                "header_mode": "source_header" if header_detected else "no_header",
            }
            if header_detected:
                df = parse(0)
                parse_info["column_name_source"] = "source_header"
            else:
                df = raw.copy()
                names, name_source = standard_no_header_names(raw, case)
                df.columns = names
                parse_info.update({
                    "column_name_source": name_source,
                    "generated_column_names": True,
                    "first_data_row_preserved": True,
                    "naming_uncertainty": (
                        f"检测到无表头；首行已保留为数据。字段名仅按 {name_source} 补名，未补数据或答案；"
                        "名称及角色仍须结合 case 数据字典/任务复核。"
                    ),
                })
            return df, parse_info
        except (UnicodeDecodeError, UnicodeError, pd.errors.ParserError, ValueError) as exc:
            errors.append(f"{encoding}: {type(exc).__name__}: {exc}")
    raise InputError(f"Could not parse {path}: {' | '.join(errors[-2:])}")


def sqlite_candidates(path: Path, preferred_table: str | None) -> list[dict[str, Any]]:
    answer = []
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            con.execute("PRAGMA query_only=ON")
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            if preferred_table:
                tables = ([preferred_table] if preferred_table in tables else []) + [t for t in tables if t != preferred_table]
            for table in tables[:30]:
                quoted = table.replace('"', '""')
                try:
                    df = pd.read_sql_query(f'SELECT * FROM "{quoted}"', con)
                    answer.append({"df": df, "path": path, "kind": "sqlite", "table": table,
                                   "query": f'SELECT * FROM "{quoted}"', "parse": {}})
                except Exception as exc:  # retain per-table query failure
                    answer.append({"df": None, "path": path, "kind": "sqlite", "table": table,
                                   "error": f"{type(exc).__name__}: {exc}"})
        finally:
            con.close()
    except Exception as exc:
        answer.append({"df": None, "path": path, "kind": "sqlite", "table": None,
                       "error": f"{type(exc).__name__}: {exc}"})
    return answer


def load_candidates(case_path: Path, case: dict[str, Any], materials: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    declared = []
    missing_declared = []
    for raw in declared_path_strings(case):
        p = resolve_declared(case_path, materials, raw)
        if p:
            declared.append(p)
        else:
            missing_declared.append(raw)
    discovered = sorted(p for p in materials.rglob("*") if p.is_file() and p.suffix.lower() in DATA_SUFFIXES)
    paths = list(dict.fromkeys(declared + [p.resolve() for p in discovered]))
    if not paths:
        raise InputError(f"No CSV/TSV/TXT/SQLite data found under {materials} or in case declarations.")
    candidates: list[dict[str, Any]] = []
    source_log: list[dict[str, Any]] = [{"file": x, "status": "declared_but_not_found"} for x in missing_declared]
    preferred_table = first_string(case, ("sqlite_table", "table_name"))
    for path in paths:
        try:
            if path.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
                found = sqlite_candidates(path, preferred_table)
                for item in found:
                    if item.get("df") is not None:
                        item["df"].columns = [str(c) for c in item["df"].columns]
                        candidates.append(item)
                        source_log.append({"file": str(path), "table": item["table"], "status": "read",
                                           "rows": len(item["df"]), "sha256": sha256_file(path)})
                    else:
                        source_log.append({"file": str(path), "table": item.get("table"),
                                           "status": "query_failed", "error": item.get("error")})
            else:
                df, parse = read_delimited(path, case)
                df.columns = [str(c) for c in df.columns]
                candidates.append({"df": df, "path": path, "kind": "delimited", "table": None,
                                   "query": None, "parse": parse})
                source_log.append({"file": str(path), "status": "read", "rows": len(df),
                                   "sha256": sha256_file(path), **parse})
        except Exception as exc:
            source_log.append({"file": str(path), "status": "read_failed", "error": f"{type(exc).__name__}: {exc}"})
    if not candidates:
        raise InputError("All discovered/declared data sources failed to parse; see sources log.")
    return candidates, source_log


def select_candidate(candidates: list[dict[str, Any]], case: dict[str, Any], task: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ranked = []
    for index, candidate in enumerate(candidates):
        df = candidate["df"]
        columns = [str(c) for c in df.columns]
        group, gm = configured_role(case, task, columns, "group")
        outcome, om = configured_role(case, task, columns, "outcome")
        score = min(len(df), 1_000_000) / 1_000_000
        score += 100 * bool(group and group in columns) + 100 * bool(outcome and outcome in columns)
        score += sum(2 for c in columns if task_mentions_field(task, c))
        ranked.append((score, index, group, outcome, gm, om))
    ranked.sort(reverse=True)
    best = ranked[0]
    selected = candidates[best[1]]
    audit = [{"source": str(candidates[i]["path"]), "table": candidates[i].get("table"),
              "score": score, "declared_group": g, "declared_outcome": o}
             for score, i, g, o, _, _ in ranked]
    return selected, audit


def unsupported_design(case: dict[str, Any], task: str) -> str | None:
    design_values = deep_values(case, ("design", "study_design", "paired", "repeated_measures"))
    design_text = " ".join(str(v) for v in design_values).lower()
    combined = design_text + " " + task.lower()
    if any(word in combined for word in ("paired", "配对", "repeated measure", "重复测量", "within-subject", "matched pairs")):
        if not any(word in combined for word in ("not paired", "非配对", "independent groups", "独立分组")):
            return "检测到配对/重复测量语境；当前脚本仅支持独立组，未硬算 Welch/Mann–Whitney/Kruskal。"
    return None


def holm_adjust(p_values: list[float | None]) -> list[float | None]:
    valid = [(i, float(p)) for i, p in enumerate(p_values) if p is not None and math.isfinite(float(p))]
    valid.sort(key=lambda z: z[1])
    adjusted: list[float | None] = [None] * len(p_values)
    running = 0.0
    m = len(valid)
    for rank, (original, p) in enumerate(valid):
        running = max(running, min(1.0, (m - rank) * p))
        adjusted[original] = running
    return adjusted


def distribution_diagnostics(x: np.ndarray, seed: int) -> dict[str, Any]:
    x = np.asarray(x, dtype=float)
    answer: dict[str, Any] = {"n": len(x), "skewness": float(stats.skew(x, bias=False)) if len(x) >= 3 else None,
                              "note": "诊断仅描述分布，不用于门控或替换预先声明的 Welch 主分析。"}
    if len(x) < 3:
        answer["shapiro"] = {"status": "not_estimable", "reason": "n<3"}
    else:
        sampled = x
        if len(x) > 5000:
            rng = np.random.default_rng(seed)
            sampled = rng.choice(x, size=5000, replace=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            w, p = stats.shapiro(sampled)
        answer["shapiro"] = {"statistic": float(w), "p_value": float(p), "n_used": len(sampled),
                             "interpretation": "只作分布描述；p 值不触发主分析方法切换。"}
    return answer


def hedges_g(comp: np.ndarray, ref: np.ndarray) -> dict[str, Any]:
    n1, n0 = len(comp), len(ref)
    if n1 < 2 or n0 < 2:
        return {"name": "Hedges g", "value": None, "ci": None, "note": "每组至少需要 2 个观测。"}
    v1, v0 = np.var(comp, ddof=1), np.var(ref, ddof=1)
    df = n1 + n0 - 2
    sp2 = ((n1 - 1) * v1 + (n0 - 1) * v0) / df
    if sp2 <= 0 or not math.isfinite(sp2):
        return {"name": "Hedges g", "value": None, "ci": None,
                "note": "合并组内标准差为 0，标准化效应量不可估计；未用任意常数替代。"}
    d = (np.mean(comp) - np.mean(ref)) / math.sqrt(sp2)
    j = math.exp(math.lgamma(df / 2) - 0.5 * math.log(df / 2) - math.lgamma((df - 1) / 2))
    g = j * d
    var_g = (n1 + n0) / (n1 * n0) + g * g / (2 * df)
    se = math.sqrt(max(0.0, var_g))
    return {"name": "Hedges g", "value": float(g),
            "ci": {"level": 0.95, "lower": float(g - stats.norm.ppf(0.975) * se),
                   "upper": float(g + stats.norm.ppf(0.975) * se),
                   "method": "normal approximation to Hedges g sampling variance"},
            "note": "正号表示比较组高于参照组；区间为大样本近似，小样本须谨慎。"}


def welch_two(comp: np.ndarray, ref: np.ndarray) -> dict[str, Any]:
    comp, ref = np.asarray(comp, float), np.asarray(ref, float)
    n1, n0 = len(comp), len(ref)
    m1, m0 = float(np.mean(comp)), float(np.mean(ref))
    difference = m1 - m0
    base = {"estimate": difference, "comparison_mean": m1, "reference_mean": m0,
            "n_comparison": n1, "n_reference": n0}
    if n1 < 2 or n0 < 2:
        return {**base, "status": "not_estimable", "reason": "Welch 分析每组至少需要 2 个观测。"}
    v1, v0 = float(np.var(comp, ddof=1)), float(np.var(ref, ddof=1))
    a, b = v1 / n1, v0 / n0
    se2 = a + b
    if se2 <= 0 or not math.isfinite(se2):
        return {**base, "status": "not_estimable", "reason": "Welch 标准误为 0 或不可计算；未强制产生 p 值。"}
    df = se2 * se2 / (a * a / (n1 - 1) + b * b / (n0 - 1))
    se = math.sqrt(se2)
    t_stat = difference / se
    p = float(2 * stats.t.sf(abs(t_stat), df))
    critical = float(stats.t.ppf(0.975, df))
    return {**base, "status": "estimable", "se": se, "statistic": float(t_stat), "df": float(df),
            "p_value": p,
            "ci": {"level": 0.95, "lower": float(difference - critical * se),
                   "upper": float(difference + critical * se),
                   "method": "Welch–Satterthwaite t interval"}}


def make_pair_card(case_id: str, outcome: str, group: str, comp_name: str, ref_name: str,
                   comp: np.ndarray, ref: np.ndarray, source: dict[str, Any], seed: int,
                   unit: str) -> dict[str, Any]:
    eid = stable_id(case_id, outcome, group, ref_name, comp_name, "welch-pair-v1")
    w = welch_two(comp, ref)
    effect = hedges_g(comp, ref)
    ci = w.get("ci")
    diff = w["estimate"]
    if diff > 0:
        direction, zh_direction = "higher", "更高"
    elif diff < 0:
        direction, zh_direction = "lower", "更低"
    else:
        direction, zh_direction = "zero", "差值为 0"
    if ci:
        if ci["lower"] <= 0 <= ci["upper"]:
            uncertainty_sentence = "区间跨越 0，不能据此断言等效或证明没有差异。"
        else:
            uncertainty_sentence = "区间未跨越 0，但这不证明因果关系或实际重要性。"
    else:
        uncertainty_sentence = "区间不可估计，不能据此作等效或因果断言。"
    text = (f"比较组 {comp_name} 相对参照组 {ref_name} 的均值差（比较−参照）为 {fmt(diff)} {unit}；"
            f"比较组均值{zh_direction if zh_direction != '差值为 0' else '与参照组差值为 0'}。"
            f"95% Welch CI [{fmt(ci['lower']) if ci else '不可估计'}, {fmt(ci['upper']) if ci else '不可估计'}]，"
            f"Welch t={fmt(w.get('statistic'))}，df={fmt(w.get('df'))}，p={p_fmt(w.get('p_value'))}；"
            f"Hedges g={fmt(effect['value'])}，95% CI [{fmt(effect['ci']['lower']) if effect.get('ci') else '不可估计'}, "
            f"{fmt(effect['ci']['upper']) if effect.get('ci') else '不可估计'}]。{uncertainty_sentence}")
    sensitivity: dict[str, Any] = {"method": "Mann–Whitney U", "estimand": "两组秩分布/随机排序概率，不是算术均值差",
                                   "use": "预先声明的敏感性分析，不根据有利 p 值替换 Welch 主结果"}
    if len(comp) >= 1 and len(ref) >= 1:
        try:
            mw = stats.mannwhitneyu(comp, ref, alternative="two-sided", method="auto")
            rank_biserial = 2 * float(mw.statistic) / (len(comp) * len(ref)) - 1
            sensitivity.update({"statistic": float(mw.statistic), "p_value": float(mw.pvalue),
                                "rank_biserial": rank_biserial,
                                "direction": "正值与比较组较大秩一致，不能解释为均值效应量"})
        except ValueError as exc:
            sensitivity.update({"status": "not_estimable", "reason": str(exc)})
    diagnostics = {
        "comparison": distribution_diagnostics(comp, seed + 11),
        "reference": distribution_diagnostics(ref, seed + 29),
    }
    return {
        "evidence_id": eid, "analysis_role": "pairwise_primary", "status": w["status"],
        "estimand": "独立两组算术均值差：比较组−参照组；Welch 允许方差不等",
        "outcome": outcome, "group": group, "contrast": {"reference": ref_name, "comparison": comp_name},
        "estimate": {"name": "mean_difference", "value": diff, "units": unit},
        "raw_estimates": {"comparison_mean": w["comparison_mean"],
                          "reference_mean": w["reference_mean"], "n_comparison": w["n_comparison"],
                          "n_reference": w["n_reference"]},
        "confidence_intervals": {"estimate": ci, "effect": effect.get("ci")},
        "effect_size": effect,
        "test": {"method": "Welch two-sample t-test", "statistic": w.get("statistic"),
                 "df": w.get("df"), "p_value": w.get("p_value"), "alternative": "two-sided"},
        "multiplicity": {"method": None, "p_adjusted": None},
        "sensitivity_analyses": [sensitivity], "distribution_diagnostics": diagnostics,
        "numeric_direction": direction, "interpretation": text,
        "source_locators": [source],
        "figure_anchors": [
            {"file": "distribution.svg", "anchor": "distribution-all"},
            {"file": "pairwise_forest.svg", "anchor": f"forest-{eid}"},
        ],
        "limitations": [w.get("reason")] if w.get("reason") else ["观察性均值差不自动具有因果解释；实际重要性需领域阈值。"],
    }


def ordinary_omega(groups: list[np.ndarray]) -> float | None:
    all_values = np.concatenate(groups)
    k, n = len(groups), len(all_values)
    if k < 2 or n <= k:
        return None
    grand = float(np.mean(all_values))
    ssb = sum(len(g) * (float(np.mean(g)) - grand) ** 2 for g in groups)
    ssw = sum(float(np.sum((g - np.mean(g)) ** 2)) for g in groups)
    msw = ssw / (n - k)
    sst = ssb + ssw
    denominator = sst + msw
    if denominator <= 0:
        return None
    return float(max(0.0, (ssb - (k - 1) * msw) / denominator))


def welch_omnibus(groups: list[np.ndarray]) -> dict[str, Any]:
    k = len(groups)
    if k < 3 or any(len(g) < 2 for g in groups):
        return {"status": "not_estimable", "reason": "Welch omnibus 需要至少 3 组且每组 n≥2。"}
    variances = np.array([np.var(g, ddof=1) for g in groups], float)
    ns = np.array([len(g) for g in groups], float)
    if np.any(variances <= 0) or not np.all(np.isfinite(variances)):
        return {"status": "not_estimable", "reason": "至少一个组内方差为 0 或非有限，Welch 权重不可定义。"}
    weights = ns / variances
    means = np.array([np.mean(g) for g in groups])
    sw = float(np.sum(weights))
    weighted_mean = float(np.sum(weights * means) / sw)
    ratios = 1 - weights / sw
    c = float(np.sum(ratios * ratios / (ns - 1)))
    if c <= 0:
        return {"status": "not_estimable", "reason": "Welch 自由度修正项为 0。"}
    a = float(np.sum(weights * (means - weighted_mean) ** 2) / (k - 1))
    b = 2 * (k - 2) / (k * k - 1) * c
    f_stat = a / (1 + b)
    df2 = (k * k - 1) / (3 * c)
    p = float(stats.f.sf(f_stat, k - 1, df2))
    return {"status": "estimable", "statistic": float(f_stat), "df1": k - 1, "df2": float(df2),
            "p_value": p, "weighted_grand_mean": weighted_mean}


def make_omnibus_card(case_id: str, outcome: str, group: str, names: list[str], groups: list[np.ndarray],
                      source: dict[str, Any], seed: int, unit: str) -> dict[str, Any]:
    eid = stable_id(case_id, outcome, group, names, "welch-omnibus-v1")
    test = welch_omnibus(groups)
    means = [float(np.mean(g)) for g in groups]
    estimate = max(means) - min(means)
    omega = ordinary_omega(groups)
    rng = np.random.default_rng(seed + 101)
    boots = []
    for _ in range(400):
        sampled = [g[rng.integers(0, len(g), len(g))] for g in groups]
        value = ordinary_omega(sampled)
        if value is not None and math.isfinite(value):
            boots.append(value)
    effect_ci = ({"level": 0.95, "lower": float(np.percentile(boots, 2.5)),
                  "upper": float(np.percentile(boots, 97.5)),
                  "method": "fixed-n within-group percentile bootstrap, 400 resamples"}
                 if omega is not None and len(boots) >= 100 else None)
    try:
        h, kp = stats.kruskal(*groups)
        kruskal = {"method": "Kruskal–Wallis", "statistic": float(h), "p_value": float(kp),
                   "estimand": "秩分布差异，不是 Welch 均值差异；不因 p 值更有利而替换主分析"}
    except ValueError as exc:
        kruskal = {"method": "Kruskal–Wallis", "status": "not_estimable", "reason": str(exc),
                   "estimand": "秩分布差异，不是算术均值差"}
    text = (f"{len(groups)} 组的 Welch omnibus F={fmt(test.get('statistic'))}，df=({fmt(test.get('df1'))}, "
            f"{fmt(test.get('df2'))})，p={p_fmt(test.get('p_value'))}。组均值极差为 {fmt(estimate)} {unit}；"
            f"普通单因素方差分解的 ω²={fmt(omega)}，95% bootstrap CI "
            f"[{fmt(effect_ci['lower']) if effect_ci else '不可估计'}, {fmt(effect_ci['upper']) if effect_ci else '不可估计'}]。"
            "ω² 是效应幅度的普通方差分解敏感性描述，并非 Welch F 的检验统计量；omnibus 不指明哪组不同，也不证明因果。")
    return {
        "evidence_id": eid, "analysis_role": "multi_group_omnibus", "status": test["status"],
        "estimand": "多组总体算术均值是否全部相等；Welch 允许异方差",
        "outcome": outcome, "group": group,
        "contrast": {"groups": names},
        "estimate": {"name": "range_of_group_means", "value": estimate, "units": unit},
        "raw_estimates": {"group_means": dict(zip(names, means)), "weighted_grand_mean": test.get("weighted_grand_mean")},
        "confidence_intervals": {"estimate": None, "effect": effect_ci},
        "effect_size": {"name": "ordinary_one_way_omega_squared", "value": omega, "ci": effect_ci,
                        "note": "普通方差分解效应量，按约定截断于 0；与 Welch omnibus 配套呈现但不是 Welch F 的标准化。"},
        "test": {"method": "Welch heteroscedastic one-way omnibus F", **test},
        "multiplicity": {"method": "Holm for all pairwise Welch p values", "p_adjusted": None},
        "sensitivity_analyses": [kruskal],
        "distribution_diagnostics": {name: distribution_diagnostics(g, seed + 43 + i)
                                     for i, (name, g) in enumerate(zip(names, groups))},
        "numeric_direction": "not_applicable", "interpretation": text,
        "source_locators": [source],
        "figure_anchors": [{"file": "distribution.svg", "anchor": "distribution-all"}],
        "limitations": [test.get("reason")] if test.get("reason") else ["ω² 区间使用固定组样本量的组内 bootstrap；小样本覆盖可能近似。"],
    }


def describe_groups(work: pd.DataFrame, levels: list[str], unit: str) -> dict[str, Any]:
    rows = []
    for level in levels:
        x = work.loc[work["_group"] == level, "_outcome"].to_numpy(float)
        if not len(x):
            continue
        q1, med, q3 = np.percentile(x, [25, 50, 75])
        iqr = q3 - q1
        outlier_mask = (x < q1 - 1.5 * iqr) | (x > q3 + 1.5 * iqr)
        rows.append({"group": level, "n": len(x), "mean": float(np.mean(x)),
                     "sd": float(np.std(x, ddof=1)) if len(x) >= 2 else None,
                     "median": float(med), "q1": float(q1), "q3": float(q3),
                     "min": float(np.min(x)), "max": float(np.max(x)),
                     "tukey_1_5_iqr_flagged_retained": int(np.sum(outlier_mask)),
                     "outlier_rule": "组内 Tukey 1.5×IQR 仅标记；主分析保留原始观测"})
    return {"groups": rows, "outcome_unit": unit,
            "center_and_spread": f"均值/标准差与中位数/四分位数并列；中心与离散统计量单位为 {unit}，未静默换算"}


def make_figures(output: Path, preview_dir: Path | None, work: pd.DataFrame, levels: list[str],
                 pair_cards: list[dict[str, Any]], outcome: str, group: str, seed: int,
                 synthetic: bool, unit: str) -> dict[str, str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["font.sans-serif"] = ["Arial Unicode MS", "Noto Sans SC", "PingFang SC", "Heiti SC", "DejaVu Sans"]
    title_prefix = "合成示例 / SYNTHETIC EXAMPLE\n" if synthetic else ""
    hashes: dict[str, str] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fig, ax = plt.subplots(figsize=(9, 5.5))
        ax.set_gid("distribution-all")
        for i, level in enumerate(levels):
            x = work.loc[work["_group"] == level, "_outcome"].to_numpy(float)
            jitter_seed = seed + int(hashlib.sha256(level.encode("utf-8")).hexdigest()[:8], 16) % 100000
            jitter = np.random.default_rng(jitter_seed).normal(0, 0.055, len(x))
            points = ax.scatter(np.full(len(x), i + 1) + jitter, x, s=19, alpha=0.62,
                                edgecolors="none", label=f"{level} (n={len(x)})")
            points.set_gid(f"distribution-group-{i+1}")
        arrays = [work.loc[work["_group"] == level, "_outcome"].to_numpy(float) for level in levels]
        ax.boxplot(arrays, positions=np.arange(1, len(levels) + 1), widths=0.35,
                   showfliers=False, patch_artist=True,
                   boxprops={"facecolor": "white", "alpha": 0.35}, medianprops={"color": "black"})
        ax.set_xticks(np.arange(1, len(levels) + 1), levels)
        ax.set_xlabel(group)
        ax.set_ylabel(f"{outcome} ({unit})")
        ax.set_title(title_prefix + "Raw observations and distributions (outliers retained)")
        ax.grid(axis="y", alpha=0.2)
        if len(levels) <= 8:
            ax.legend(fontsize=8, loc="best")
        fig.text(0.01, 0.01, "Points are observed values after declared exact-duplicate and complete-case rules; no normality gate.", fontsize=8)
        fig.tight_layout(rect=(0, 0.04, 1, 1))
        path = output / "distribution.svg"
        fig.savefig(path, format="svg", metadata={"Title": title_prefix + "Raw observations", "Description": SYNTHETIC_NOTICE if synthetic else "Distribution evidence"})
        if preview_dir:
            preview_dir.mkdir(parents=True, exist_ok=True)
            fig.savefig(preview_dir / "distribution.png", dpi=160)
        plt.close(fig)

        fig_height = max(3.8, 0.65 * max(1, len(pair_cards)) + 2)
        fig, ax = plt.subplots(figsize=(10, fig_height))
        if pair_cards:
            for y, card in enumerate(pair_cards[::-1]):
                ci = card["confidence_intervals"]["estimate"]
                value = card["estimate"]["value"]
                label = f"{card['contrast']['comparison']} − {card['contrast']['reference']}"
                if ci:
                    ax.plot([ci["lower"], ci["upper"]], [y, y], color="#245b8a", lw=2)
                    ax.plot([ci["lower"], ci["upper"]], [y, y], "|", color="#245b8a", ms=10)
                marker = ax.plot([value], [y], "o", color="#b23a48", ms=7)[0]
                marker.set_gid(f"forest-{card['evidence_id']}")
                ax.text(value, y + 0.22,
                        f"{fmt(value)} [{fmt(ci['lower']) if ci else 'NA'}, {fmt(ci['upper']) if ci else 'NA'}]",
                        ha="center", va="bottom", fontsize=8)
            ax.set_yticks(range(len(pair_cards)),
                          [f"{c['contrast']['comparison']} − {c['contrast']['reference']}" for c in pair_cards[::-1]])
            ax.set_ylim(-0.6, len(pair_cards) - 0.1)
            ax.axvline(0, color="grey", ls="--", lw=1)
            ax.set_xlabel(f"Mean difference in {outcome} ({unit}; comparison − reference), 95% Welch CI")
        else:
            ax.text(0.5, 0.5, "Pairwise Welch contrast not estimable / unsupported design", ha="center", va="center")
            ax.set_axis_off()
            placeholder = Line2D([0], [0], visible=False)
            ax.add_line(placeholder)
            placeholder.set_gid("forest-unavailable")
        ax.set_title(title_prefix + "Pairwise differences and confidence intervals")
        fig.text(0.01, 0.01, "Intervals are individual 95% Welch CIs; Holm-adjusted p values are reported separately. Crossing zero is not equivalence.", fontsize=8)
        fig.tight_layout(rect=(0, 0.05, 1, 1))
        path = output / "pairwise_forest.svg"
        fig.savefig(path, format="svg", metadata={"Title": title_prefix + "Pairwise Welch forest", "Description": SYNTHETIC_NOTICE if synthetic else "Pairwise estimate evidence"})
        if preview_dir:
            fig.savefig(preview_dir / "pairwise_forest.png", dpi=160)
        plt.close(fig)
    for name in ("distribution.svg", "pairwise_forest.svg"):
        hashes[name] = sha256_file(output / name)
    return hashes


def source_record(selected: dict[str, Any], group: str, outcome: str, unit: str) -> dict[str, Any]:
    path = selected["path"]
    return {"source_type": selected["kind"], "source_file": path.name,
            "source_sha256": sha256_file(path), "table": selected.get("table"),
            "query": selected.get("query"), "columns_used": [group, outcome],
            "outcome_unit": unit, "parser": selected.get("parse", {})}


def required_fields(contract: Any) -> list[str]:
    """Read list/JSON-schema contracts, including one nested property level."""
    answer: list[str] = []

    def add(path: str) -> None:
        if path and path not in answer:
            answer.append(path)

    def join(prefix: str, name: Any) -> str:
        name = str(name)
        return f"{prefix}.{name}" if prefix and name else (prefix or name)

    def visit(node: Any, prefix: str = "", depth: int = 0) -> None:
        if isinstance(node, list):
            for item in node:
                if isinstance(item, (str, int, float)):
                    add(join(prefix, item))
            return
        if not isinstance(node, dict):
            return
        for key in ("required_fields", "required"):
            if key not in node:
                continue
            value = node[key]
            if key == "required_fields" and isinstance(value, dict) and not prefix:
                selected = value.get("result.json", value.get("result"))
                if selected is not None:
                    visit(selected, prefix, depth)
                else:
                    for name in value:
                        add(join(prefix, name))
            elif isinstance(value, list):
                visit(value, prefix, depth)
            elif isinstance(value, dict):
                visit(value, prefix, depth)
        for key in ("fields", "properties"):
            value = node.get(key)
            if isinstance(value, list):
                visit(value, prefix, depth)
            elif isinstance(value, dict):
                for name, schema in value.items():
                    path = join(prefix, name)
                    add(path)
                    if depth < 1 and isinstance(schema, dict):
                        visit(schema, path, depth + 1)
        if depth < 1:
            for key in ("schema", "result", "result.json"):
                if isinstance(node.get(key), dict):
                    visit(node[key], prefix, depth)

    visit(contract)
    return answer


def set_dotted(result: dict[str, Any], field: str, value: Any) -> None:
    parts = field.split(".")
    target = result
    for part in parts[:-1]:
        if not isinstance(target.get(part), dict):
            target[part] = {}
        target = target[part]
    target[parts[-1]] = value


def get_dotted(result: dict[str, Any], field: str) -> Any:
    value: Any = result
    for part in field.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def contract_value(field: str, result: dict[str, Any]) -> Any:
    name = field.split(".")[-1].lower()
    aliases = {
        "cleaned_data": "cleaning", "data_cleaning": "cleaning", "quality": "cleaning",
        "descriptives": "descriptive", "descriptive_statistics": "descriptive",
        "hypothesis_tests": "hypothesis_test", "tests": "hypothesis_test",
        "effect_sizes": "effect_size", "confidence_intervals": "confidence_interval",
        "interpretations": "interpretation", "limitations_and_uncertainty": "limitations",
        "source": "sources", "data_sources": "sources", "figures": "artifacts",
        "visualizations": "artifacts", "reproducibility": "artifacts", "evidence": "analyses",
        "evidence_cards": "analyses", "results": "analyses", "main_results": "analyses",
    }
    if name in aliases:
        return result.get(aliases[name])
    if name in {"summary", "conclusion", "conclusions"}:
        return {"interpretations": result["interpretation"], "evidence_ids": [c["evidence_id"] for c in result["analyses"]]}
    if name in result:
        return result[name]
    return {"status": "not_explicitly_modelled",
            "note": "该 required_field 没有安全的专用语义映射；未伪造内容，请按 task.md 人工核对。",
            "related_evidence_ids": [c["evidence_id"] for c in result["analyses"]]}


def analysis_values(cards: list[dict[str, Any]], synthetic: bool) -> list[dict[str, Any]]:
    rows = []
    for card in cards:
        ci = card["confidence_intervals"].get("estimate")
        eci = card["confidence_intervals"].get("effect")
        test = card["test"]
        rows.append({
            "evidence_id": card["evidence_id"], "analysis_role": card["analysis_role"],
            "outcome": card["outcome"], "group": card["group"],
            "contrast": json.dumps(card["contrast"], ensure_ascii=False, sort_keys=True),
            "estimate_name": card["estimate"]["name"], "estimate": card["estimate"]["value"],
            "estimate_unit": card["estimate"]["units"],
            "estimate_ci_low": ci.get("lower") if ci else None,
            "estimate_ci_high": ci.get("upper") if ci else None,
            "effect_name": card["effect_size"]["name"], "effect": card["effect_size"].get("value"),
            "effect_ci_low": eci.get("lower") if eci else None,
            "effect_ci_high": eci.get("upper") if eci else None,
            "test_method": test.get("method"), "test_statistic": test.get("statistic"),
            "test_df1": test.get("df1", test.get("df")), "test_df2": test.get("df2"),
            "p_value": test.get("p_value"), "p_adjusted": card["multiplicity"].get("p_adjusted"),
            "multiplicity": card["multiplicity"].get("method") or "none_for_single_prespecified_contrast",
            "figure_anchors": json.dumps(card["figure_anchors"], ensure_ascii=False, sort_keys=True),
            "numeric_direction": card["numeric_direction"], "interpretation": card["interpretation"],
            "example_notice": SYNTHETIC_NOTICE if synthetic else "",
        })
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    if columns is None:
        columns = list(rows[0]) if rows else ["evidence_id"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(clean_json(rows))


def make_report(case_id: str, status: str, plan: dict[str, Any], cleaning: dict[str, Any],
                descriptive: dict[str, Any], cards: list[dict[str, Any]], limitations: list[str],
                uncertainties: list[str], sources: list[dict[str, Any]], synthetic: bool,
                design_error: str | None = None) -> str:
    lines = []
    if synthetic:
        lines += ["# 合成示例｜统计分析与证据报告", "", f"> **{SYNTHETIC_NOTICE}**", ""]
    else:
        lines += ["# 统计分析与证据报告", ""]
    lines += [f"- case_id：`{case_id}`", f"- 状态：**{status}**", "",
              "## 预先声明的估计目标与分析顺序", "",
              f"- 主分析：{plan['primary']}", f"- 方向：{plan['direction']}",
              "- 分布在主分析之后描述；Shapiro/Mann–Whitney/Kruskal 不用于挑选有利 p 值。",
              "- 区间是总体参数的估计区间，不是个体观测的预测范围。", ""]
    if design_error:
        lines += ["## 不适用设计与部分交付", "", design_error, ""]
    lines += ["## 清洗与描述（显式口径）", "",
              f"- 原始 {cleaning['original_rows']} 行；检测到完全重复 {cleaning['exact_duplicates_detected']} 行；duplicate_policy=`{cleaning['duplicate_policy']}`：{cleaning['duplicate_policy_description']}；删除 {cleaning['exact_duplicates_removed']} 行、额外保留重复 {cleaning['exact_duplicates_retained']} 行。",
              f"- 仅按分组和结局做完整案例分析：纳入 {cleaning['analysis_rows']} 行；排除分组缺失 {cleaning['missing_group']} 行、结局缺失/非数值 {cleaning['missing_or_nonnumeric_outcome']} 行。", 
              f"- Tukey 1.5×IQR 共标记 {cleaning['outliers_flagged_retained']} 个观测，**全部保留**；未静默 winsorize 或按结果删点。", "",
              "| 组 | n | 均值 | SD | 中位数 | Q1 | Q3 | 最小 | 最大 | 异常标记（保留） |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in descriptive.get("groups", []):
        lines.append("| {group} | {n} | {mean} | {sd} | {median} | {q1} | {q3} | {min} | {max} | {out} |".format(
            group=row["group"], n=row["n"], mean=fmt(row["mean"]), sd=fmt(row["sd"]),
            median=fmt(row["median"]), q1=fmt(row["q1"]), q3=fmt(row["q3"]),
            min=fmt(row["min"]), max=fmt(row["max"]), out=row["tukey_1_5_iqr_flagged_retained"]))
    lines += ["", "## 估计、效应量、区间与检验", ""]
    if not cards:
        lines += ["没有可支持的独立组推断；未生成替代性显著性结论。", ""]
    for card in cards:
        lines += [f"### {card['evidence_id']}｜{card['analysis_role']}", "",
                  f"- 估计目标：{card['estimand']}", f"- {card['interpretation']}"]
        if card["analysis_role"] == "pairwise_primary":
            adjusted = card["multiplicity"].get("p_adjusted")
            if adjusted is not None:
                lines.append(f"- Holm 校正 p={p_fmt(adjusted)}；family 包含本结局全部 {card['multiplicity'].get('family_size')} 个两两 Welch 检验。区间为单个 95% Welch CI，未宣称同时覆盖率。")
            else:
                lines.append("- 这是唯一预先声明的两组对比，不作多重性校正；区间为单个 95% Welch CI。")
        for sensitivity in card["sensitivity_analyses"]:
            lines.append(f"- 敏感性：{sensitivity.get('method')}，p={p_fmt(sensitivity.get('p_value'))}；目标为{sensitivity.get('estimand', '不同分布目标')}，不与主检验择优。")
        anchors = "；".join(f"{a['file']}#{a['anchor']}" for a in card["figure_anchors"])
        lines += [f"- 图形锚点：{anchors}", ""]
    lines += ["## 图形读法", "", "`distribution.svg` 保留每个已纳入的原始观测点，箱线图不隐藏异常点；`pairwise_forest.svg` 展示比较−参照的差值及 Welch CI。图与表用 evidence_id/锚点互相定位。", "",
              "## 局限与剩余不确定性", ""]
    lines += [f"- {x}" for x in limitations + uncertainties]
    lines += ["", "## 来源与复核", "",
              "每个 evidence card 记录来源文件 SHA-256、SQLite 表/查询（若适用）、字段、图形文件哈希和原始估计。`analysis_values.csv` 提供机器可读数值；`reproducibility.json` 记录实际版本、命令和随机种子。", ""]
    for source in sources:
        source_hash = source.get("sha256", source.get("source_sha256"))
        lines.append(f"- `{source.get('file', source.get('source_file'))}`"
                     + (f"，表 `{source['table']}`" if source.get("table") else "")
                     + (f"，SHA-256 `{source_hash}`" if source_hash else ""))
    lines += ["", "统计关联或组间差异不自动构成因果效应；不显著、区间跨 0 或敏感性检验一致都不等于等效。", ""]
    return "\n".join(lines)


def run(args: argparse.Namespace) -> str:
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    case_path = args.case.resolve()
    task_path = args.task.resolve()
    materials = args.materials.resolve()
    case = json.loads(case_path.read_text(encoding="utf-8"))
    if not isinstance(case, dict):
        raise InputError("case.json must contain a JSON object.")
    task = task_path.read_text(encoding="utf-8")
    case_id = str(case.get("case_id") or case.get("id") or ("case-" + sha256_file(case_path)[:12]))
    contract = case.get("output_contract", {"required_fields": []})
    candidates, source_log = load_candidates(case_path, case, materials)
    selected, selection_audit = select_candidate(candidates, case, task)
    raw = selected["df"].copy()
    group, outcome, uncertainties, field_methods = infer_roles(raw, case, task)
    naming_uncertainty = selected.get("parse", {}).get("naming_uncertainty")
    if naming_uncertainty:
        uncertainties.append(str(naming_uncertainty))
    declared_unit = unit_from_dictionary(case, outcome) or first_string(
        case, ("outcome_unit", "outcome_units", "response_unit", "measurement_unit"))
    unit = declared_unit or "结局原始单位（未声明）"
    if not declared_unit:
        uncertainties.append("未从 case constraints/数据字典识别结局单位；保留原始数值尺度，须人工确认单位，未自行换算。")
    if not (case.get("case_id") or case.get("id")):
        uncertainties.append(f"case.json 未提供 case_id；使用 case 文件 SHA-256 派生 {case_id}。")
    source = source_record(selected, group, outcome, unit)
    source["selection_audit"] = selection_audit

    # Declared cleaning: default/explicit dedupe retains the first exact row;
    # mark_only/retain/report_only never delete an exact duplicate.
    original_rows = len(raw)
    raw_duplicate_policy = first_string(case, ("duplicate_policy", "duplicates_policy", "exact_duplicate_policy"))
    duplicate_policy = (raw_duplicate_policy or "dedupe").strip().lower().replace("-", "_").replace(" ", "_")
    retain_policies = {"mark_only", "retain", "report_only"}
    remove_policies = {"dedupe", "remove", "deduplicate", "drop", "drop_duplicates",
                       "remove_duplicates", "remove_exact_duplicates", "keep_first"}
    if duplicate_policy not in retain_policies | remove_policies:
        raise InputError(f"Unsupported duplicate_policy {raw_duplicate_policy!r}; use mark_only/retain/report_only or dedupe/remove.")
    retain_duplicates = duplicate_policy in retain_policies
    duplicate_mask = raw.duplicated(keep="first")
    dedup = raw.copy() if retain_duplicates else raw.loc[~duplicate_mask].copy()
    source_row_offset = 2 if selected.get("parse", {}).get("header_detected", True) else 1
    dedup.insert(0, "_source_row", dedup.index.to_numpy() + source_row_offset)
    dedup["_exact_duplicate"] = duplicate_mask.loc[dedup.index].to_numpy()
    dedup["_duplicate_policy"] = duplicate_policy
    # Normalize blank/whitespace group labels to missing across CSV and SQLite;
    # unlike CSV, SQLite empty TEXT is not automatically converted to NaN.
    dedup["_group"] = dedup[group].astype("string").str.strip().replace("", pd.NA)
    dedup["_outcome"] = pd.to_numeric(dedup[outcome], errors="coerce")
    missing_group = int(dedup["_group"].isna().sum())
    missing_outcome = int(dedup["_outcome"].isna().sum())
    dedup["_analysis_included"] = dedup["_group"].notna() & dedup["_outcome"].notna()
    dedup["_exclusion_reason"] = np.select(
        [dedup["_group"].isna(), dedup["_outcome"].isna()],
        ["missing_group", "missing_or_nonnumeric_outcome"], default="")
    work = dedup.loc[dedup["_analysis_included"]].copy()
    work["_group"] = work["_group"].astype(str)
    work["_outcome"] = work["_outcome"].astype(float)

    available_levels = sorted(work["_group"].unique().tolist())
    requested_groups = next((v for v in deep_values(case, ("group_levels", "comparison_groups", "groups"))
                             if isinstance(v, list) and 2 <= len(v) <= 20 and all(isinstance(x, (str, int, float)) for x in v)), None)
    levels = [str(x) for x in requested_groups] if requested_groups else available_levels
    levels = [x for x in levels if x in available_levels]
    if len(levels) < 2:
        raise InputError(f"Fewer than two observed groups remain after declared cleaning: {levels}")
    excluded_levels = [x for x in available_levels if x not in levels]
    if excluded_levels:
        work = work.loc[work["_group"].isin(levels)].copy()
        dedup.loc[dedup["_analysis_included"] & ~dedup["_group"].isin(levels), "_analysis_included"] = False
        dedup.loc[~dedup["_group"].isin(levels) & dedup["_group"].notna(), "_exclusion_reason"] = "group_not_in_declared_comparison"
        uncertainties.append(f"按 case 声明仅分析 {levels}；未纳入已观测水平 {excluded_levels}。")
    reference = first_string(case, ("reference_group", "control_group", "baseline_group"))
    comparison = first_string(case, ("comparison_group", "treatment_group", "intervention_group"))
    if reference and reference in levels:
        levels = [reference] + [x for x in levels if x != reference]
    if len(levels) == 2 and comparison and comparison in levels and comparison != reference:
        other = next(x for x in levels if x != comparison)
        levels = [reference if reference in levels else other, comparison]
    if reference and reference not in available_levels:
        uncertainties.append(f"声明的参照组 {reference!r} 未观测；按现有顺序报告，须人工核对。")
    if not reference:
        uncertainties.append(f"未声明参照组；按排序以 {levels[0]!r} 为参照，差值方向为后一组减前一组。")

    # Retain a transparent row-level analysis ledger.
    dedup["_example_notice"] = SYNTHETIC_NOTICE if args.synthetic_example else ""
    dedup.to_csv(output / "cleaned_data.csv", index=False, encoding="utf-8", float_format="%.10g")
    outlier_total = 0
    for level in levels:
        x = work.loc[work["_group"] == level, "_outcome"].to_numpy(float)
        if len(x):
            q1, q3 = np.percentile(x, [25, 75])
            outlier_total += int(np.sum((x < q1 - 1.5 * (q3 - q1)) | (x > q3 + 1.5 * (q3 - q1))))
    cleaning = {"original_rows": original_rows,
                "exact_duplicates_detected": int(duplicate_mask.sum()),
                "exact_duplicates_removed": 0 if retain_duplicates else int(duplicate_mask.sum()),
                "exact_duplicates_retained": int(duplicate_mask.sum()) if retain_duplicates else 0,
                "duplicate_policy": duplicate_policy,
                "duplicate_policy_description": (
                    "完全重复整行保留并在 cleaned_data.csv 标记；未按关键字段猜测去重"
                    if retain_duplicates else "完全相同的整行只保留首次；未按关键字段猜测去重"),
                "analysis_rows": len(work), "missing_group": missing_group,
                "missing_or_nonnumeric_outcome": missing_outcome,
                "outliers_flagged_retained": outlier_total,
                "outlier_policy": "组内 Tukey 1.5×IQR 标记，不删除、不缩尾",
                "complete_case_scope": [group, outcome], "excluded_group_levels": excluded_levels,
                "row_ledger": "cleaned_data.csv"}
    descriptive = describe_groups(work, levels, unit)
    plan = {"declared_before_diagnostics": True,
            "primary": "独立两组 Welch 均值差；多组 Welch omnibus 与全部两两 Welch 均值差",
            "direction": f"所有两两差值均为 comparison − reference；结局单位：{unit}，未静默换算",
            "outcome_unit": unit,
            "sensitivity": "Mann–Whitney（两组）或 Kruskal–Wallis（多组），其秩分布目标不同，不作有利 p 替换",
            "multiplicity": "同一多组结局的全部两两 Welch p 使用 Holm；单个预先声明两比较无校正",
            "field_selection": field_methods, "group_levels_in_order": levels,
            "alpha": 0.05, "random_seed": args.seed}

    design_error = unsupported_design(case, task)
    cards: list[dict[str, Any]] = []
    groups = [work.loc[work["_group"] == level, "_outcome"].to_numpy(float) for level in levels]
    if not design_error:
        if len(levels) == 2:
            # First is reference, second is comparison by default.
            cards = [make_pair_card(case_id, outcome, group, levels[1], levels[0], groups[1], groups[0], source, args.seed, unit)]
        else:
            omnibus = make_omnibus_card(case_id, outcome, group, levels, groups, source, args.seed, unit)
            pair_cards = []
            for i in range(len(levels)):
                for j in range(i + 1, len(levels)):
                    pair_cards.append(make_pair_card(case_id, outcome, group, levels[j], levels[i],
                                                     groups[j], groups[i], source, args.seed + i * 100 + j, unit))
            adjusted = holm_adjust([c["test"].get("p_value") for c in pair_cards])
            for card, padj in zip(pair_cards, adjusted):
                card["multiplicity"] = {"method": "Holm across all pairwise Welch tests for this outcome",
                                        "p_adjusted": padj, "family_size": len(pair_cards)}
            cards = [omnibus] + pair_cards
    else:
        uncertainties.append(design_error)

    if any(c["status"] != "estimable" for c in cards):
        status = "partial"
        uncertainties.append("至少一项 Welch 主分析不可估计；保留描述与诊断，未用其他检验冒充主结果。")
    else:
        status = "partial" if design_error else "completed"
    figure_hashes = make_figures(output, args.preview_dir, work, levels,
                                 [c for c in cards if c["analysis_role"] == "pairwise_primary"],
                                 outcome, group, args.seed, args.synthetic_example, unit)
    for card in cards:
        for anchor in card["figure_anchors"]:
            anchor["sha256"] = figure_hashes[anchor["file"]]
        if args.synthetic_example:
            card["example_notice"] = SYNTHETIC_NOTICE

    limitations = [
        "本流程面向独立组数值结局的均值推断；配对、重复测量、聚类或复杂抽样需要匹配设计的方法。",
        "Welch 对小样本和极端分布并非无条件稳健；分布诊断用于揭示近似风险，不作自动选检验门控。",
        "Mann–Whitney/Kruskal 的秩目标与均值差不同，形状不同的时候尤其不能当作均值检验替代。",
        "Hedges g 使用正态近似区间；多组 ω² 是普通方差分解效应量及固定组 n 的 bootstrap 区间。",
        "统计不显著不等于等效；关联不证明因果；实际意义需要预设领域阈值和研究设计支持。",
    ]
    sources = [{"file": str(case_path), "role": "case_declaration", "sha256": sha256_file(case_path)},
               {"file": str(task_path), "role": "task_statement", "sha256": sha256_file(task_path)},
               {**source, "file": str(selected["path"]), "role": "analysis_data"}]
    # Merge per-file discovery/parse failures without hiding successful selected source.
    for item in source_log:
        if item.get("status") in {"read_failed", "query_failed", "declared_but_not_found"}:
            sources.append({**item, "role": "input_issue"})
            uncertainties.append(f"输入问题：{item}")

    rows = analysis_values(cards, args.synthetic_example)
    value_columns = list(rows[0]) if rows else ["evidence_id", "analysis_role", "example_notice"]
    write_csv(output / "analysis_values.csv", rows, value_columns)
    report = make_report(case_id, status, plan, cleaning, descriptive, cards, limitations,
                         uncertainties, sources, args.synthetic_example, design_error)
    (output / "report.md").write_text(report, encoding="utf-8")

    import matplotlib
    reproducibility = {
        "case_id": case_id, "status": status, "pipeline_version": PIPELINE_VERSION,
        "generated_at_utc": now_iso(), "command": " ".join(sys.argv),
        "python": platform.python_version(), "platform": platform.platform(),
        "packages": {"numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__,
                     "matplotlib": matplotlib.__version__},
        "random_seed": args.seed,
        "randomness": "SVG jitter derived from seed/group; omega-squared bootstrap uses seed+101 and 400 resamples; Shapiro n>5000 uses deterministic subsampling.",
        "input_sha256": {"case.json": sha256_file(case_path), "task.md": sha256_file(task_path),
                         "analysis_data": source["source_sha256"]},
        "selected_source": source, "source_discovery_log": source_log,
        "example_notice": SYNTHETIC_NOTICE if args.synthetic_example else "",
    }
    dump_json(output / "reproducibility.json", reproducibility)

    tests, effects, intervals = [], [], []
    for card in cards:
        tests.append({"evidence_id": card["evidence_id"], **card["test"],
                      "p_adjusted": card["multiplicity"].get("p_adjusted"),
                      "sensitivity_analyses": card["sensitivity_analyses"]})
        effects.append({"evidence_id": card["evidence_id"], **card["effect_size"]})
        intervals.append({"evidence_id": card["evidence_id"], **card["confidence_intervals"]})
    result: dict[str, Any] = {
        "case_id": case_id, "status": status, "output_contract": contract,
        "analysis_plan": plan, "cleaning": cleaning, "descriptive": descriptive,
        "hypothesis_test": tests if tests else [{"status": "not_supported", "reason": design_error or "no estimable independent-group test"}],
        "effect_size": effects if effects else [{"status": "not_estimable", "reason": design_error or "no estimable effect size"}],
        "confidence_interval": intervals if intervals else [{"status": "not_estimable", "reason": design_error or "no estimable interval"}],
        "interpretation": ([{"evidence_id": c["evidence_id"], "text": c["interpretation"]} for c in cards]
                           if cards else [{"text": (design_error or "没有可估计的独立组推断") + "；仅保留描述，未把缺失推断解释为无差异。"}]),
        "limitations": limitations, "sources": sources, "uncertainty": uncertainties or ["字段由明确声明确定；仍有抽样不确定性，见各 CI。"],
        "analyses": cards, "design_not_supported": design_error or "none",
        "example_notice": SYNTHETIC_NOTICE if args.synthetic_example else "",
    }
    cards_doc = {"case_id": case_id, "status": status,
                 "example_notice": SYNTHETIC_NOTICE if args.synthetic_example else "", "cards": cards}
    dump_json(output / "evidence_cards.json", cards_doc)
    result["artifacts"] = {}
    artifact_names = ("evidence_cards.json", "report.md", "analysis_values.csv", "distribution.svg",
                      "pairwise_forest.svg", "reproducibility.json", "cleaned_data.csv")
    for name in artifact_names:
        result["artifacts"][name] = {"path": name, "sha256": sha256_file(output / name)}
    # Fill the contract only after artifacts exist, so dynamic fields such as
    # figures/visualizations never become empty placeholders.
    unknown_fields = []
    for field in required_fields(contract):
        if get_dotted(result, field) is None:
            value = contract_value(field, result)
            set_dotted(result, field, value)
            if isinstance(value, dict) and value.get("status") == "not_explicitly_modelled":
                unknown_fields.append(field)
    if unknown_fields:
        result["status"] = status = "partial"
        result["uncertainty"].append(f"以下合同字段无专用映射，已显式标为未建模：{unknown_fields}")
        report = make_report(case_id, status, plan, cleaning, descriptive, cards, limitations,
                             result["uncertainty"], sources, args.synthetic_example, design_error)
        (output / "report.md").write_text(report, encoding="utf-8")
        cards_doc["status"] = status
        dump_json(output / "evidence_cards.json", cards_doc)
        reproducibility["status"] = status
        reproducibility["uncertainty"] = result["uncertainty"]
        dump_json(output / "reproducibility.json", reproducibility)
        for name in artifact_names:
            result["artifacts"][name]["sha256"] = sha256_file(output / name)
    dump_json(output / "result.json", result)
    print(f"case_id={case_id} status={status} evidence_cards={len(cards)} rows={len(work)}")
    print(f"group={group} outcome={outcome} levels={levels}")
    print(f"output={output}")
    return status


def emergency_failure(args: argparse.Namespace, exc: Exception) -> None:
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    case_id = "unresolved-case"
    contract: Any = {"required_fields": []}
    try:
        case = json.loads(args.case.read_text(encoding="utf-8"))
        case_id = str(case.get("case_id") or case.get("id") or case_id)
        contract = case.get("output_contract", contract)
    except Exception:
        pass
    message = f"{type(exc).__name__}: {exc}"
    result = {"case_id": case_id, "status": "failed", "output_contract": contract,
              "analysis_plan": {"primary": "Welch independent-group analysis; execution failed before valid inference"},
              "cleaning": {"status": "failed", "error": message},
              "descriptive": {"status": "failed", "error": message},
              "hypothesis_test": [{"status": "failed", "error": message}],
              "effect_size": [{"status": "not_estimable", "reason": message}],
              "confidence_interval": [{"status": "not_estimable", "reason": message}],
              "interpretation": [{"text": "运行失败，未产生统计结论；不可把缺失输出解释为无差异。"}],
              "limitations": [message, traceback.format_exc(limit=3)], "sources": [],
              "uncertainty": [message], "analyses": [], "artifacts": {},
              "example_notice": SYNTHETIC_NOTICE if args.synthetic_example else ""}
    for field in required_fields(contract):
        if get_dotted(result, field) is None:
            set_dotted(result, field, {"status": "failed", "reason": message})
    dump_json(output / "result.json", result)
    dump_json(output / "evidence_cards.json", {"case_id": case_id, "status": "failed", "cards": [],
                                               "example_notice": SYNTHETIC_NOTICE if args.synthetic_example else ""})
    write_csv(output / "analysis_values.csv", [], ["evidence_id", "analysis_role", "example_notice"])
    (output / "report.md").write_text(("# 合成示例｜运行失败\n" if args.synthetic_example else "# 运行失败\n") +
                                      f"\ncase_id: {case_id}\n\n{message}\n\n未生成或伪造统计结论。\n", encoding="utf-8")
    for name in ("distribution.svg", "pairwise_forest.svg"):
        (output / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="160"><metadata>{message}</metadata><text x="20" y="60">Analysis failed; no statistical result.</text></svg>\n', encoding="utf-8")
    dump_json(output / "reproducibility.json", {"case_id": case_id, "status": "failed", "error": message,
                                               "pipeline_version": PIPELINE_VERSION, "python": platform.python_version(),
                                               "packages": {"numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__},
                                               "random_seed": args.seed, "generated_at_utc": now_iso()})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--materials", type=Path, default=Path("/input"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--preview-dir", type=Path, default=None, help="Optional PNG inspection previews; SVG remains canonical")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--synthetic-example", action="store_true", help="Prominently label every generated artifact as synthetic")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        run(args)
        return 0
    except Exception as exc:
        emergency_failure(args, exc)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        print(f"Failed result written to {args.output.resolve()}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
