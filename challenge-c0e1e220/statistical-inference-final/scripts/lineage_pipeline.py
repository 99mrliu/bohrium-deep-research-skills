#!/usr/bin/env python3
"""Lineage-first descriptive and group inference pipeline. Python 3.10+.

No input row is silently deleted. All transformations are deterministic; the random
seed is recorded even though the statistical calculations themselves do not sample.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import re
import shutil
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import scipy
from scipy import stats

PIPELINE_VERSION = "1.1.0"
DEFAULT_SEED = 20261225
DEFAULT_MISSING = ["", "NA", "N/A", "NaN", "nan", "null", "NULL", "None", "."]
RESERVED = ["_lineage_row_id", "_source_id", "_source_table", "_source_row",
            "_raw_row_hash", "_cleaned_row_hash", "_quality_flags"]
SUPPORTED_SUFFIXES = {".csv", ".tsv", ".txt", ".sqlite", ".sqlite3", ".db"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe(v) for v in value]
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


def dump_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(safe(obj), ensure_ascii=False, indent=2,
                               allow_nan=False) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(value: Any) -> str:
    return json.dumps(safe(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def row_hash(record: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()


def clean_row_hash(record: dict[str, Any]) -> str:
    return row_hash({k: v for k, v in record.items() if k != "_cleaned_row_hash"})


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return "0x" + value.hex()
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        return repr(value)
    return str(value)


def read_text_with_encoding(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    if b"\x00" in raw[:10000] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError("NUL byte found; not a supported text table")
    errors = []
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError as exc:
            errors.append(f"{encoding}: {exc}")
    raise ValueError("No supported encoding decoded the file: " + "; ".join(errors))


def detect_delimiter(text: str, suffix: str) -> str:
    if suffix == ".tsv":
        return "\t"
    sample = text[:65536]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
        return max(counts, key=counts.get) if max(counts.values()) else ","


UCI_SCHEMA_COLUMNS = {
    "uci_iris": ["sepal_length", "sepal_width", "petal_length", "petal_width", "species"],
    "uci_wine": ["class", "alcohol", "malic_acid", "ash", "alcalinity_of_ash",
                 "magnesium", "total_phenols", "flavanoids", "nonflavanoid_phenols",
                 "proanthocyanins", "color_intensity", "hue",
                 "od280_od315_of_diluted_wines", "proline"],
    "uci_concrete": ["cement", "blast_furnace_slag", "fly_ash", "water", "superplasticizer",
                     "coarse_aggregate", "fine_aggregate", "age_days",
                     "compressive_strength_mpa"],
}


def normalized_label(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")


def finite_numeric_text(value: Any) -> bool:
    try:
        return math.isfinite(float(str(value).strip()))
    except (TypeError, ValueError):
        return False


def all_present_values_numeric(raw: pd.DataFrame, column: int, missing_set: set[str]) -> bool:
    values = [str(v).strip() for v in raw.iloc[:, column].tolist()
              if str(v).strip().lower() not in missing_set]
    return bool(values) and all(finite_numeric_text(v) for v in values)


def uci_schema_valid(raw: pd.DataFrame, pattern: str, missing_set: set[str]) -> bool:
    """Validate structure only; a match never proves UCI provenance or supplies values."""
    width = len(raw.columns)
    if pattern == "uci_iris":
        if width != 5 or not all(all_present_values_numeric(raw, i, missing_set) for i in range(4)):
            return False
        labels = [str(v).strip() for v in raw.iloc[:, 4].tolist()
                  if str(v).strip().lower() not in missing_set]
        allowed = {"iris-setosa", "iris-versicolor", "iris-virginica"}
        return bool(labels) and all(v.lower() in allowed for v in labels)
    if pattern == "uci_wine":
        if width != 14 or not all(all_present_values_numeric(raw, i, missing_set) for i in range(14)):
            return False
        classes = {float(str(v).strip()) for v in raw.iloc[:, 0].tolist()
                   if str(v).strip().lower() not in missing_set}
        return 2 <= len(classes) <= 3 and classes <= {1.0, 2.0, 3.0}
    if pattern == "uci_concrete":
        if width != 9 or not all(all_present_values_numeric(raw, i, missing_set) for i in range(9)):
            return False
        ages = [float(str(v).strip()) for v in raw.iloc[:, 7].tolist()
                if str(v).strip().lower() not in missing_set]
        strengths = [float(str(v).strip()) for v in raw.iloc[:, 8].tolist()
                     if str(v).strip().lower() not in missing_set]
        return bool(ages and strengths) and all(v > 0 for v in ages) and all(v >= 0 for v in strengths)
    return False


def first_row_looks_like_data(raw: pd.DataFrame, missing_set: set[str]) -> bool:
    """Conservative type-compatibility check; numeric evidence is required."""
    if len(raw) < 2:
        return False
    numeric_evidence = 0
    for column in range(len(raw.columns)):
        first = str(raw.iat[0, column]).strip()
        if first.lower() in missing_set:
            continue
        tail = [str(v).strip() for v in raw.iloc[1:, column].tolist()
                if str(v).strip().lower() not in missing_set]
        tail_numeric = sum(finite_numeric_text(v) for v in tail) / len(tail) if tail else 0.0
        if finite_numeric_text(first):
            if tail and tail_numeric < 0.8:
                return False
            numeric_evidence += 1
        elif tail_numeric >= 0.8:
            return False
    return numeric_evidence > 0


def assign_delimited_schema(raw: pd.DataFrame, dictionary: dict[str, dict[str, Any]],
                            missing_set: set[str]) -> tuple[bool, list[str], dict[str, Any], str]:
    """Return header_detected, labels, assignment metadata, and detection method."""
    width = len(raw.columns)
    first_labels = [as_text(v) for v in raw.iloc[0].tolist()]
    normalized_first = [normalized_label(v) for v in first_labels]
    dictionary_columns = list(dictionary)
    if len(dictionary_columns) == width and len(set(dictionary_columns)) == width:
        if [normalized_label(v) for v in dictionary_columns] == normalized_first:
            return True, first_labels, {"source": "input_header", "columns": first_labels}, "dictionary_header_match"
    for pattern, columns in UCI_SCHEMA_COLUMNS.items():
        if len(columns) == width and [normalized_label(v) for v in columns] == normalized_first:
            return True, first_labels, {"source": "input_header", "columns": first_labels}, "standard_header_match"

    compatible = first_row_looks_like_data(raw, missing_set)
    if compatible and len(dictionary_columns) == width and len(set(dictionary_columns)) == width:
        assignment = {
            "source": "data_dictionary_order", "columns": dictionary_columns,
            "validation": "actual column count plus first-row/tail numeric-categorical compatibility",
            "provenance_note": "Only positional field names are assigned; no data or results are supplied.",
        }
        return False, dictionary_columns, assignment, "data_dictionary_order_and_type_compatibility"
    if compatible:
        for pattern, columns in UCI_SCHEMA_COLUMNS.items():
            if uci_schema_valid(raw, pattern, missing_set):
                assignment = {
                    "source": "standard_uci_structural_pattern", "pattern": pattern, "columns": columns,
                    "validation": "exact column count and numeric/categorical structure validated across all rows",
                    "dictionary_note": "data dictionary absent or insufficient for positional assignment",
                    "provenance_note": "Schema hint only; does not prove UCI provenance, units, or supply any data/results.",
                }
                return False, columns, assignment, pattern + "_validated_structure"
    if compatible:
        columns = [f"column_{i + 1}" for i in range(width)]
        return False, columns, {
            "source": "positional_generated", "columns": columns,
            "validation": "first-row/tail numeric-categorical compatibility; no declared or validated standard schema",
            "provenance_note": "Only neutral positional field names are assigned; semantics require confirmation.",
        }, "generic_type_compatibility"
    return True, first_labels, {"source": "input_header", "columns": first_labels}, "conservative_header_default"


def read_delimited(path: Path, dictionary: dict[str, dict[str, Any]],
                   missing_set: set[str]) -> tuple[pd.DataFrame, dict[str, Any]]:
    text, encoding = read_text_with_encoding(path)
    if not text.strip():
        raise ValueError("empty text source")
    delimiter = detect_delimiter(text, path.suffix.lower())
    raw = pd.read_csv(StringIO(text), sep=delimiter, dtype=str, header=None,
                      keep_default_na=False, na_filter=False, skip_blank_lines=False)
    if len(raw) == 0 or len(raw.columns) == 0:
        raise ValueError("text source has no rows or columns")
    header_detected, labels, assignment, method = assign_delimited_schema(raw, dictionary, missing_set)
    frame = raw.iloc[1:].copy().reset_index(drop=True) if header_detected else raw.copy()
    frame.columns = [str(c) for c in labels]
    if any(not c for c in frame.columns) or len(set(frame.columns)) != len(frame.columns):
        raise ValueError("empty or duplicate column labels are not safe for lineage")
    return frame, {"encoding": encoding, "delimiter": delimiter,
                   "header_detected": header_detected, "header_detection_method": method,
                   "schema_assignment": assignment,
                   "dialect_note": "all cells initially read as text; blank lines retained"}


def quote_identifier(identifier: str) -> str:
    if "\x00" in identifier:
        raise ValueError("NUL in SQLite identifier")
    return '"' + identifier.replace('"', '""') + '"'


def sqlite_tables(path: Path, max_rows: int, max_cells: int) -> list[tuple[str, pd.DataFrame, dict[str, Any]]]:
    uri = path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.execute("PRAGMA query_only = ON")
    result = []
    try:
        names = connection.execute(
            "SELECT name, type FROM sqlite_master "
            "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        if not names:
            raise ValueError("SQLite database contains no user tables or views")
        for name, object_type in names:
            quoted = quote_identifier(name)
            pragma = connection.execute(f"PRAGMA table_info({quoted})").fetchall()
            count = int(connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
            if count > max_rows or count * max(1, len(pragma)) > max_cells:
                raise ValueError(f"table {name!r} exceeds configured row/cell budget")
            cursor = connection.execute(f"SELECT * FROM {quoted}")
            labels = [item[0] for item in cursor.description]
            rows = cursor.fetchall()
            frame = pd.DataFrame([[as_text(v) for v in row] for row in rows], columns=labels)
            metadata = {
                "object_type": object_type,
                "declared_columns": [{"name": p[1], "declared_type": p[2],
                                      "not_null": bool(p[3]), "primary_key_position": p[5]}
                                     for p in pragma],
                "query": f"SELECT * FROM {quoted} (read-only introspected identifier)",
                "row_count_at_read": count,
            }
            result.append((name, frame, metadata))
    finally:
        connection.close()
    return result


def flatten_dict(value: Any, prefix: str = "") -> dict[str, Any]:
    output: dict[str, Any] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            output[name.lower()] = item
            output.update(flatten_dict(item, name))
    return output


def column_value(value: Any) -> Any:
    if isinstance(value, dict):
        for key in ("column", "name", "field", "variable", "value"):
            if key in value:
                return value[key]
    return value


def find_setting(case: dict[str, Any], aliases: Iterable[str], default: Any = None) -> Any:
    roots = [case.get("constraints", {}), case.get("analysis", {}),
             case.get("parameters", {}), case]
    alias_set = {a.lower() for a in aliases}
    for root in roots:
        flat = flatten_dict(root)
        for key, value in flat.items():
            if key.split(".")[-1] in alias_set:
                return column_value(value)
    return default


def dictionary_entries(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    dictionary_keys = {"data_dictionary", "dictionary", "field_dictionary",
                       "fields", "columns", "variables", "schema"}

    def visit(node: Any, parent: str = "") -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key.lower() in dictionary_keys:
                    if isinstance(value, list):
                        for item in value:
                            if isinstance(item, dict):
                                name = next((item[k] for k in ("name", "column", "field", "variable")
                                             if k in item), None)
                                if name is not None:
                                    entries[str(name)] = dict(item)
                    elif isinstance(value, dict):
                        # Either a field mapping or one field record.
                        name_key = next((k for k in ("name", "column", "field", "variable")
                                         if k in value), None)
                        if name_key:
                            entries[str(value[name_key])] = dict(value)
                        else:
                            for field, definition in value.items():
                                if field in {"required", "properties", "additionalProperties"}:
                                    continue
                                entries[str(field)] = (dict(definition) if isinstance(definition, dict)
                                                       else {"description": str(definition)})
                if key not in {"output_contract", "data_files"}:
                    visit(value, key)
        elif isinstance(node, list) and parent in dictionary_keys:
            for item in node:
                visit(item, parent)
    visit(case)
    return entries


def file_references(case: dict[str, Any], base: Path) -> list[tuple[Path, dict[str, Any]]]:
    references: list[tuple[Path, dict[str, Any]]] = []
    raw = case.get("data_files", [])
    if isinstance(raw, str):
        raw = [raw]
    elif isinstance(raw, dict):
        if any(k in raw for k in ("path", "file", "filename", "name")):
            raw = [raw]
        else:
            raw = [({"path": value} if isinstance(value, str) else value)
                   for value in raw.values()]
    for item in raw if isinstance(raw, list) else []:
        metadata: dict[str, Any] = {}
        if isinstance(item, str):
            name = item
        elif isinstance(item, dict):
            metadata = item
            name = next((item[k] for k in ("path", "file", "filename", "name") if k in item), None)
        else:
            continue
        if not name:
            continue
        path = Path(str(name)).expanduser()
        if not path.is_absolute():
            path = base / path
        references.append((path.resolve(), metadata))
    return references


def discover_sources(case_path: Path, case: dict[str, Any], input_root: Path | None) -> list[tuple[Path, dict[str, Any]]]:
    base = case_path.parent
    references = file_references(case, base)
    known = {p for p, _ in references}
    root = (input_root or base).resolve()
    if root.exists():
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.is_symlink() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
                continue
            resolved = path.resolve()
            generated = any(path_is_within(resolved, root / name) for name in ("output", "outputs", "work")
                            if (root / name).exists())
            if not generated and resolved not in known:
                references.append((resolved, {"discovery": "directory"}))
                known.add(resolved)
    return references


def path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def numeric_candidate(series: pd.Series, missing: set[str]) -> bool:
    values = [str(v).strip() for v in series.tolist() if str(v).strip().lower() not in missing]
    if not values:
        return False
    converted = pd.to_numeric(pd.Series(values), errors="coerce")
    return float(converted.notna().mean()) >= 0.8


def normalized_missing_tokens(case: dict[str, Any]) -> tuple[list[str], set[str]]:
    configured = find_setting(case, ["missing_tokens", "missing_values", "na_values"], [])
    if isinstance(configured, str):
        configured = [configured]
    tokens = list(DEFAULT_MISSING)
    if isinstance(configured, list):
        tokens.extend(str(v) for v in configured)
    tokens = list(dict.fromkeys(tokens))
    return tokens, {v.strip().lower() for v in tokens}


def parse_unit(column: str, entry: dict[str, Any]) -> tuple[str | None, str]:
    for key in ("unit", "units", "measurement_unit"):
        if key in entry:
            value = str(entry[key]).strip()
            if value and value.lower() not in {"unknown", "unspecified", "?", "na", "n/a"}:
                return value, f"data_dictionary.{key}"
            return None, "data_dictionary explicitly unspecified"
    match = re.match(r"^(.+?)\s*[\[（(]\s*([^\]）)]+)\s*[\]）)]$", column)
    if match:
        return match.group(2).strip(), "explicit column header bracket"
    match = re.match(r"^(.+?)_([A-Za-zµμ]+(?:/[A-Za-z0-9^_.-]+)?)$", column)
    if match and match.group(2).lower() in {
        "g", "mg", "kg", "ug", "µg", "μg", "ml", "l", "mm", "cm", "m", "km",
        "s", "min", "h", "hz", "kpa", "mpa", "pa", "c", "f", "k", "percent"
    }:
        return match.group(2), "explicit recognized unit suffix in column name"
    return None, "not stated; no unit inferred"


ROLE_SEGMENT_STOPWORDS = {
    "column", "field", "variable", "value", "values", "measurement", "measured",
    "number", "num", "id", "name", "type", "date", "day", "days", "year", "years",
    "time", "times", "total", "g", "mg", "kg", "ug", "µg", "μg", "ml", "l",
    "mm", "cm", "m", "km", "s", "min", "h", "hz", "kpa", "mpa", "pa", "c",
    "f", "k", "percent",
}


def column_name_terms(column: str) -> list[str]:
    """Full name, readable underscore phrase, and meaningful role-bearing segments."""
    lowered = column.strip().lower()
    candidates = [lowered, re.sub(r"[_\-.]+", " ", lowered)]
    candidates.extend(part for part in re.split(r"[_\-.]+", lowered)
                      if len(part) >= 3 and part not in ROLE_SEGMENT_STOPWORDS and not part.isdigit())
    return list(dict.fromkeys(term for term in candidates if term))


def term_position(text: str, term: str, start: int = 0) -> int:
    match = re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text[start:])
    return start + match.start() if match else -1


def column_mentioned_in_task(task: str, column: str) -> bool:
    lowered = task.lower()
    return any(term_position(lowered, term) >= 0 for term in column_name_terms(column))


def task_mentions_role(task: str, column: str, role: str) -> bool:
    lowered = task.lower()
    role_terms = {
        "group": ["group", "grouping", "factor", "分组", "组别", "处理组", "按"],
        "outcome": ["outcome", "response", "dependent", "endpoint", "结局", "响应", "因变量", "指标"],
        "key": ["primary key", "key column", "identifier", "主键", "唯一键", "标识"],
    }[role]
    for target in column_name_terms(column):
        start = 0
        while True:
            index = term_position(lowered, target, start)
            if index < 0:
                break
            context = lowered[max(0, index - 100): index + len(target) + 100]
            if any(term in context for term in role_terms):
                return True
            start = index + len(target)
    return False


def resolve_column(value: Any, columns: list[str]) -> str | None:
    if value is None:
        return None
    text = str(value)
    if text in columns:
        return text
    matches = [c for c in columns if c.lower() == text.lower()]
    return matches[0] if len(matches) == 1 else None


def natural_key(value: Any) -> tuple[int, Any]:
    text = str(value)
    try:
        return (0, float(text))
    except ValueError:
        return (1, text)


def observed_label(value: Any) -> str:
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    return str(value)


def resolve_levels(requested: Any, observed: list[str]) -> list[str]:
    """Resolve explicit group order without inventing levels absent from data."""
    if isinstance(requested, str):
        try:
            parsed = json.loads(requested)
            requested = parsed if isinstance(parsed, list) else [requested]
        except json.JSONDecodeError:
            requested = [requested]
    if not isinstance(requested, list):
        return observed
    lookup = {observed_label(v): v for v in observed}
    resolved = []
    for item in requested:
        key = observed_label(item)
        if key in lookup and lookup[key] not in resolved:
            resolved.append(lookup[key])
    return resolved + [v for v in observed if v not in resolved]


def finite_values(frame: pd.DataFrame, column: str) -> np.ndarray:
    values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)
    return values[np.isfinite(values)]


def descriptive_statistics(frame: pd.DataFrame, numeric_columns: list[str], units: dict[str, Any],
                           missing_tokens: list[str], outlier_meta: dict[str, Any]) -> dict[str, Any]:
    numeric: dict[str, Any] = {}
    for column in numeric_columns:
        values = finite_values(frame, column)
        n = int(values.size)
        missing = int(len(frame) - n)
        item: dict[str, Any] = {
            "n": n, "valid_n": n, "missing_n": missing,
            "unit": units.get(column, {}).get("unit"),
            "unit_source": units.get(column, {}).get("source"),
            "missing_rule": "variable-wise valid n; missing values are not zero-filled",
            "outlier_iqr": outlier_meta.get(column, {}),
        }
        if n:
            item.update({"min": float(np.min(values)), "max": float(np.max(values)),
                         "mean": float(np.mean(values)), "median": float(np.median(values))})
            item["q1"] = float(np.percentile(values, 25))
            item["q3"] = float(np.percentile(values, 75))
            item["iqr"] = item["q3"] - item["q1"]
        if n > 1:
            sd = float(np.std(values, ddof=1))
            item["sd"] = sd
            item["se_mean"] = sd / math.sqrt(n)
            critical = float(stats.t.ppf(0.975, n - 1))
            item["mean_ci_95"] = [item["mean"] - critical * item["se_mean"],
                                  item["mean"] + critical * item["se_mean"]]
            item["skewness"] = float(stats.skew(values, bias=False)) if n > 2 and sd > 0 else None
        numeric[column] = item
    categorical: dict[str, Any] = {}
    for column in frame.columns:
        if column in numeric_columns or column in RESERVED:
            continue
        values = frame[column]
        present = values[values.notna() & (values.astype(str) != "")]
        counts = Counter(str(v) for v in present)
        categorical[column] = {
            "n": int(len(present)), "missing_n": int(len(frame) - len(present)),
            "unique_n": len(counts),
            "counts": dict(counts.most_common(30)),
            "counts_truncated": len(counts) > 30,
        }
    return {"numeric": numeric, "categorical": categorical,
            "alpha_for_mean_ci": 0.05,
            "missing_tokens": missing_tokens,
            "calculation": "numpy/pandas/scipy; sample SD uses ddof=1; percentiles use linear interpolation"}


def hedges_g(first: np.ndarray, second: np.ndarray, alpha: float = 0.05) -> tuple[float | None, list[float] | None, str]:
    n1, n2 = len(first), len(second)
    df = n1 + n2 - 2
    if df <= 0:
        return None, None, "not estimable"
    ss = (n1 - 1) * np.var(first, ddof=1) + (n2 - 1) * np.var(second, ddof=1)
    pooled = math.sqrt(ss / df) if df > 0 else math.nan
    if not math.isfinite(pooled) or pooled == 0:
        return None, None, "pooled SD is zero or undefined"
    d = (float(np.mean(first)) - float(np.mean(second))) / pooled
    # Exact small-sample bias correction J(df), rather than the 1-3/(4df-1)
    # approximation. The interval remains a clearly labelled normal approximation.
    correction = math.exp(math.lgamma(df / 2.0) - math.lgamma((df - 1.0) / 2.0)
                          - 0.5 * math.log(df / 2.0))
    g = correction * d
    variance = (n1 + n2) / (n1 * n2) + g * g / (2.0 * df)
    if variance < 0 or not math.isfinite(variance):
        return g, None, "small-sample bias corrected; CI unavailable"
    half = float(stats.norm.ppf(1 - alpha / 2)) * math.sqrt(variance)
    return g, [g - half, g + half], f"exact J({df:g}) small-sample correction; approximate normal-theory {1-alpha:.0%} CI"


def group_diagnostics(groups: list[np.ndarray], labels: list[str], alpha: float) -> dict[str, Any]:
    """Describe assumptions without using diagnostic p-values to switch tests."""
    normality = []
    for label, values in zip(labels, groups):
        item: dict[str, Any] = {"group": label, "n": len(values),
                               "sd": float(np.std(values, ddof=1)) if len(values) >= 2 else None,
                               "skewness": float(stats.skew(values, bias=False)) if len(values) >= 3 and np.std(values) > 0 else None}
        if len(values) < 3 or np.std(values) == 0:
            item.update({"status": "not_assessed", "reason": "n<3 or zero variance"})
        elif len(values) > 5000:
            item.update({"status": "not_assessed", "reason": "Shapiro-Wilk p may be unreliable above n=5000; inspect skewness and plot"})
        else:
            shapiro = stats.shapiro(values)
            item.update({"status": "assessed", "W": float(shapiro.statistic),
                         "p_value": float(shapiro.pvalue),
                         "caution": "A non-significant normality test does not prove normality; it is not a selection gate."})
        normality.append(item)
    variance: dict[str, Any] = {"method": "Brown-Forsythe (Levene median)"}
    if len(groups) >= 2 and all(len(g) >= 2 for g in groups) and any(np.std(g) > 0 for g in groups):
        levene = stats.levene(*groups, center="median")
        variance.update({"status": "assessed", "statistic": float(levene.statistic),
                         "p_value": float(levene.pvalue), "df1": len(groups) - 1,
                         "df2": sum(len(g) for g in groups) - len(groups)})
    else:
        variance.update({"status": "not_assessed", "reason": "insufficient observations or all groups constant"})
    return {"normality": {"method": "Shapiro-Wilk", "groups": normality},
            "variance_homogeneity": variance, "alpha": alpha,
            "selection_policy": "prespecified_Welch_not_diagnostic_gated",
            "interpretation": "Diagnostics describe the data. They do not authorize switching to a smaller p value; Welch remains the prespecified mean-difference analysis."}


def rank_sensitivity(groups: list[np.ndarray], labels: list[str]) -> dict[str, Any]:
    """Rank-distribution sensitivity with its own estimand, never a replacement."""
    try:
        if len(groups) == 2 and all(len(g) for g in groups):
            result = stats.mannwhitneyu(groups[0], groups[1], alternative="two-sided",
                                       method="asymptotic", use_continuity=False)
            rank_biserial = 2 * float(result.statistic) / (len(groups[0]) * len(groups[1])) - 1
            return {"status": "ok", "method": "Mann-Whitney U (asymptotic, tie-corrected, no continuity correction)",
                    "estimand": "rank-probability superiority P(X>Y)+0.5P(X=Y), not a mean difference",
                    "U": float(result.statistic), "p_value": float(result.pvalue),
                    "rank_biserial_r": rank_biserial, "direction": f"{labels[0]} relative to {labels[1]}",
                    "role": "sensitivity_only_not_selected_from_p_value"}
        if len(groups) >= 3 and all(len(g) for g in groups):
            result = stats.kruskal(*groups)
            n = sum(len(g) for g in groups)
            return {"status": "ok", "method": "Kruskal-Wallis H (tie-corrected)",
                    "estimand": "rank distributions, not mean differences",
                    "H": float(result.statistic), "df": len(groups) - 1, "p_value": float(result.pvalue),
                    "epsilon_squared": (float(result.statistic) - len(groups) + 1) / (n - len(groups)) if n > len(groups) else None,
                    "role": "sensitivity_only_not_selected_from_p_value"}
    except ValueError as exc:
        return {"status": "not_estimable", "reason": f"rank sensitivity unavailable: {exc}"}
    return {"status": "not_estimable", "reason": "rank sensitivity needs two or more nonempty groups"}


def pearson_correlation(x_values: np.ndarray, y_values: np.ndarray, alpha: float) -> dict[str, Any]:
    """Pearson association, Fisher-z interval, slope and association-only interpretation."""
    output: dict[str, Any] = {"method": "Pearson correlation with Fisher-z confidence interval", "alpha": alpha}
    if len(x_values) < 3 or len(y_values) < 3 or np.std(x_values) == 0 or np.std(y_values) == 0:
        output.update({"status": "not_estimable", "reason": "need at least three complete pairs and nonzero variance in both variables"})
        return output
    pearson = stats.pearsonr(x_values, y_values)
    n = len(x_values)
    r = float(np.clip(pearson.statistic, -1.0, 1.0))
    if abs(r) >= 1:
        interval = [r, r]
    else:
        fisher = np.arctanh(r)
        half = stats.norm.ppf(1 - alpha / 2) / math.sqrt(n - 3)
        interval = [float(np.tanh(fisher - half)), float(np.tanh(fisher + half))]
    regression = stats.linregress(x_values, y_values)
    slope_se = float(regression.stderr)
    slope_ci = [float(regression.slope - stats.t.ppf(1-alpha/2, n-2)*slope_se),
                float(regression.slope + stats.t.ppf(1-alpha/2, n-2)*slope_se)]
    output.update({"status": "ok", "n": n, "r": r, "r_squared": r*r,
                   "df": n - 2, "t": float(pearson.statistic * math.sqrt((n-2)/(1-r*r))) if abs(r) < 1 else None,
                   "p_value": float(pearson.pvalue), "confidence_level": 1-alpha,
                   "confidence_interval": interval, "ci_method": "Fisher z; interval is for population correlation, not individual predictions",
                   "slope_per_x_unit": float(regression.slope), "slope_ci": slope_ci,
                   "intercept": float(regression.intercept),
                   "direction": "positive" if r > 0 else "negative" if r < 0 else "zero",
                   "role": "association_not_causation"})
    return output


def simple_linear_regression(x_values: np.ndarray, y_values: np.ndarray, alpha: float) -> dict[str, Any]:
    """OLS slope/intercept with conventional and HC3 heteroskedasticity-robust intervals."""
    output: dict[str, Any] = {"method": "Ordinary least squares with HC3 robust slope interval", "alpha": alpha}
    if len(x_values) < 3 or np.std(x_values) == 0 or np.std(y_values) == 0:
        output.update({"status": "not_estimable", "reason": "need at least three complete pairs and nonzero x/y variance"})
        return output
    x, y = x_values.astype(float), y_values.astype(float)
    n = len(x)
    mean_x, mean_y = float(np.mean(x)), float(np.mean(y))
    centered_x = x - mean_x
    sxx = float(centered_x @ centered_x)
    if sxx <= 0:
        output.update({"status": "not_estimable", "reason": "design matrix is rank deficient"})
        return output
    slope = float((centered_x @ (y - mean_y)) / sxx)
    intercept = mean_y - slope * mean_x
    residuals = y - (intercept + slope * x)
    sse = float(residuals @ residuals)
    exact_fit = sse <= 100 * np.finfo(float).eps * float(y @ y)
    if sse <= 0 and not exact_fit:
        output.update({"status": "not_estimable", "reason": "zero residual variance; slope uncertainty is degenerate"})
        return output
    leverage = 1.0 / n + centered_x**2 / sxx
    if np.any(leverage >= 1):
        output.update({"status": "not_estimable", "reason": "HC3 undefined for a point with leverage one"})
        return output
    scaled = np.zeros(n) if exact_fit else residuals / (1 - leverage)
    hc3_slope_variance = float(np.sum(centered_x**2 * scaled**2) / (sxx*sxx))
    critical = float(stats.t.ppf(1-alpha/2, n-2))
    slope_ols_se = math.sqrt(0.0 if exact_fit else sse / ((n-2)*sxx))
    slope_hc3_se = math.sqrt(hc3_slope_variance)
    intercept_ols_se = math.sqrt(0.0 if exact_fit else (sse/(n-2)) * (1/n + mean_x*mean_x/sxx))
    output.update({"status": "ok", "n": n, "df": n-2,
                   "slope": slope, "intercept": intercept,
                   "slope_se_ols": slope_ols_se, "slope_ci": [slope-critical*slope_ols_se, slope+critical*slope_ols_se],
                   "slope_se_hc3": slope_hc3_se, "slope_ci_hc3": [slope-critical*slope_hc3_se, slope+critical*slope_hc3_se],
                   "confidence_level": 1-alpha,
                   "intercept_se_ols": intercept_ols_se,
                   "r_squared": float(1-sse/np.sum((y-np.mean(y))**2)),
                   "residual_sd": math.sqrt(sse/(n-2)),
                   "residual_shapiro_p": None if exact_fit or n > 5000 else float(stats.shapiro(residuals).pvalue),
                   "max_leverage": float(np.max(leverage)),
                   "exact_fit_zero_residual_variance": bool(exact_fit),
                   "interpretation": "Slope is expected y change per one x unit in the observed range; HC3 protects only against heteroskedasticity, not confounding, nonlinearity or dependence."})
    return output


def welch_test(first: np.ndarray, second: np.ndarray, alpha: float) -> dict[str, Any]:
    output: dict[str, Any] = {"method": "Welch independent two-sample t test",
                              "n1": len(first), "n2": len(second), "alpha": alpha,
                              "direction": "group_1 minus group_2"}
    if len(first) < 2 or len(second) < 2:
        output.update({"status": "not_estimable", "reason": "each group needs at least two finite observations"})
        return output
    mean1, mean2 = float(np.mean(first)), float(np.mean(second))
    var1, var2 = float(np.var(first, ddof=1)), float(np.var(second, ddof=1))
    output.update({"mean1": mean1, "mean2": mean2, "mean_difference": mean1 - mean2,
                   "sd1": math.sqrt(var1), "sd2": math.sqrt(var2)})
    standard_error = math.sqrt(var1 / len(first) + var2 / len(second))
    if standard_error == 0:
        output.update({"status": "not_estimable", "reason": "both group standard errors are zero",
                       "hedges_g": None, "hedges_g_ci_95": None})
        return output
    denominator = (var1 / len(first) + var2 / len(second)) ** 2
    df = denominator / ((var1 / len(first)) ** 2 / (len(first) - 1) +
                        (var2 / len(second)) ** 2 / (len(second) - 1))
    statistic = (mean1 - mean2) / standard_error
    pvalue = float(2 * stats.t.sf(abs(statistic), df))
    critical = float(stats.t.ppf(1 - alpha / 2, df))
    ci = [mean1 - mean2 - critical * standard_error,
          mean1 - mean2 + critical * standard_error]
    g, g_ci, g_note = hedges_g(first, second, alpha)
    output.update({"status": "ok", "t": float(statistic), "df": float(df), "p_value": pvalue,
                   "mean_difference_ci": ci, "confidence_level": 1 - alpha,
                    "hedges_g": g, "hedges_g_ci": g_ci, "hedges_g_ci_95": g_ci if math.isclose(alpha, 0.05) else None,
                    "hedges_g_ci_level": 1-alpha, "hedges_g_note": g_note})
    return output


def holm_adjust(tests: list[dict[str, Any]]) -> None:
    valid = [(i, t["p_value"]) for i, t in enumerate(tests) if t.get("p_value") is not None]
    ordered = sorted(valid, key=lambda item: item[1])
    running = 0.0
    m = len(ordered)
    for rank, (index, pvalue) in enumerate(ordered):
        adjusted = min(1.0, (m - rank) * pvalue)
        running = max(running, adjusted)
        tests[index]["holm_adjusted_p"] = running
        tests[index]["multiplicity_family_size"] = m


def welch_anova(groups: list[np.ndarray], alpha: float) -> dict[str, Any]:
    output: dict[str, Any] = {"method": "Welch one-way ANOVA", "alpha": alpha}
    k = len(groups)
    if k < 3 or any(len(g) < 2 for g in groups):
        output.update({"status": "not_estimable", "reason": "at least three groups with n>=2 required"})
        return output
    ns = np.array([len(g) for g in groups], dtype=float)
    means = np.array([np.mean(g) for g in groups], dtype=float)
    variances = np.array([np.var(g, ddof=1) for g in groups], dtype=float)
    if np.any(variances <= 0):
        output.update({"status": "not_estimable", "reason": "Welch ANOVA requires positive variance in every group",
                       "group_means": means.tolist(), "group_variances": variances.tolist()})
        return output
    weights = ns / variances
    weight_sum = float(np.sum(weights))
    weighted_mean = float(np.sum(weights * means) / weight_sum)
    a = float(np.sum((1 - weights / weight_sum) ** 2 / (ns - 1)))
    if a <= 0:
        output.update({"status": "not_estimable", "reason": "Welch degrees of freedom denominator is zero"})
        return output
    numerator = float(np.sum(weights * (means - weighted_mean) ** 2) / (k - 1))
    correction = 1 + 2 * (k - 2) / (k * k - 1) * a
    fvalue = numerator / correction
    df2 = (k * k - 1) / (3 * a)
    pvalue = float(stats.f.sf(fvalue, k - 1, df2))
    classical = stats.f_oneway(*groups)
    all_values = np.concatenate(groups)
    grand = float(np.mean(all_values))
    ssb = float(sum(len(g) * (np.mean(g) - grand) ** 2 for g in groups))
    ssw = float(sum(np.sum((g - np.mean(g)) ** 2) for g in groups))
    sst = ssb + ssw
    msw = ssw / (len(all_values) - k)
    eta = ssb / sst if sst > 0 else None
    omega = (ssb - (k - 1) * msw) / (sst + msw) if sst + msw > 0 else None
    output.update({"status": "ok", "F": float(fvalue), "df1": k - 1, "df2": float(df2),
                   "p_value": pvalue, "classical_omnibus_sensitivity": {
                       "method": "ordinary one-way ANOVA", "F": float(classical.statistic),
                       "p_value": float(classical.pvalue), "df1": k - 1,
                       "df2": int(len(all_values) - k)},
                   "effect_size": {"eta_squared": eta, "omega_squared": omega,
                                   "basis": "ordinary unweighted ANOVA sums of squares; not a Welch effect-size CI"},
                   "group_means": means.tolist(), "group_variances": variances.tolist()})
    return output


def categorical_test(frame: pd.DataFrame, group: str, outcome: str, alpha: float) -> dict[str, Any]:
    subset = frame[[group, outcome]].dropna()
    subset = subset[(subset[group].astype(str) != "") & (subset[outcome].astype(str) != "")]
    table = pd.crosstab(subset[group].astype(str), subset[outcome].astype(str))
    if table.shape[0] < 2 or table.shape[1] < 2:
        return {"status": "not_estimable", "reason": "contingency table needs at least two levels per variable"}
    chi = stats.chi2_contingency(table.to_numpy(), correction=False)
    n = int(table.to_numpy().sum())
    denominator = min(table.shape[0] - 1, table.shape[1] - 1)
    cramers = math.sqrt(chi.statistic / (n * denominator)) if n and denominator else None
    output = {"status": "ok", "method": "Pearson chi-square test of independence",
              "chi_square": float(chi.statistic), "df": int(chi.dof), "p_value": float(chi.pvalue),
              "alpha": alpha, "contingency_table": table.to_dict(),
              "effect_size": {"cramers_v": cramers},
              "expected_frequency_min": float(np.min(chi.expected_freq))}
    if table.shape == (2, 2):
        fisher = stats.fisher_exact(table.to_numpy())
        output["fisher_exact_sensitivity"] = {"odds_ratio": float(fisher.statistic), "p_value": float(fisher.pvalue)}
    if np.min(chi.expected_freq) < 5:
        output["warning"] = "Some expected cell counts are below 5; chi-square approximation is uncertain."
        expected = chi.expected_freq
        output["expected_frequency_below_5_fraction"] = float(np.mean(expected < 5))
        if table.shape == (2, 2):
            output["preferred_inference"] = "Fisher exact two-sided p when expected cells are sparse; odds ratio is association, not causation."
            output["fisher_exact_preferred_p"] = float(output["fisher_exact_sensitivity"]["p_value"])
        elif np.min(expected) < 1 or np.mean(expected < 5) > 0.20:
            output["approximation_status"] = "unreliable"
            output["preferred_inference"] = "Do not rely on the asymptotic chi-square p; pool only with scientific justification or use an exact/permutation method."
    return output


def cross_source_consistency(tables: list[dict[str, Any]], missing_set: set[str]) -> list[dict[str, Any]]:
    reports = []
    for i, left in enumerate(tables):
        for right in tables[i + 1:]:
            a, b = left["frame"], right["frame"]
            common = [c for c in a.columns if c in b.columns]
            report: dict[str, Any] = {"left": left["table_id"], "right": right["table_id"],
                                      "shared_columns": common,
                                      "left_rows": len(a), "right_rows": len(b)}
            if not common:
                report["status"] = "not_comparable"
                reports.append(report)
                continue
            left_hash = hashlib.sha256(canonical(a[common].astype(str).values.tolist()).encode()).hexdigest()
            right_hash = hashlib.sha256(canonical(b[common].astype(str).values.tolist()).encode()).hexdigest()
            report["shared_projection_equal_in_row_order"] = bool(
                len(a) == len(b) and left_hash == right_hash)
            comparisons = {}
            for column in common:
                av, bv = a[column].astype(str), b[column].astype(str)
                item = {"left_missing_text_n": int((av.str.strip() == "").sum()),
                        "right_missing_text_n": int((bv.str.strip() == "").sum())}
                av_for_numeric = av.mask(av.str.strip().str.lower().isin(missing_set))
                bv_for_numeric = bv.mask(bv.str.strip().str.lower().isin(missing_set))
                an = pd.to_numeric(av_for_numeric, errors="coerce")
                bn = pd.to_numeric(bv_for_numeric, errors="coerce")
                if an.notna().any() and bn.notna().any():
                    item["left_numeric_mean_missing_normalized"] = float(an.mean())
                    item["right_numeric_mean_missing_normalized"] = float(bn.mean())
                if len(a) == len(b):
                    item["same_position_text_mismatch_n"] = int((av != bv).sum())
                comparisons[column] = item
            report["column_checks"] = comparisons
            report["interpretation"] = "Audit only: similarity does not prove duplicate provenance; sources are not pooled automatically."
            reports.append(report)
    return reports


def required_fields(contract: Any) -> list[str]:
    if isinstance(contract, list):
        return [str(x) for x in contract]
    if isinstance(contract, dict):
        for key in ("required_fields", "required"):
            if isinstance(contract.get(key), list):
                return [str(x) for x in contract[key]]
        for key in ("fields", "properties"):
            if isinstance(contract.get(key), dict):
                return [str(x) for x in contract[key]]
        # Some contracts nest the result schema one level below a file name.
        for key, value in contract.items():
            if isinstance(value, dict) and any(k in value for k in ("required_fields", "required", "fields", "properties")):
                nested = required_fields(value)
                if nested:
                    return nested
        metadata = {"title", "description", "type", "version", "additionalProperties"}
        return [str(k) for k in contract if k not in metadata]
    return []


def generic_field(name: str) -> dict[str, Any]:
    return {"status": "not_applicable", "field": name,
            "reason": "No recognized analysis mapping; preserved to satisfy the input contract without inventing content."}


def apply_output_contract(result: dict[str, Any], fields: list[str]) -> None:
    aliases = {
        "descriptives": "descriptive", "descriptive_statistics": "descriptive",
        "hypothesis_tests": "hypothesis_test", "test": "hypothesis_test",
        "effect_sizes": "effect_size", "confidence_intervals": "confidence_interval",
        "changes": "change_records", "data_cleaning": "cleaning",
        "conclusion": "interpretation", "source": "sources",
    }
    for field in fields:
        if field in result:
            continue
        target = aliases.get(field)
        if target and target in result:
            result[field] = result[target]
        else:
            result[field] = generic_field(field)


def make_plot(frame: pd.DataFrame, numeric: list[str], group: str | None, outcome: str | None,
              units: dict[str, Any], path: Path, synthetic: bool, seed: int,
              design: str = "group_comparison", x_column: str | None = None,
              y_column: str | None = None) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    column = outcome if outcome in numeric else (numeric[0] if numeric else None)
    fig, ax = plt.subplots(figsize=(9, 5.4))
    if design in {"correlation", "simple_linear_regression"} and x_column and y_column:
        pairs = frame[[x_column, y_column]].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        if len(pairs):
            ax.scatter(pairs[x_column], pairs[y_column], s=28, alpha=.75, color="#4c78a8", edgecolors="white", linewidths=.4)
            if design == "simple_linear_regression" and len(pairs) >= 3 and pairs[x_column].std() > 0:
                fit = stats.linregress(pairs[x_column].to_numpy(dtype=float), pairs[y_column].to_numpy(dtype=float))
                grid = np.linspace(float(pairs[x_column].min()), float(pairs[x_column].max()), 100)
                ax.plot(grid, fit.intercept + fit.slope*grid, color="#e45756", linewidth=2, label=f"OLS slope={fit.slope:.4g}")
                ax.legend(frameon=False, fontsize=9)
            ax.set_xlabel(x_column + (f" [{units.get(x_column, {}).get('unit')}]" if units.get(x_column, {}).get("unit") else " [unit not stated]"))
            ax.set_ylabel(y_column + (f" [{units.get(y_column, {}).get('unit')}]" if units.get(y_column, {}).get("unit") else " [unit not stated]"))
            ax.set_title(("SYNTHETIC EXAMPLE - " if synthetic else "") + ("Pearson association" if design == "correlation" else "OLS fit; inspect residuals and leverage separately"), fontsize=11)
        else:
            ax.text(.5, .5, "No complete numeric x/y pairs", ha="center", va="center")
    elif column is None:
        ax.text(0.5, 0.5, "No numeric outcome available", ha="center", va="center")
    elif group and group in frame:
        labels, arrays = [], []
        for level, part in frame.groupby(group, dropna=True, sort=True):
            values = finite_values(part, column)
            if len(values):
                labels.append(str(level))
                arrays.append(values)
        if arrays:
            ax.boxplot(arrays, tick_labels=labels)
            rng = np.random.default_rng(seed)
            for index, values in enumerate(arrays, 1):
                jitter = rng.uniform(-0.06, 0.06, len(values))
                ax.scatter(np.full(len(values), index) + jitter, values, s=17, alpha=0.55)
            ax.set_xlabel(group)
        else:
            ax.text(0.5, 0.5, "No finite grouped values", ha="center")
    else:
        values = finite_values(frame, column)
        ax.hist(values, bins=min(20, max(5, int(math.sqrt(len(values))) if len(values) else 5)),
                color="#4c78a8", edgecolor="white")
        ax.set_xlabel(column)
    unit = units.get(column, {}).get("unit") if column else None
    if not (design in {"correlation", "simple_linear_regression"} and x_column and y_column):
        ax.set_ylabel(column + (f" [{unit}]" if unit else " [unit not stated]") if column else "value")
    if not (design in {"correlation", "simple_linear_regression"} and x_column and y_column):
        title = "Lineage-cleaned values; IQR outliers marked, not removed"
        if synthetic:
            # Keep the rendered SVG portable even when no CJK font is installed;
            # report.md and result.json carry the Chinese “合成示例” notice too.
            title = "SYNTHETIC EXAMPLE - " + title
        ax.set_title(title, fontsize=11)
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    fig.savefig(path, format="svg", metadata={
        "Title": "合成示例 / SYNTHETIC EXAMPLE" if synthetic else "Lineage-cleaned distribution"
    })
    plt.close(fig)


def build_report(result: dict[str, Any], synthetic: bool) -> str:
    lines = []
    if synthetic:
        lines += ["# 合成示例：数据谱系与统计分析报告", "", "> **合成示例，仅用于演示；不是正式案例答案。**", ""]
    else:
        lines = ["# 数据谱系与统计分析报告", ""]
    lines += [f"- case_id：`{result.get('case_id')}`", f"- 状态：**{result.get('status')}**",
              f"- 主分析源：`{result.get('analysis_plan', {}).get('table_id')}`",
              "- 清洗原则：缺失不零填；完全重复与键重复分别标记；IQR 异常不删除。", ""]
    lines += ["## 数据来源与 SHA-256", ""]
    for source in result.get("sources", []):
        if isinstance(source, dict) and source.get("sha256"):
            lines.append(f"- `{source.get('path')}` → `{source.get('snapshot')}`  ")
            lines.append(f"  SHA-256 `{source['sha256']}`；{source.get('size_bytes')} bytes；解析状态 {source.get('parse_status')}")
    lines += ["", "## 描述统计（按变量有效 n）", "", "|变量|n|缺失|均值|SD|中位数|Q1|Q3|单位|", "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for name, item in result.get("descriptive", {}).get("numeric", {}).items():
        lines.append("|{}|{}|{}|{}|{}|{}|{}|{}|{}|".format(
            name, item.get("n"), item.get("missing_n"), item.get("mean"), item.get("sd"),
            item.get("median"), item.get("q1"), item.get("q3"), item.get("unit") or "未说明"))
    test = result.get("hypothesis_test", {})
    lines += ["", "## 推断结果与适用条件", ""]
    plan = test.get("analysis_plan", result.get("analysis_plan", {}))
    lines.append(f"- 设计：`{plan.get('design', 'group_comparison')}`；α={test.get('alpha', plan.get('alpha'))}；方向来源：{plan.get('direction_source', '见 analysis_plan')}。")
    if test.get("status") == "ok":
        if test.get("method") == "Pearson correlation with Fisher-z confidence interval":
            interval = test["confidence_interval"]
            lines += [f"- Pearson r={test['r']:.8g}；{1-test['alpha']:.0%} Fisher-z CI [{interval[0]:.8g}, {interval[1]:.8g}]；p={test['p_value']:.8g}。",
                      f"- 线性斜率={test['slope_per_x_unit']:.8g}（{plan.get('y_unit') or 'y单位未说明'} / {plan.get('x_unit') or 'x单位未说明'}）；R²={test['r_squared']:.8g}。",
                      "- 区间针对总体相关系数；不是个体观测范围，也不是因果效应。"]
        elif "slope" in test:
            interval = test["slope_ci_hc3"]
            lines += [f"- OLS 斜率={test['slope']:.8g}；HC3 {1-test['alpha']:.0%} CI [{interval[0]:.8g}, {interval[1]:.8g}]；常规 CI [{test['slope_ci'][0]:.8g}, {test['slope_ci'][1]:.8g}]。",
                      f"- 截距={test['intercept']:.8g}；R²={test['r_squared']:.8g}；残差 SD={test['residual_sd']:.8g}；最大杠杆={test['max_leverage']:.6g}。",
                      "- HC3 只调整异方差；不能消除混杂、非线性、自相关或观测不独立。"]
        elif "mean_difference" in test:
            interval = test["mean_difference_ci"]
            effect = result.get("effect_size", {})
            gci = test.get("hedges_g_ci")
            lines += [f"- Welch t={test['t']:.8g}，df={test['df']:.8g}，p={test['p_value']:.8g}。",
                      f"- 均值差（{plan.get('group_order', [])[0]} − {plan.get('group_order', [])[1]}）={test['mean_difference']:.8g} {plan.get('outcome_unit') or '单位未说明'}；{1-test['alpha']:.0%} CI [{interval[0]:.8g}, {interval[1]:.8g}]。",
                      f"- Hedges g={test.get('hedges_g')}；{1-test['alpha']:.0%} 近似 CI " + (f"[{gci[0]:.8g}, {gci[1]:.8g}]。" if gci else "不可估计。"),
                      f"- 差值的 CI 与 p 值使用同一 Welch–Satterthwaite 自由度；未根据诊断或较小 p 值换方法。"]
        elif "F" in test:
            lines += [f"- Welch F={test['F']:.8g}，df=({test['df1']}, {test['df2']:.8g})，p={test['p_value']:.8g}。",
                      f"- 经典平方和口径 η²={test['effect_size']['eta_squared']}，ω²={test['effect_size']['omega_squared']}；它们不是 Welch F 的区间效应量。"]
        elif "chi_square" in test:
            lines += [f"- Pearson χ²={test['chi_square']:.8g}，df={test['df']}，p={test['p_value']:.8g}；Cramér's V={test['effect_size']['cramers_v']:.8g}。",
                      f"- 最小期望频数={test['expected_frequency_min']:.6g}；{test.get('preferred_inference', '检查列联表假设。')}"]
        posthoc = test.get("posthoc", {}).get("tests", [])
        if posthoc:
            lines += ["", "### 事后比较（Holm 调整 p）", "", "|比较|均值差|未调整 CI|raw p|Holm p|", "|---|---:|---|---:|---:|"]
            for pair in posthoc:
                interval = pair.get("mean_difference_ci", [None, None])
                lines.append(f"|{pair['group_1']} − {pair['group_2']}|{pair.get('mean_difference')}|[{interval[0]}, {interval[1]}]|{pair.get('p_value')}|{pair.get('holm_adjusted_p')}|")
            lines += ["", "这些是单比较 95% 区间，不是 Holm 同时区间；家族结论以 Holm p 为准。"]
        diagnostics = test.get("diagnostics", {})
        if diagnostics:
            lines += ["", "### 分布诊断（不用于择优）", "", "|组|n|SD|偏度|Shapiro W|Shapiro p|", "|---|---:|---:|---:|---:|---:|"]
            for item in diagnostics.get("normality", {}).get("groups", []):
                lines.append(f"|{item['group']}|{item['n']}|{item.get('sd')}|{item.get('skewness')}|{item.get('W')}|{item.get('p_value')}|")
            variance = diagnostics.get("variance_homogeneity", {})
            lines.append(f"\nBrown–Forsythe：{variance.get('status')}；统计量={variance.get('statistic')}，p={variance.get('p_value')}。未通过/未检验都不自动切换主检验。")
        sensitivity = test.get("sensitivity", {})
        if sensitivity.get("status") == "ok":
            lines += ["", "### 不同估计目标的敏感性分析", "", f"- {sensitivity['method']}：p={sensitivity['p_value']}；估计目标={sensitivity['estimand']}。",
                      "- 秩检验的显著性不一致时，应报告目标差异，而不是挑选更有利的 p 值。"]
    else:
        lines.append(f"- 状态：{test.get('status')}；原因：{test.get('reason', '未执行')}。")
    if plan.get("excluded_for_this_test_n") is not None:
        lines.append(f"- 本次分析因分组/结局缺失或非数值排除 {plan['excluded_for_this_test_n']} 行；逐行理由见 `cleaned.csv`。")
    lines += ["## 解释", "", str(result.get("interpretation", "未生成解释")), "",
              "## 限制与不确定性", ""]
    for item in result.get("limitations", []):
        lines.append(f"- {item}")
    for item in result.get("uncertainty", []):
        lines.append(f"- {item.get('message', item) if isinstance(item, dict) else item}")
    lines += ["", "## 可复核文件", "", "- `result.json`：动态合同字段与全部结果。",
              "- `cleaned.csv`：保留原始行及谱系列。", "- `change_ledger.csv`：行级变更与标记。",
              "- `source_manifest.json`：原始快照、哈希、SQLite 查询和跨源检查。",
              "- `distribution.svg`：分布/组间图。", "", "## 复跑", "",
              "```bash", result.get("run", {}).get("command", "python3 lineage_pipeline.py --help"), "```", ""]
    return "\n".join(lines)


def run_pipeline(args: argparse.Namespace) -> int:
    started = utc_now()
    case_path = Path(args.case).resolve()
    output = Path(args.output).resolve()
    work = Path(args.work).resolve()
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(work / "matplotlib"))
    np.random.seed(args.seed)
    case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    case_id = str(case.get("case_id", case.get("id", case_path.stem)))
    contract = case.get("output_contract", {})
    fields = required_fields(contract)
    task_path = Path(args.task).resolve() if args.task else case_path.parent / "task.md"
    task = task_path.read_text(encoding="utf-8-sig") if task_path.exists() else ""
    synthetic = bool(case.get("synthetic_example") or case.get("metadata", {}).get("synthetic_example"))
    command = (f"python3 {shlex_quote(str(Path(__file__).resolve()))} --case {shlex_quote(str(case_path))} "
               f"--task {shlex_quote(str(task_path))} --work {shlex_quote(str(work))} "
               f"--output {shlex_quote(str(output))} --seed {args.seed}")
    result: dict[str, Any] = {
        "case_id": case_id, "status": "partial", "run_status": "initializing",
        "cleaning": {"status": "pending"}, "descriptive": {},
        "hypothesis_test": {"status": "not_run"}, "effect_size": {"status": "not_run"},
        "confidence_interval": {"status": "not_run"}, "interpretation": "运行尚未完成。",
        "limitations": [], "sources": [], "uncertainty": [], "change_records": {},
        "output_contract_required_fields": fields,
    }
    apply_output_contract(result, fields)
    dump_json(output / "result.json", result)  # honest early partial artifact
    limitations: list[str] = []
    uncertainty: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    cleaned_written_this_run = False
    snapshots = output / "source_snapshots"
    snapshots.mkdir(exist_ok=True)
    manifest: dict[str, Any] = {
        "manifest_version": "1.0", "case_id": case_id, "created_at": started,
        "case_file": str(case_path), "case_sha256": sha256_file(case_path),
        "task_file": str(task_path) if task_path.exists() else None,
        "task_sha256": sha256_file(task_path) if task_path.exists() else None,
        "random_seed": args.seed,
        "software": {"python": sys.version, "platform": platform.platform(),
                     "numpy": np.__version__, "pandas": pd.__version__,
                     "scipy": scipy.__version__, "matplotlib": importlib.metadata.version("matplotlib")},
        "sources": [], "cross_source_consistency": [],
        **({"example_notice": "合成示例，仅用于演示；不是正式案例答案。"} if synthetic else {}),
    }
    try:
        input_root = Path(args.input_root).resolve() if args.input_root else case_path.parent
        dictionary = dictionary_entries(case)
        missing_tokens, missing_set = normalized_missing_tokens(case)
        references = discover_sources(case_path, case, input_root)
        missing_declared = [str(p) for p, _ in references if not p.exists()]
        manifest["missing_declared_files"] = missing_declared
        for missing_path in missing_declared:
            limitations.append(f"声明的数据文件不存在：{missing_path}；未用其他文件冒充该来源。")
        references = [(p, m) for p, m in references if p.exists() and p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES]
        if not references:
            raise ValueError("No existing CSV/TSV/TXT/SQLite data files were discovered")
        tables: list[dict[str, Any]] = []
        for index, (path, refmeta) in enumerate(references, 1):
            source_id = f"S{index:03d}"
            suffix = path.suffix.lower()
            snapshot_name = f"{source_id}_{re.sub(r'[^A-Za-z0-9_.-]', '_', path.name)}"
            snapshot = snapshots / snapshot_name
            shutil.copyfile(path, snapshot)
            source: dict[str, Any] = {
                "source_id": source_id, "path": str(path), "snapshot": str(snapshot.relative_to(output)),
                "sha256": sha256_file(path), "snapshot_sha256": sha256_file(snapshot),
                "size_bytes": path.stat().st_size, "reference_metadata": safe(refmeta),
                "tables": [], "parse_status": "pending",
            }
            manifest["sources"].append(source)
            try:
                if suffix in {".sqlite", ".sqlite3", ".db"}:
                    loaded = sqlite_tables(path, args.max_rows, args.max_cells)
                else:
                    frame, metadata = read_delimited(path, dictionary, missing_set)
                    loaded = [("csv_table", frame, metadata)]
                for table_name, frame, metadata in loaded:
                    if len(frame) > args.max_rows or len(frame) * max(1, len(frame.columns)) > args.max_cells:
                        raise ValueError(f"table {table_name!r} exceeds row/cell budget")
                    table_id = f"{source_id}::{table_name}"
                    table_meta = {"table_id": table_id, "table": table_name,
                                  "rows": len(frame), "columns": list(frame.columns), **metadata}
                    source["tables"].append(table_meta)
                    if metadata.get("header_detected") is False:
                        uncertainty.append({
                            "type": "header_not_detected_schema_assigned", "source_id": source_id,
                            "source_path": str(path), "table": table_name,
                            "header_detected": False,
                            "schema_assignment": metadata.get("schema_assignment"),
                            "message": (f"{path} 未检测到表头；首行作为数据保留，仅按已声明顺序或经验证的结构模式补字段名。"
                                        "字段语义、来源和单位仍需人工确认；未填数据或预制结果。"),
                        })
                    tables.append({"table_id": table_id, "source_id": source_id,
                                   "source_path": str(path), "table": table_name,
                                   "frame": frame, "reference_metadata": refmeta,
                                   "metadata": metadata})
                source["parse_status"] = "ok"
            except Exception as exc:
                source["parse_status"] = "failed"
                source["error"] = f"{type(exc).__name__}: {exc}"
                limitations.append(f"源 {path} 解析失败：{type(exc).__name__}: {exc}")
        if not tables:
            raise ValueError("All discovered sources failed parsing; see source_manifest.json")
        manifest["cross_source_consistency"] = cross_source_consistency(tables, missing_set)
        primary_source = find_setting(case, ["primary_source", "source_file", "data_source", "primary_file"])
        primary_table = find_setting(case, ["primary_table", "table_name", "source_table"])
        explicit_order = {str(path): i for i, (path, _) in enumerate(references)}
        task_lower = task.lower()

        def table_score(table: dict[str, Any]) -> tuple[float, int, int, int]:
            score = 0.0
            if primary_source and (Path(str(primary_source)).name == Path(table["source_path"]).name or
                                   str(primary_source) == table["source_path"]):
                score += 1e12
            if primary_table and str(primary_table) == table["table"]:
                score += 5e11
            if Path(table["source_path"]).name.lower() in task_lower:
                score += 1e10
            if "table" in table["reference_metadata"] and table["reference_metadata"]["table"] == table["table"]:
                score += 5e9
            numeric_n = sum(numeric_candidate(table["frame"][c], missing_set) for c in table["frame"].columns)
            return (score, numeric_n, len(table["frame"]), -explicit_order.get(table["source_path"], 9999))

        selected = sorted(tables, key=table_score, reverse=True)[0]
        raw = selected["frame"].copy()
        if any(c in raw.columns for c in RESERVED):
            raise ValueError("Input columns collide with reserved lineage columns")
        if len(raw.columns) == 0:
            raise ValueError("Selected table has zero columns")
        numeric = [c for c in raw.columns if numeric_candidate(raw[c], missing_set)]
        units = {c: dict(zip(("unit", "source"), parse_unit(c, dictionary.get(c, {})))) for c in raw.columns}
        unknown_units = [c for c in numeric if units[c]["unit"] is None]
        for column in unknown_units:
            uncertainty.append({"type": "unit_unknown", "column": column,
                                "message": f"{column} 的单位未明确；保留原数值，不猜测、不换算。"})
        columns = list(raw.columns)
        group_value = find_setting(case, ["group_column", "grouping_variable", "group", "factor", "treatment_column"])
        outcome_value = find_setting(case, ["outcome_column", "outcome", "response", "dependent_variable", "endpoint", "target"])
        x_value = find_setting(case, ["x_column", "x_variable", "predictor", "independent_variable", "x"])
        y_value = find_setting(case, ["y_column", "y_variable", "outcome_column", "dependent_variable", "y"])
        design_value = str(find_setting(case, ["design", "analysis_design"], "")).lower()
        key_value = find_setting(case, ["key_columns", "primary_key", "keys", "id_column"], [])
        if isinstance(key_value, str):
            key_value = [key_value]
        keys = [resolve_column(v, columns) for v in key_value] if isinstance(key_value, list) else []
        keys = [k for k in keys if k]
        for name, entry in dictionary.items():
            role = str(entry.get("role", entry.get("type", ""))).lower()
            resolved = resolve_column(name, columns)
            if not resolved:
                continue
            if not group_value and any(x in role for x in ("group", "factor", "分组")):
                group_value = resolved
            if not outcome_value and any(x in role for x in ("outcome", "response", "dependent", "结局")):
                outcome_value = resolved
            if not keys and any(x in role for x in ("key", "identifier")):
                keys = [resolved]
        if not keys:
            declared = selected.get("metadata", {}).get("declared_columns", [])
            primary_key_fields = sorted((item for item in declared if item.get("primary_key_position", 0) > 0),
                                        key=lambda item: item["primary_key_position"])
            keys = [resolve_column(item["name"], columns) for item in primary_key_fields]
            keys = [key for key in keys if key]
        group = resolve_column(group_value, columns)
        outcome = resolve_column(outcome_value, columns)
        x_column, y_column = resolve_column(x_value, columns), resolve_column(y_value, columns)
        comparison_task = bool(re.search(r"correlat|相关|回归|regress|association|linear relationship", task, re.I))
        if x_column and y_column and x_column != y_column:
            design = "simple_linear_regression" if re.search(r"regress|回归", design_value + " " + task, re.I) else "correlation"
            group = None  # An x/y design must not be reinterpreted as categorical grouping.
        elif design_value in {"correlation", "pearson", "pearson_correlation"}:
            design, group = "correlation", None
        elif design_value in {"regression", "simple_linear_regression", "linear_regression"}:
            design, group = "simple_linear_regression", None
        else:
            design = "group_comparison"
            if comparison_task:
                limitations.append("任务涉及相关/回归，但未同时提供可解析的 x/y 字段；未把连续变量猜成分组或编造关联结果。")
        if group_value is not None and not group:
            limitations.append(f"指定分组字段 {group_value!r} 不在主表；未冒充该字段，尝试保守识别并在 uncertainty 留痕。")
        if outcome_value is not None and not outcome:
            limitations.append(f"指定结局字段 {outcome_value!r} 不在主表；未冒充该字段，尝试保守识别并在 uncertainty 留痕。")
        if not group:
            mentioned = [c for c in columns if task_mentions_role(task, c, "group")]
            if len(mentioned) == 1:
                group = mentioned[0]
        if not outcome:
            mentioned = [c for c in columns if task_mentions_role(task, c, "outcome")]
            if len(mentioned) == 1:
                outcome = mentioned[0]
        role_origin = {"group": "explicit" if group else None, "outcome": "explicit" if outcome else None}
        if not outcome:
            candidates = [c for c in numeric if c != group]
            task_candidates = [c for c in candidates if column_mentioned_in_task(task, c)]
            if len(candidates) == 1 or task_candidates:
                outcome = task_candidates[0] if task_candidates else candidates[0]
                role_origin["outcome"] = "inferred_from_task_mention" if task_candidates else "inferred_only_numeric"
                uncertainty.append({"type": "outcome_inferred", "column": outcome,
                                    "message": f"结局 {outcome} 为保守推断；须结合任务确认。"})
        if outcome and outcome not in numeric and group is None:
            # Categorical outcome still needs an explicitly/inferably identified group.
            pass
        if not group:
            candidates = []
            for column in columns:
                if column == outcome or column in keys:
                    continue
                nonmissing = raw[column][~raw[column].astype(str).str.strip().str.lower().isin(missing_set)]
                cardinality = nonmissing.nunique()
                if 2 <= cardinality <= 10 and cardinality < max(2, len(nonmissing)):
                    candidates.append(column)
            mentioned = [c for c in candidates if column_mentioned_in_task(task, c)]
            if mentioned or len(candidates) == 1:
                group = mentioned[0] if mentioned else candidates[0]
                role_origin["group"] = "inferred_from_task_mention" if mentioned else "inferred_low_cardinality"
                uncertainty.append({"type": "group_inferred", "column": group,
                                    "message": f"分组 {group} 为低基数/任务提及推断；不是实验设计证明。"})
        alpha = find_setting(case, ["alpha", "significance_level"], 0.05)
        try:
            alpha = float(alpha)
            if not 0 < alpha < 1:
                raise ValueError
        except (TypeError, ValueError):
            limitations.append("alpha 无效，使用默认 0.05。")
            alpha = 0.05

        # Object dtype permits explicit numeric values alongside untouched text in
        # pandas 3.x without coercing the whole table or silently filling zeros.
        cleaned = raw.astype(object).copy()
        original_records = [{c: as_text(row[c]) for c in columns} for _, row in raw.iterrows()]
        raw_hashes = [row_hash(record) for record in original_records]
        row_ids = [f"{selected['table_id']}:row:{i + 1}" for i in range(len(raw))]
        flags: list[set[str]] = [set() for _ in range(len(raw))]
        missing_audit = {c: Counter() for c in columns}

        def add_event(index: int, action: str, before: Any, after: Any, reason: str) -> None:
            flags[index].add(action)
            ledger.append({"row_id": row_ids[index], "source_id": selected["source_id"],
                           "source_table": selected["table"], "source_row": index + 1,
                           "action": action, "before": canonical(before), "after": canonical(after),
                           "reason": reason, "policy": "mark_or_explicit_transform_no_row_deletion"})

        for i in range(len(raw)):
            missing_changes, trim_changes, coercion_changes = {}, {}, {}
            for column in columns:
                original = as_text(raw.iat[i, raw.columns.get_loc(column)])
                stripped = original.strip()
                if stripped.lower() in missing_set:
                    missing_audit[column][original] += 1
                    if original != "":
                        missing_changes[column] = original
                    cleaned.iat[i, cleaned.columns.get_loc(column)] = None
                else:
                    cleaned.iat[i, cleaned.columns.get_loc(column)] = stripped
                    if stripped != original:
                        trim_changes[column] = original
            for column in numeric:
                value = cleaned.iat[i, cleaned.columns.get_loc(column)]
                if value is None:
                    continue
                converted = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
                if pd.isna(converted) or not np.isfinite(float(converted)):
                    coercion_changes[column] = value
                    cleaned.iat[i, cleaned.columns.get_loc(column)] = None
                    prefix = "unparseable" if pd.isna(converted) else "nonfinite"
                    missing_audit[column][f"{prefix}:{value}"] += 1
                else:
                    cleaned.iat[i, cleaned.columns.get_loc(column)] = float(converted)
            if missing_changes:
                add_event(i, "missing_token_normalized", missing_changes, None,
                          "exact configured/standard missing token; set to missing, never zero")
            if trim_changes:
                add_event(i, "outer_whitespace_trimmed", trim_changes,
                          {c: str(raw.iloc[i][c]).strip() for c in trim_changes}, "outer whitespace only")
            if coercion_changes:
                add_event(i, "numeric_coercion_failed", coercion_changes, None,
                          "unparseable or non-finite numeric text set to missing and excluded variable-wise")

        duplicate_groups = 0
        hash_members: dict[str, list[int]] = defaultdict(list)
        for i, digest in enumerate(raw_hashes):
            hash_members[digest].append(i)
        for digest, members in hash_members.items():
            if len(members) > 1:
                duplicate_groups += 1
                for i in members:
                    add_event(i, "exact_duplicate", {"raw_row_hash": digest},
                              {"duplicate_group_size": len(members), "member_source_rows": [j + 1 for j in members]},
                              "complete raw-row duplicate; marked only, retained in analysis absent an explicit deletion policy")
        key_duplicate_groups = 0
        key_missing_rows = 0
        if keys:
            key_members: dict[str, list[int]] = defaultdict(list)
            for i in range(len(raw)):
                key_object = {k: cleaned.iloc[i][k] for k in keys}
                # Missing identifiers do not establish that rows represent one entity.
                if any(value is None or str(value) == "" for value in key_object.values()):
                    key_missing_rows += 1
                    continue
                key = canonical(key_object)
                key_members[key].append(i)
            for key, members in key_members.items():
                if len(members) > 1:
                    key_duplicate_groups += 1
                    for i in members:
                        add_event(i, "key_duplicate", {"keys": keys, "key_value": json.loads(key)},
                                  {"duplicate_group_size": len(members), "member_source_rows": [j + 1 for j in members]},
                                  "key duplicate is not necessarily an exact row duplicate; marked only")
        else:
            uncertainty.append({"type": "key_not_specified", "message": "未明确主键；未猜测键重复，完全重复仍按整行审计。"})
        outlier_meta: dict[str, Any] = {}
        for column in numeric:
            values = finite_values(cleaned, column)
            if len(values) < 4:
                outlier_meta[column] = {"status": "not_assessed", "reason": "fewer than four finite values"}
                continue
            q1, q3 = np.percentile(values, [25, 75])
            iqr = q3 - q1
            lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            members = []
            numeric_values = pd.to_numeric(cleaned[column], errors="coerce")
            for i, value in numeric_values.items():
                if pd.notna(value) and (float(value) < lower or float(value) > upper):
                    members.append(i)
            outlier_meta[column] = {"status": "assessed", "q1": float(q1), "q3": float(q3),
                                    "iqr": float(iqr), "lower_fence": float(lower), "upper_fence": float(upper),
                                    "flagged_n": len(members), "flagged_source_rows": [i + 1 for i in members],
                                    "policy": "IQR flag only; no deletion or winsorization"}
            for i in members:
                add_event(i, "iqr_outlier_flag", {column: float(numeric_values.iloc[i])},
                          {"lower_fence": float(lower), "upper_fence": float(upper)},
                          "1.5*IQR flag; potential measurement issue requires source verification")

        cleaned.insert(0, "_quality_flags", [";".join(sorted(f)) for f in flags])
        cleaned.insert(0, "_raw_row_hash", raw_hashes)
        cleaned.insert(0, "_source_row", list(range(1, len(raw) + 1)))
        cleaned.insert(0, "_source_table", selected["table"])
        cleaned.insert(0, "_source_id", selected["source_id"])
        cleaned.insert(0, "_lineage_row_id", row_ids)
        cleaned_hashes = [clean_row_hash(cleaned.iloc[i].to_dict()) for i in range(len(cleaned))]
        cleaned["_cleaned_row_hash"] = cleaned_hashes
        for event in ledger:
            i = event["source_row"] - 1
            event["original_row_hash"] = raw_hashes[i]
            event["cleaned_row_hash"] = cleaned_hashes[i]
        cleaned.to_csv(output / "cleaned.csv", index=False, na_rep="")
        cleaned_written_this_run = True
        ledger_columns = ["row_id", "source_id", "source_table", "source_row", "action", "before", "after",
                          "reason", "policy", "original_row_hash", "cleaned_row_hash"]
        pd.DataFrame(ledger, columns=ledger_columns).to_csv(output / "change_ledger.csv", index=False)

        missing_summary = {c: {"missing_n": int(sum(missing_audit[c].values())),
                               "observed_tokens": dict(missing_audit[c]),
                               "valid_n_after_numeric_coercion": int(finite_values(cleaned, c).size) if c in numeric else int(cleaned[c].notna().sum())}
                           for c in columns}
        event_counts = Counter(e["action"] for e in ledger)
        cleaning = {
            "status": "ok", "selected_table": selected["table_id"], "rows_in": len(raw), "rows_out": len(cleaned),
            "rows_deleted": 0, "numeric_columns": numeric, "units": units,
            "missing": missing_summary, "missing_policy": "exact tokens only; variable-wise valid n; no zero filling",
            "duplicates": {"exact_duplicate_groups": duplicate_groups,
                           "exact_duplicate_rows": sum(1 for f in flags if "exact_duplicate" in f),
                           "key_duplicate_groups": key_duplicate_groups, "key_columns": keys,
                           "key_missing_rows_excluded_from_key_duplicate_test": key_missing_rows,
                           "policy": "mark only when no explicit deletion policy; exact and key duplicates are distinct"},
            "outliers": outlier_meta,
            "cross_source_consistency": manifest["cross_source_consistency"],
            "cleaned_file": "cleaned.csv", "ledger_file": "change_ledger.csv",
        }
        descriptive = descriptive_statistics(cleaned, numeric, units, missing_tokens, outlier_meta)
        analysis_plan = {"table_id": selected["table_id"], "source_path": selected["source_path"],
                         "group_column": group, "outcome_column": outcome, "role_origin": role_origin,
                          "key_columns": keys, "alpha": alpha, "design": design,
                          "x_column": x_column, "y_column": y_column,
                          "outcome_unit": units.get(outcome, {}).get("unit"),
                          "inference_population": "selected table only; no automatic pooling across sources"}
        hypothesis: dict[str, Any] = {"status": "not_requested", "analysis_plan": analysis_plan}
        effect: dict[str, Any] = {"status": "not_run"}
        ci: dict[str, Any] = {"status": "not_run"}
        interpretation = "已完成谱系审计与描述统计；未识别到可执行的组间比较。"
        if design in {"correlation", "simple_linear_regression"} and x_column and y_column:
            complete = cleaned[[x_column, y_column]].copy()
            complete = complete.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
            x_values = complete[x_column].to_numpy(dtype=float)
            y_values = complete[y_column].to_numpy(dtype=float)
            analysis_plan["complete_pairs_n"] = len(complete)
            analysis_plan["excluded_for_this_test_n"] = int(len(cleaned) - len(complete))
            analysis_plan["x_unit"], analysis_plan["y_unit"] = units.get(x_column, {}).get("unit"), units.get(y_column, {}).get("unit")
            hypothesis = {**(pearson_correlation(x_values, y_values, alpha) if design == "correlation" else simple_linear_regression(x_values, y_values, alpha)),
                          "analysis_plan": analysis_plan}
            if hypothesis.get("status") == "ok":
                if design == "correlation":
                    effect = {"status": "ok", "name": "Pearson r", "value": hypothesis["r"],
                              "ci": hypothesis["confidence_interval"], "confidence_level": 1-alpha,
                              "direction": hypothesis["direction"], "interpretation": "Strength and direction of linear association; r-squared is the shared variance, not a causal effect."}
                    ci = {"status": "ok", "estimand": "population Pearson correlation", "ci": hypothesis["confidence_interval"],
                          "confidence_level": 1-alpha, "method": "Fisher-z", "unit": None}
                    interpretation = (f"{y_column} 与 {x_column} 的 Pearson r={hypothesis['r']:.6g}，"
                                      f"{1-alpha:.0%} Fisher-z CI [{ci['ci'][0]:.6g}, {ci['ci'][1]:.6g}]，"
                                      f"p={hypothesis['p_value']:.6g}；斜率={hypothesis['slope_per_x_unit']:.6g} {analysis_plan['y_unit'] or '单位未说明'}/{analysis_plan['x_unit'] or 'x单位未说明'}。"
                                      "相关描述线性关联，不能证明因果；需检查非线性、极端值、混杂和观测独立性。")
                else:
                    effect = {"status": "ok", "name": "OLS slope with HC3 robust interval", "value": hypothesis["slope"],
                              "ci": hypothesis["slope_ci_hc3"], "ci_conventional": hypothesis["slope_ci"], "confidence_level": 1-alpha,
                              "unit": f"{analysis_plan['y_unit'] or 'y unit unknown'}/{analysis_plan['x_unit'] or 'x unit unknown'}",
                              "r_squared": hypothesis["r_squared"], "interpretation": "Slope is conditional linear association, not a causal intervention effect."}
                    ci = {"status": "ok", "estimand": "OLS slope per one x unit", "ci": hypothesis["slope_ci_hc3"],
                          "ci_conventional": hypothesis["slope_ci"], "confidence_level": 1-alpha, "method": "OLS with HC3 heteroskedasticity-robust covariance"}
                    interpretation = (f"{y_column} 对 {x_column} 的 OLS 斜率={hypothesis['slope']:.6g}，"
                                      f"HC3 {1-alpha:.0%} CI [{ci['ci'][0]:.6g}, {ci['ci'][1]:.6g}]；"
                                      f"截距={hypothesis['intercept']:.6g}，R²={hypothesis['r_squared']:.6g}。"
                                      "斜率解释限于观测 x 范围；HC3 不解决混杂、非线性、自相关或观测不独立，截距在 x=0 无实际意义时不应作物理解释。")
            else:
                ci = {"status": "not_estimable", "reason": hypothesis.get("reason")}
                interpretation = f"相关/回归不可估计：{hypothesis.get('reason')}；未用替代数字填补。"
        elif design in {"correlation", "simple_linear_regression"}:
            hypothesis = {"status": "not_estimable", "analysis_plan": analysis_plan,
                          "reason": "Correlation/regression requested but two distinct numeric x/y fields could not be resolved."}
            ci = {"status": "not_estimable", "reason": hypothesis["reason"]}
            interpretation = "相关/回归任务缺少可解析的两个不同数值字段；未把连续变量猜成组，未伪造关联结果。"
            limitations.append("任务要求相关/回归，但 x/y 字段不完整或无法解析；需人工明确字段后重跑。")
        elif group and outcome:
            subset = cleaned[[group, outcome]].copy()
            group_missing = subset[group].isna() | (subset[group].astype(str) == "")
            if outcome in numeric:
                outcome_values = pd.to_numeric(subset[outcome], errors="coerce")
                usable = ~group_missing & outcome_values.notna()
                subset = subset.loc[usable].copy()
                subset["_outcome_numeric"] = outcome_values.loc[usable]
                subset["_group_label"] = subset[group].map(observed_label)
                labels = sorted(subset["_group_label"].unique().tolist(), key=natural_key)
                requested_order = find_setting(case, ["group_order", "group_level_order"])
                if requested_order is None:
                    reference = find_setting(case, ["reference_group", "control_group", "baseline_group"])
                    comparison = find_setting(case, ["comparison_group", "treatment_group"])
                    if reference is not None and comparison is not None:
                        requested_order = [reference, comparison]
                if requested_order is not None:
                    labels = resolve_levels(requested_order, labels)
                    analysis_plan["direction_source"] = "explicit_group_order_or_reference_comparison"
                else:
                    analysis_plan["direction_source"] = "natural_sort_of_observed_labels"
                    uncertainty.append({"type": "comparison_direction_assumed", "group_order": labels,
                                        "message": "未声明参照/比较组；按观测标签自然排序，差值方向为第一组减第二组，需研究者确认。"})
                groups = [finite_values(subset.loc[subset["_group_label"] == level], "_outcome_numeric") for level in labels]
                analysis_plan["group_order"] = labels
                analysis_plan["analysis_n_by_group"] = {level: len(values) for level, values in zip(labels, groups)}
                analysis_plan["excluded_for_this_test_n"] = int(len(cleaned) - len(subset))
                if len(labels) == 2:
                    test = welch_test(groups[0], groups[1], alpha)
                    hypothesis = {**test, "analysis_plan": analysis_plan,
                                  "diagnostics": group_diagnostics(groups, labels, alpha),
                                  "sensitivity": rank_sensitivity(groups, labels),
                                  "assumption_note": "Welch does not require equal variances; no normality/Levene gate is used. Small samples limit distribution assessment."}
                    effect = {"status": test["status"], "name": "Hedges g", "value": test.get("hedges_g"),
                              "ci": test.get("hedges_g_ci"), "ci_95": test.get("hedges_g_ci_95"), "ci_level": 1-alpha, "direction": f"{labels[0]} minus {labels[1]}",
                              "note": test.get("hedges_g_note")}
                    ci = {"status": test["status"], "estimand": "difference of group means",
                          "difference": test.get("mean_difference"), "ci": test.get("mean_difference_ci"),
                          "confidence_level": 1 - alpha, "method": "Welch-Satterthwaite",
                          "unit": units.get(outcome, {}).get("unit"),
                          "unit_note": "not converted; unit unknown means numerical CI only"}
                    if test.get("status") == "ok":
                        significance = "达到" if test["p_value"] < alpha else "未达到"
                        interpretation = (f"{outcome} 在 {labels[0]} 与 {labels[1]} 间的 Welch 检验{significance}预设 {alpha} 显著性水平；"
                                          f"均值差（{labels[0]}−{labels[1]}）为 {test['mean_difference']:.6g}，"
                                          f"{1-alpha:.0%} CI [{ci['ci'][0]:.6g}, {ci['ci'][1]:.6g}]。"
                                          f"Hedges g={test.get('hedges_g')}。统计显著不等于实际重要；实际意义需领域阈值。"
                                          "该观察性比较本身不证明因果，重复/异常标记仍须源数据核验。")
                    else:
                        interpretation = f"两组检验不可估计：{test.get('reason')}。不以替代数字填补。"
                elif len(labels) >= 3:
                    test = welch_anova(groups, alpha)
                    hypothesis = {**test, "analysis_plan": analysis_plan,
                                  "diagnostics": group_diagnostics(groups, labels, alpha),
                                  "sensitivity": rank_sensitivity(groups, labels),
                                  "assumption_note": "Welch ANOVA is primary to tolerate unequal variances; ordinary ANOVA is sensitivity, not a gate."}
                    effect = test.get("effect_size", {"status": test.get("status")})
                    pairwise = []
                    if test.get("status") == "ok" and test.get("p_value", 1) < alpha:
                        for i in range(len(labels)):
                            for j in range(i + 1, len(labels)):
                                pair = welch_test(groups[i], groups[j], alpha)
                                pairwise.append({"group_1": labels[i], "group_2": labels[j], **pair})
                        holm_adjust(pairwise)
                        hypothesis["posthoc"] = {"method": "pairwise Welch with Holm p-value adjustment",
                                                 "trigger": "Welch omnibus p < alpha", "tests": pairwise}
                        ci = {"status": "multiple_comparisons", "method": "unadjusted pairwise Welch mean-difference CIs",
                              "intervals": [{"group_1": p["group_1"], "group_2": p["group_2"],
                                             "mean_difference": p.get("mean_difference"), "ci": p.get("mean_difference_ci"),
                                             "unit": units.get(outcome, {}).get("unit")} for p in pairwise],
                              "caution": "These intervals are not Holm-adjusted; use adjusted p values for the posthoc family."}
                    else:
                        hypothesis["posthoc"] = {"status": "not_run", "reason": "omnibus did not meet alpha or was not estimable",
                                                 "unadjusted_diagnostics_available": False}
                        ci = {"status": "not_requested", "reason": "Posthoc intervals were not generated because the omnibus did not trigger them.",
                              "descriptive_mean_ci_95": "Available per variable under descriptive.numeric"}
                    interpretation = (f"{outcome} 的 {len(labels)} 组 Welch omnibus p={test.get('p_value')}。"
                                      "效应量以普通 ANOVA 平方和给出 eta²/omega²；若触发事后比较，p 值采用 Holm 校正。"
                                      "统计显著不自动等于实际意义，也不建立因果。")
                else:
                    hypothesis.update({"status": "not_estimable", "reason": "fewer than two observed groups"})
            else:
                hypothesis = {**categorical_test(cleaned, group, outcome, alpha), "analysis_plan": analysis_plan}
                effect = hypothesis.get("effect_size", {"status": hypothesis.get("status")})
                ci = {"status": "not_provided", "reason": "No categorical-effect CI is fabricated; see contingency table and uncertainty."}
                interpretation = "分类结局已按列联表分析；期望频数低时优先查看 Fisher 敏感性结果，关联不表示因果。"
                if hypothesis.get("approximation_status") == "unreliable":
                    interpretation += " 当前卡方近似不可靠，不能依赖其 p 值；需预先声明合并规则或精确/置换方法。"
        elif re.search(r"compare|between|difference|t[- ]?test|anova|hypothesis|significan|组间|比较|差异|检验", task, re.I):
            hypothesis = {"status": "not_estimable", "analysis_plan": analysis_plan,
                          "reason": "Task requests comparison but group/outcome could not be resolved safely."}
            limitations.append("任务要求比较，但分组或结局字段无法安全确定；仅交付描述统计。")
        degraded = False
        high_missing = [c for c in [outcome, x_column, y_column] if c and cleaning["missing"][c]["missing_n"] / max(1, len(cleaned)) > .20]
        for column in high_missing:
            uncertainty.append({"type": "high_missing_fraction", "column": column,
                                "missing_fraction": cleaning["missing"][column]["missing_n"]/len(cleaned),
                                "message": f"{column} 缺失超过20%；完整案例分析可能选择偏差，需评估缺失机制。"})
            degraded = True
        if group and outcome and outcome in numeric and "groups" in locals():
            if any(len(values) < 5 for values in groups):
                uncertainty.append({"type": "small_group", "message": "至少一组有效 n<5；估计与 p 值高度不确定，不据此作强结论。"})
                degraded = True
            sensitivity = hypothesis.get("sensitivity", {})
            if hypothesis.get("status") == "ok" and sensitivity.get("status") == "ok":
                main_significant = hypothesis["p_value"] < alpha
                rank_significant = sensitivity["p_value"] < alpha
                if main_significant != rank_significant:
                    interpretation += (" 注意：预先固定的 Welch 均值检验与秩分布敏感性结论不一致；"
                                       "这反映估计目标、极端值和分布形状的差异，不是择优更换检验的理由。"
                                       "应同时报告两种目标，并优先核验原始异常、重复和测量流程。")
            normality = hypothesis.get("diagnostics", {}).get("normality", {}).get("groups", [])
            if any(item.get("status") == "assessed" and item.get("p_value", 1) < alpha for item in normality):
                interpretation += " 至少一组 Shapiro–Wilk p<alpha，提示分布偏离正态；Welch 均值推断需结合样本量、极端值和不同目标敏感性谨慎解读，不能仅凭诊断 p 值切换方法。"
        if hypothesis.get("approximation_status") == "unreliable":
            degraded = True
        if hypothesis.get("exact_fit_zero_residual_variance"):
            uncertainty.append({"type": "zero_residual_variance", "message": "回归残差方差为零，区间退化为点；需核对数据是否被复制、圆整或存在完全确定性关系，不能把零宽度区间当作无限精度。"})
            degraded = True
        make_plot(cleaned, numeric, group, outcome, units, output / "distribution.svg", synthetic, args.seed,
                  design, x_column, y_column)
        manifest["selected_table"] = selected["table_id"]
        manifest["analysis_plan"] = analysis_plan
        dump_json(output / "source_manifest.json", manifest)
        sources_result = [{k: v for k, v in source.items() if k != "tables"} | {"tables": source["tables"]}
                          for source in manifest["sources"]]
        event_count_dict = dict(sorted(event_counts.items()))
        degraded = degraded or (bool(missing_declared) or any(s.get("parse_status") == "failed" for s in manifest["sources"]) or
                    hypothesis.get("status") == "not_estimable" or
                    any(x.startswith("任务要求比较") for x in limitations))
        result.update({
            "status": "partial" if degraded else "completed",
            "run_status": "ok", "cleaning": cleaning, "descriptive": descriptive,
            "hypothesis_test": hypothesis, "effect_size": effect, "confidence_interval": ci,
            "analysis_plan": analysis_plan,
            "interpretation": interpretation,
            "limitations": limitations + ["IQR 标记不是测量错误判定；重复行在无明确删除政策时仍参与统计，解释时需考虑独立性。",
                                           "横断面组间关联不提供因果识别；缺失机制与实际意义阈值需领域确认。"],
            "sources": sources_result,
            "uncertainty": uncertainty,
            "change_records": {"event_counts": event_count_dict, "events_total": len(ledger),
                               "changed_or_flagged_rows": len({e['row_id'] for e in ledger}),
                               "ledger_file": "change_ledger.csv", "cleaned_file": "cleaned.csv",
                               "row_policy": "one ledger record per row/action; all source rows retained",
                               "events_preview": ledger[:50]},
            "lineage_summary": {"raw_snapshot_directory": "source_snapshots", "source_manifest": "source_manifest.json",
                                "selected_table": selected["table_id"], "input_rows": len(raw), "output_rows": len(cleaned),
                                "sha256_verified_at_snapshot": all(s["sha256"] == s["snapshot_sha256"] for s in manifest["sources"])},
            "artifacts": {"result": "result.json", "report": "report.md", "cleaned": "cleaned.csv",
                          "ledger": "change_ledger.csv", "manifest": "source_manifest.json", "plot": "distribution.svg"},
            "run": {"pipeline_version": PIPELINE_VERSION, "started_at": started, "finished_at": utc_now(),
                    "command": command, "seed": args.seed, "software": manifest["software"]},
        })
        if synthetic:
            result["example_notice"] = "合成示例，仅用于演示；不是正式案例答案。"
        apply_output_contract(result, fields)
        contract_placeholders = [
            field for field in fields
            if isinstance(result.get(field), dict) and result[field].get("status") == "not_applicable"
        ]
        if contract_placeholders:
            result["status"] = "partial"
            result["limitations"].append(
                "output_contract 字段 " + ", ".join(contract_placeholders) +
                " 无已识别分析映射，仅以 not_applicable 保留；未伪造内容，最终状态降为 partial。"
            )
        dump_json(output / "result.json", result)
        (output / "report.md").write_text(build_report(result, synthetic), encoding="utf-8")
        return 0
    except Exception as exc:
        limitations.append(f"运行未完成：{type(exc).__name__}: {exc}")
        result.update({"status": "partial" if cleaned_written_this_run else "failed",
                       "run_status": "failed", "limitations": limitations, "uncertainty": uncertainty,
                       "sources": manifest["sources"], "change_records": {"events_total": len(ledger)},
                       "interpretation": "分析未完成；请依据 source_manifest、错误和已保存的部分产物定位，不将空字段解释为无差异。",
                       "run": {"pipeline_version": PIPELINE_VERSION, "started_at": started, "finished_at": utc_now(),
                               "command": command, "seed": args.seed, "software": manifest["software"]}})
        apply_output_contract(result, fields)
        dump_json(output / "source_manifest.json", manifest)
        dump_json(output / "result.json", result)
        (output / "report.md").write_text(build_report(result, False), encoding="utf-8")
        print(f"lineage_pipeline: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


def shlex_quote(text: str) -> str:
    # Local equivalent keeps the run command explicit without another import in docs.
    return "'" + text.replace("'", "'\"'\"'") + "'"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="/input/case.json or equivalent")
    parser.add_argument("--task", help="/input/task.md; defaults beside case.json")
    parser.add_argument("--input-root", help="directory-discovery root; defaults to case directory")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--max-rows", type=int, default=250000)
    parser.add_argument("--max-cells", type=int, default=5000000)
    args = parser.parse_args()
    if args.max_rows < 1 or args.max_cells < 1:
        parser.error("row and cell budgets must be positive")
    return run_pipeline(args)


if __name__ == "__main__":
    raise SystemExit(main())
