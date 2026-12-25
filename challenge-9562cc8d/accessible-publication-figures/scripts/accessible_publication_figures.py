#!/usr/bin/env python3
"""Reproducible, accessible publication figures with renderer/export preflight.

Only Python's standard library, numpy, and matplotlib are used.  The program
never edits source data.  It writes a partial result before analysis and uses a
non-zero exit status for unavailable data or failed hard preflight checks.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import struct
import sys
import traceback
import warnings
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import ticker
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.font_manager import FontProperties

VERSION = "1.0.0"
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "missing", "?", "-", "--"}
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#F0E442"]
SHAPES = ["o", "s", "^", "D", "v", "P", "X", "h"]
STYLE = {
    "format_version": "1.0",
    "physical_width_mm": 89.0,
    "minimum_font_size_pt": 6.5,
    "default_font_size_pt": 7.2,
    "minimum_line_width_pt": 0.6,
    "axis_line_width_pt": 0.7,
    "panel_spacing": {"w_pad_mm": 3.0, "h_pad_mm": 4.0, "outer_pad_mm": 2.0},
    "export": {"png_dpi": 300, "pdf_fonttype": 42, "svg_fonttype": "none"},
    "categorical_palette": PALETTE,
    "categorical_shapes": SHAPES,
    "figure_text_policy": "Stable ASCII variable and group codes; captions.md contains the mapping.",
    "heatmap": {"scale": [-1.0, 1.0], "maximum_variables_per_tile": 6},
    "accessibility_thresholds": {
        "text_contrast_minimum": 4.5,
        "reported_colour_distance_euclidean_srgb": 0.15,
        "reported_grayscale_distance": 0.10,
        "note": "Colour distances are diagnostics, not a claim of universal separability."
    }
}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def json_default(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value).__name__)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False, default=json_default) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_name(text: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(text)).strip("._")
    return value[:70] or "item"


def is_missing(value) -> bool:
    return value is None or str(value).strip().lower() in MISSING_TOKENS


def as_float(value):
    if is_missing(value):
        return np.nan
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(float(value)) else np.nan
    text = str(value).strip()
    # Remove commas only when they are unambiguous thousands separators.
    if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
        text = text.replace(",", "")
    try:
        number = float(text)
        return number if math.isfinite(number) else np.nan
    except (ValueError, TypeError):
        return np.nan


def contract_placeholder(value):
    if isinstance(value, dict):
        return {k: contract_placeholder(v) for k, v in value.items()}
    if isinstance(value, list):
        return [contract_placeholder(v) for v in value]
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return None
    return value if isinstance(value, str) else None


def initial_result(case: dict) -> dict:
    contract = case.get("output_contract", {})
    result = {
        "case_id": case.get("case_id", case.get("id")),
        "status": "partial",
        "lifecycle": "startup_partial",
        "skill": "accessible-publication-figures",
        "skill_version": VERSION,
        "started_at": utc_now(),
        "output_contract": contract,
        "sources": [],
        "summary": "",
        "figures": [],
        "statistics": None,
        "cleaning": None,
        "cleaning_report": None,
        "uncertainty": [],
        "captions": None,
        "run_manifest": None,
        "change_records": [],
        "uncertainties": ["Run has not completed; this is an honest startup partial result."],
        "errors": [],
        "preflight": {"status": "not_run"},
    }
    # Preserve every requested field without assuming whether the contract is a
    # list, a mapping, a JSON-schema-like object, or a nested combination.
    requested = []
    def demand(key, value=None):
        if not isinstance(key, str) or not key:
            return
        requested.append(key)
        if key not in result:
            result[key] = contract_placeholder(value)
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                demand(item)
            elif isinstance(item, dict):
                identifiers = [v for k, v in item.items() if k in {"name", "key", "field", "path"} and isinstance(v, str)]
                if identifiers:
                    for value in identifiers:
                        demand(value, item)
                else:
                    for k, v in item.items():
                        demand(k, v)
    elif isinstance(contract, dict):
        for key, value in contract.items():
            if key == "properties" and isinstance(value, dict):
                for subkey, subvalue in value.items():
                    demand(subkey, subvalue)
            elif key == "required" and isinstance(value, list):
                for subkey in value:
                    if isinstance(subkey, str):
                        demand(subkey)
            elif key in {"fields", "outputs", "artifacts"} and isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        demand(item)
                    elif isinstance(item, dict):
                        name = item.get("name", item.get("key", item.get("field")))
                        if isinstance(name, str):
                            demand(name, item)
            else:
                demand(key, value)
    result["contract_requested_fields"] = sorted(set(requested))
    return result


def discover_files(input_dir: Path):
    allowed = {".csv", ".tsv", ".json", ".sqlite", ".sqlite3", ".db"}
    found = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {"__pycache__", "work", "output"})
        for name in sorted(files):
            path = Path(root) / name
            if path.suffix.lower() in allowed and path.is_file():
                found.append(path)
    return found


def records_from_json(path: Path):
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    candidates = []
    if isinstance(obj, list) and (not obj or isinstance(obj[0], dict)):
        candidates.append(obj)
    if isinstance(obj, dict):
        for key in ("records", "rows", "data", "observations", "table"):
            value = obj.get(key)
            if isinstance(value, list) and (not value or isinstance(value[0], dict)):
                candidates.append(value)
        for value in obj.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                candidates.append(value)
    return max(candidates, key=len) if candidates else None


def read_table(path: Path):
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            sample = handle.read(8192)
            handle.seek(0)
            if suffix == ".tsv":
                dialect = csv.excel_tab
            else:
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                except csv.Error:
                    dialect = csv.excel
            reader = csv.DictReader(handle, dialect=dialect)
            rows = [dict(row) for row in reader]
            return rows, list(reader.fieldnames or []), {"format": suffix[1:], "delimiter": getattr(dialect, "delimiter", ",")}
    if suffix == ".json":
        rows = records_from_json(path)
        if rows is None:
            raise ValueError("JSON does not contain a list of row objects")
        columns = list(dict.fromkeys(str(k) for row in rows for k in row.keys()))
        return rows, columns, {"format": "json"}
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        uri = path.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        try:
            names = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            candidates = []
            for name in names:
                escaped = name.replace('"', '""')
                cursor = connection.execute('SELECT * FROM "' + escaped + '"')
                columns = [d[0] for d in cursor.description or []]
                rows = [dict(zip(columns, values)) for values in cursor.fetchall()]
                numericish = 0
                for column in columns:
                    values = [as_float(row.get(column)) for row in rows[:100]]
                    nonempty = [v for v in values if np.isfinite(v)]
                    if nonempty:
                        numericish += 1
                candidates.append((len(rows) * max(1, numericish), len(rows), name, rows, columns))
            if not candidates:
                raise ValueError("SQLite database has no user tables")
            _, _, name, rows, columns = max(candidates, key=lambda x: (x[0], x[1]))
            return rows, columns, {"format": "sqlite", "table": name, "available_tables": names, "opened_read_only": True}
        finally:
            connection.close()
    raise ValueError("Unsupported table format: " + suffix)


def choose_primary_source(files, case_path: Path):
    candidates = []
    failures = []
    for path in files:
        try:
            if path.resolve() == case_path.resolve():
                continue
            rows, columns, metadata = read_table(path)
            if not rows or not columns:
                failures.append({"path": str(path), "error": "No rows or columns"})
                continue
            numeric_count = 0
            for col in columns:
                raw = [row.get(col) for row in rows[:200] if not is_missing(row.get(col))]
                if raw and sum(np.isfinite(as_float(v)) for v in raw) / len(raw) >= 0.8:
                    numeric_count += 1
            score = len(rows) * (numeric_count + 1)
            candidates.append({"path": path, "rows": rows, "columns": columns, "metadata": metadata, "score": score})
        except Exception as exc:
            failures.append({"path": str(path), "error": str(exc)})
    if not candidates:
        return None, failures
    candidates.sort(key=lambda c: (c["score"], len(c["rows"])), reverse=True)
    selected = candidates[0]
    selected["other_readable_tables"] = [{"path": str(c["path"]), "rows": len(c["rows"]), "columns": c["columns"]} for c in candidates[1:]]
    return selected, failures


def infer_numeric(rows, columns):
    numeric, conversions = [], {}
    n = len(rows)
    for col in columns:
        raw_nonmissing = [row.get(col) for row in rows if not is_missing(row.get(col))]
        parsed = [as_float(row.get(col)) for row in rows]
        valid = sum(np.isfinite(v) for v in parsed)
        ratio = valid / len(raw_nonmissing) if raw_nonmissing else 0.0
        coverage = valid / n if n else 0.0
        if raw_nonmissing and ratio >= 0.9 and valid >= 3:
            numeric.append(col)
        conversions[col] = {
            "inferred_storage": "numeric" if col in numeric else "categorical_or_text",
            "nonmissing_raw": len(raw_nonmissing),
            "valid_numeric": valid,
            "numeric_parse_ratio_among_nonmissing": ratio,
            "numeric_row_coverage": coverage,
            "parse_failures": [i + 1 for i, row in enumerate(rows) if not is_missing(row.get(col)) and not np.isfinite(parsed[i])][:100]
        }
    return numeric, conversions


def column_mentioned(task: str, column: str) -> bool:
    return bool(column) and column.casefold() in task.casefold()


def infer_group(rows, columns, numeric, task):
    n = len(rows)
    candidates = []
    semantic = re.compile(r"(^|_)(class|group|species|category|condition|treatment|label|cohort|arm|type|grade|batch)(_|$)", re.I)
    explicit_patterns = []
    for col in columns:
        escaped = re.escape(col)
        if re.search(r"(?:按|根据|以)\s*[`'\"“]?" + escaped + r"[`'\"”]?\s*(?:分组|分类)", task, re.I) or re.search(r"group\s*(?:by|ed\s+by)\s*[`'\"]?" + escaped, task, re.I):
            explicit_patterns.append(col)
    for col in columns:
        values = [str(row.get(col)).strip() for row in rows if not is_missing(row.get(col))]
        unique = sorted(set(values))
        k = len(unique)
        if k < 2 or k > min(12, max(2, n // 2)):
            continue
        is_low_card_numeric = col in numeric and k <= 12
        if col in numeric and not is_low_card_numeric:
            continue
        score = 0.0
        if col in explicit_patterns:
            score += 100
        if column_mentioned(task, col):
            score += 30
        if semantic.search(col):
            score += 20
        if col not in numeric:
            score += 8
        if 2 <= k <= 8:
            score += 4
        score -= max(0, k - 8) * 2
        candidates.append((score, -k, col, unique))
    if not candidates:
        return None, [], "No categorical column with 2–12 levels was defensible; grouped panels are omitted."
    candidates.sort(reverse=True)
    score, _, group, levels = candidates[0]
    diagnostics = [{"column": c[2], "score": c[0], "levels": c[3]} for c in candidates]
    if score < 4:
        return None, diagnostics, "No defensible grouping column; grouped panels are omitted."
    return group, diagnostics, None


def explicit_unit_from_column(column):
    """Read explicit unit notation; never infer units from domain labels."""
    for content in re.findall(r"[\(（\[【]([^\)）\]】]+)[\)）\]】]", column):
        content = content.strip()
        mixture = re.fullmatch(r"(kg|g|mg)\s+in\s+a\s+(?:m\^3|m3)\s+mixture", content, re.I)
        if mixture:
            return mixture.group(1) + "/m^3"
        candidate = content.split(",", 1)[0].strip()
        if re.fullmatch(r"(?:MPa|kPa|Pa|kg|mg|ng|µg|ug|g|mm|cm|km|m|mL|ml|L|day|days|year|years|h|min|s|%|°C)(?:\s*/\s*(?:MPa|kPa|Pa|kg|mg|ng|µg|ug|g|mm|cm|km|m|mL|ml|L|day|days|year|years|h|min|s))?", candidate, re.I):
            return candidate
    suffix = re.search(r"(?:^|_)(mm|cm|km|mg|kg|ng|ug|µg|mL|ml|MPa|kPa|Pa|day|days|year|years|%|mg_L|ug_L|ng_mL)$", column, re.I)
    return suffix.group(1).replace("_", "/") if suffix else None


def extract_units(case, task, columns):
    units = {col: None for col in columns}
    def visit(obj):
        if isinstance(obj, dict):
            name = obj.get("name", obj.get("column", obj.get("field", obj.get("id"))))
            unit = obj.get("unit", obj.get("units"))
            if isinstance(name, str) and name in units and isinstance(unit, str):
                units[name] = unit
            for key, value in obj.items():
                if key in units and isinstance(value, dict):
                    unit2 = value.get("unit", value.get("units"))
                    if isinstance(unit2, str):
                        units[key] = unit2
                visit(value)
        elif isinstance(obj, list):
            for value in obj:
                visit(value)
    visit(case)
    for col in columns:
        if units[col]:
            continue
        match = re.search(re.escape(col) + r"[^\n。；;]{0,100}?[（(]([^()（）\n]{1,40})[）)]", task, re.I)
        if match and re.search(r"(?:unit|单位|[A-Za-z/%°0-9^-])", match.group(1), re.I):
            units[col] = match.group(1).strip()
        if not units[col]:
            units[col] = explicit_unit_from_column(col)
    return units


def sample_sd(values):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    return float(np.std(a, ddof=1)) if len(a) > 1 else None


def skewness(values):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    n = len(a)
    if n < 3:
        return None
    sd = np.std(a, ddof=1)
    if sd == 0:
        return 0.0
    g1 = float(np.mean(((a - np.mean(a)) / np.std(a, ddof=0)) ** 3))
    return float(math.sqrt(n * (n - 1)) / (n - 2) * g1)


def describe(values):
    a = np.asarray(values, dtype=float)
    finite = a[np.isfinite(a)]
    n = len(finite)
    result = {"n": n, "missing": int(len(a) - n)}
    if not n:
        result.update({k: None for k in ["mean", "sd", "sem", "min", "q1", "median", "q3", "max", "skewness"]})
        return result
    sd = sample_sd(finite)
    result.update({
        "mean": float(np.mean(finite)), "sd": sd,
        "sem": float(sd / math.sqrt(n)) if sd is not None else None,
        "min": float(np.min(finite)), "q1": float(np.percentile(finite, 25)),
        "median": float(np.percentile(finite, 50)), "q3": float(np.percentile(finite, 75)),
        "max": float(np.max(finite)), "skewness": skewness(finite)
    })
    return result


def categorical_frequencies(rows, columns, continuous):
    frequencies = {}
    for col in columns:
        if col in continuous:
            continue
        counts = Counter("<missing>" if is_missing(row.get(col)) else str(row.get(col)) for row in rows)
        frequencies[col] = [{"value": value, "count": count,
                             "proportion": count / len(rows) if rows else None}
                            for value, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]
    return frequencies


def pearson_with_n(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    mask = np.isfinite(x) & np.isfinite(y)
    n = int(mask.sum())
    if n < 3 or np.std(x[mask]) == 0 or np.std(y[mask]) == 0:
        return None, n
    return float(np.corrcoef(x[mask], y[mask])[0, 1]), n


def select_scatter(numeric, group, task, values):
    if len(numeric) < 2:
        return None
    target_words = re.compile(r"(target|response|outcome|dependent|strength|yield|score|结果|响应|目标|强度|产量)", re.I)
    mentioned = [c for c in numeric if column_mentioned(task, c)]
    targets = [c for c in mentioned if target_words.search(c)] + [c for c in numeric if target_words.search(c)]
    target = targets[0] if targets else None
    if target:
        predictors = [c for c in numeric if c != target]
        predictors.sort(key=lambda c: (c in mentioned, abs(pearson_with_n(values[c], values[target])[0] or 0)), reverse=True)
        return predictors[0], target
    correlations = []
    for i, x in enumerate(numeric):
        for y in numeric[i + 1:]:
            r, n = pearson_with_n(values[x], values[y])
            if r is not None:
                score = abs(r) + (0.35 if x in mentioned else 0) + (0.35 if y in mentioned else 0)
                correlations.append((score, x, y, r, n))
    if not correlations:
        return None
    correlations.sort(reverse=True)
    return correlations[0][1], correlations[0][2]


def linear_rgb(rgb):
    a = np.asarray(rgb, dtype=float)
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def gamma_rgb(linear):
    a = np.clip(linear, 0, 1)
    return np.where(a <= 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055)


def luminance(hex_colour):
    rgb = linear_rgb(to_rgb(hex_colour))
    return float(np.dot(rgb, [0.2126, 0.7152, 0.0722]))


def contrast(a, b="#FFFFFF"):
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def simulate_cvd(hex_colour, kind):
    matrices = {
        "protanopia": np.array([[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]]),
        "deuteranopia": np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]])
    }
    transformed = matrices[kind].dot(linear_rgb(to_rgb(hex_colour)))
    return np.clip(gamma_rgb(transformed), 0, 1)


def colour_distance(a, b, transform):
    return float(np.linalg.norm(np.asarray(transform(a)) - np.asarray(transform(b))))


def accessibility_audit(group_count, redundant_encoding, figure_records=None):
    colours = PALETTE[:max(1, group_count)]
    pairs = []
    for i, a in enumerate(colours):
        for j in range(i + 1, len(colours)):
            b = colours[j]
            pairs.append({
                "colours": [a, b],
                "relative_luminance": [luminance(a), luminance(b)],
                "contrast_ratio": contrast(a, b),
                "grayscale_distance": colour_distance(a, b, lambda c: np.repeat(luminance(c), 3)),
                "protanopia_distance": colour_distance(a, b, lambda c: simulate_cvd(c, "protanopia")),
                "deuteranopia_distance": colour_distance(a, b, lambda c: simulate_cvd(c, "deuteranopia")),
            })
    low = [p for p in pairs if min(p["grayscale_distance"], p["protanopia_distance"], p["deuteranopia_distance"]) < 0.10]
    text_contrast = contrast("#000000", "#FFFFFF")
    annotations = []
    for record in figure_records or []:
        for item in record.get("annotation_contrasts", []):
            annotations.append({"figure_id": record["id"], **item})
    minimum_annotation = min((item["selected_contrast"] for item in annotations), default=None)
    annotation_pass = minimum_annotation is None or minimum_annotation >= 4.5
    return {
        "status": "pass" if text_contrast >= 4.5 and annotation_pass and (group_count <= 1 or redundant_encoding) else "fail",
        "hard_checks": {"black_text_on_white_contrast": text_contrast, "minimum": 4.5, "minimum_heatmap_annotation_contrast": minimum_annotation, "heatmap_annotation_contrast_pass": annotation_pass, "redundant_shape_or_linetype_for_multiple_groups": redundant_encoding if group_count > 1 else None},
        "palette": colours,
        "pairwise": pairs,
        "heatmap_annotation_contrasts": annotations,
        "low_distance_pair_count": len(low),
        "warnings": (["Some palette pairs have small distance in at least one simulation; shapes are required and the caption must not claim colour-only separability."] if low else []) + ["Simulations and grayscale distances are screening diagnostics, not a guarantee for every display, observer, or reproduction condition."],
        "methods": {"relative_luminance": "WCAG sRGB linearization and Rec. 709 coefficients", "contrast": "(Llighter+0.05)/(Ldarker+0.05)", "grayscale": "Relative luminance replicated to RGB; Euclidean sRGB distance", "cvd": "Full-severity linear-sRGB protanopia/deuteranopia simulation matrices; clipped and gamma encoded", "distance_range": "Euclidean RGB distance; 0 is identical and sqrt(3) is maximal"}
    }


def text_items(fig):
    items = []
    seen = set()
    def add(text, owner, kind):
        if id(text) in seen or text is None or not text.get_visible() or not str(text.get_text()).strip():
            return
        seen.add(id(text))
        items.append((text, owner, kind))
    for text in fig.texts:
        add(text, None, "figure_text")
    for legend in fig.legends:
        for text in legend.get_texts():
            add(text, None, "legend")
    for ax in fig.axes:
        for text in ax.texts:
            add(text, ax, "annotation")
        for text, kind in [(ax.title, "title"), (ax.xaxis.label, "xlabel"), (ax.yaxis.label, "ylabel"), (ax.xaxis.get_offset_text(), "offset"), (ax.yaxis.get_offset_text(), "offset")]:
            add(text, ax, kind)
        # get_window_extent also returns extents for ticks outside the current
        # view interval although Matplotlib does not draw them.  Audit only
        # ticks whose data locations are actually within the rendered view.
        for kind, labels, locations, limits in [
            ("xtick", ax.get_xticklabels(), ax.get_xticks(), ax.get_xlim()),
            ("ytick", ax.get_yticklabels(), ax.get_yticks(), ax.get_ylim()),
        ]:
            low, high = min(limits), max(limits)
            for location, text in zip(locations, labels):
                if np.isfinite(location) and low - 1e-12 <= location <= high + 1e-12:
                    add(text, ax, kind)
        legend = ax.get_legend()
        if legend:
            for text in legend.get_texts():
                add(text, ax, "legend")
    return items


def intersection(a, b):
    return max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0)) * max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))


def inspect_layout(fig, figure_id):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    width, height = fig.canvas.get_width_height()
    issues = []
    bboxes = {}
    items = text_items(fig)
    for text, ax, kind in items:
        try:
            box = text.get_window_extent(renderer=renderer)
        except Exception as exc:
            issues.append({"type": "renderer_error", "text": text.get_text(), "detail": str(exc)})
            continue
        bboxes[id(text)] = box
        if not all(np.isfinite([box.x0, box.x1, box.y0, box.y1])):
            issues.append({"type": "invalid_extent", "text": text.get_text(), "kind": kind})
            continue
        if box.x0 < -0.75 or box.y0 < -0.75 or box.x1 > width + 0.75 or box.y1 > height + 0.75:
            issues.append({"type": "canvas_out_of_bounds", "text": text.get_text(), "kind": kind, "extent_px": [box.x0, box.y0, box.x1, box.y1], "canvas_px": [width, height]})
        # Axis labels and tick labels normally live outside the axes patch;
        # their real clipping risk is the canvas, checked above.  For data
        # annotations, also honour an explicitly enabled axes clip rectangle.
        if ax is not None and kind == "annotation" and text.get_clip_on():
            ab = ax.bbox
            if box.x0 < ab.x0 - 0.75 or box.x1 > ab.x1 + 0.75 or box.y0 < ab.y0 - 0.75 or box.y1 > ab.y1 + 0.75:
                issues.append({"type": "clipped_text", "text": text.get_text(), "kind": kind})
    for ax in fig.axes:
        for kind in ("xtick", "ytick"):
            valid = [t for t, owner, item_kind in items if owner is ax and item_kind == kind and id(t) in bboxes]
            for i, first in enumerate(valid):
                for second in valid[i + 1:]:
                    area = intersection(bboxes[id(first)], bboxes[id(second)])
                    if area > 1.0:
                        issues.append({"type": "same_axis_tick_overlap", "axis": kind, "texts": [first.get_text(), second.get_text()], "intersection_px2": area})
    return {"figure_id": figure_id, "status": "pass" if not issues else "fail", "canvas_px": [width, height], "text_extents_checked": len(bboxes), "issues": issues}


def repair_layout(fig, before):
    actions = []
    if any(i["type"] == "canvas_out_of_bounds" and i.get("kind") == "xlabel" for i in before["issues"]):
        for ax in fig.axes:
            label = ax.xaxis.label.get_text()
            if label.startswith("Group (") and len(label) > 24:
                ax.xaxis.label.set_text("Group")
        actions.append("Shortened the repeated long group xlabel to 'Group'; the box/SD definition remains in the figure heading and captions.")
    if any(i["type"] == "same_axis_tick_overlap" and i.get("axis") == "xtick" for i in before["issues"]):
        for ax in fig.axes:
            labels = [t for t in ax.get_xticklabels() if t.get_visible() and str(t.get_text()).strip()]
            for text in labels:
                text.set_rotation(30)
                text.set_ha("right")
                text.set_rotation_mode("anchor")
        actions.append("Rotated nonempty x tick labels to 30 degrees without reducing font size.")
    if any(i["type"] == "same_axis_tick_overlap" and i.get("axis") == "ytick" for i in before["issues"]):
        for ax in fig.axes:
            if not isinstance(ax.yaxis.get_major_locator(), ticker.FixedLocator):
                ax.yaxis.set_major_locator(ticker.MaxNLocator(nbins=4))
        actions.append("Reduced continuous y tick locator density to at most four bins; categorical locators were preserved.")
    try:
        if fig.legends:
            # Tight layout does not honor constrained-layout outside legends.
            width_mm, height_mm = fig.get_size_inches() * 25.4
            rect = (2 / width_mm, 2 / height_mm, 1 - 4 / width_mm, 1 - 4 / height_mm)
            fig.set_layout_engine("constrained", w_pad=3 / 25.4, h_pad=4 / 25.4, wspace=0.02, hspace=0.02, rect=rect)
            actions.append("Recomputed constrained geometry while preserving the outside figure legend and fixed physical canvas size.")
        else:
            fig.set_layout_engine("tight", pad=0.45, w_pad=0.65, h_pad=0.65)
            actions.append("Recomputed subplot geometry with tight layout and fixed physical canvas size.")
    except Exception as exc:
        actions.append("Layout engine adjustment unavailable: " + str(exc))
    return actions


def balanced_chunks(items, maximum):
    if len(items) <= maximum:
        return [items]
    blocks = int(math.ceil(len(items) / maximum))
    base, remainder = divmod(len(items), blocks)
    output, start = [], 0
    for i in range(blocks):
        size = base + (1 if i < remainder else 0)
        output.append(items[start:start + size])
        start += size
    return output


def axis_label(code, unit=None, log_scale=False):
    label = code
    if unit and all(ord(c) < 128 for c in unit):
        label += " (" + unit + ")"
    if log_scale:
        label += " [log10 scale]"
    return label


def set_plot_style(width_mm):
    matplotlib.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": STYLE["default_font_size_pt"],
        "axes.titlesize": 7.5, "axes.labelsize": 7.2, "xtick.labelsize": 6.5,
        "ytick.labelsize": 6.5, "legend.fontsize": 6.5,
        "axes.linewidth": 0.7, "lines.linewidth": 0.8, "xtick.major.width": 0.7,
        "ytick.major.width": 0.7, "pdf.fonttype": 42, "ps.fonttype": 42,
        "svg.fonttype": "none", "savefig.dpi": 300, "figure.dpi": 120,
        "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
        "axes.grid": True, "grid.alpha": 0.22, "grid.linewidth": 0.6,
    })
    STYLE["physical_width_mm"] = float(width_mm)


def new_figure(width_mm, height_mm):
    fig = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4))
    rect = (2 / width_mm, 2 / height_mm, 1 - 4 / width_mm, 1 - 4 / height_mm)
    fig.set_layout_engine("constrained", w_pad=3 / 25.4, h_pad=4 / 25.4, wspace=0.02, hspace=0.02, rect=rect)
    return fig


def log_decision(values):
    a = np.asarray(values, float)
    a = a[np.isfinite(a)]
    skew = skewness(a)
    decision = bool(len(a) >= 8 and np.min(a) > 0 and skew is not None and skew > 1.0 and np.max(a) / np.min(a) > 2.0)
    return decision, {"applied": decision, "criterion": "n>=8, all finite values positive, adjusted Fisher-Pearson skewness>1, max/min>2", "skewness": skew, "all_positive": bool(len(a) and np.min(a) > 0), "max_over_min": float(np.max(a) / np.min(a)) if len(a) and np.min(a) > 0 else None}


def export_figure(fig, base: Path):
    fig.savefig(base.with_suffix(".png"), dpi=300, facecolor="white")
    fig.savefig(base.with_suffix(".pdf"), facecolor="white")
    fig.savefig(base.with_suffix(".svg"), facecolor="white")


def png_pHYs(path: Path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return {"valid_png_signature": False}
    offset, result = 8, {"valid_png_signature": True, "pHYs_found": False}
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:offset + 8 + length]
        if kind == b"IHDR":
            result["pixel_width"], result["pixel_height"] = struct.unpack(">II", payload[:8])
        if kind == b"pHYs" and len(payload) == 9:
            x, y, unit = struct.unpack(">IIB", payload)
            result.update({"pHYs_found": True, "pixels_per_unit_x": x, "pixels_per_unit_y": y, "unit": unit, "dpi_x": x * 0.0254 if unit == 1 else None, "dpi_y": y * 0.0254 if unit == 1 else None})
        offset += length + 12
        if kind == b"IEND":
            break
    return result


def audit_export(base: Path, width_mm: float):
    png = base.with_suffix(".png")
    pdf = base.with_suffix(".pdf")
    svg = base.with_suffix(".svg")
    result = {"figure_stem": base.name, "expected_width_mm": width_mm, "files": {}, "hard_failures": []}
    try:
        info = png_pHYs(png)
        result["files"]["png"] = info
        if not info.get("pHYs_found") or min(info.get("dpi_x") or 0, info.get("dpi_y") or 0) < 299.0:
            result["hard_failures"].append("PNG pHYs is absent or resolution is below 300 dpi (0.01% rounding tolerance).")
    except Exception as exc:
        result["hard_failures"].append("PNG audit error: " + str(exc))
    try:
        data = pdf.read_bytes()
        markers = [m.decode("ascii") for m in (b"/FontFile2", b"/FontFile3", b"/FontFile") if m in data]
        descriptors = data.count(b"/FontDescriptor")
        result["files"]["pdf"] = {"font_program_markers": sorted(set(markers)), "font_descriptor_count": descriptors, "bytes": len(data)}
        if not markers:
            result["hard_failures"].append("PDF contains no embedded font program marker (/FontFile, /FontFile2, or /FontFile3).")
    except Exception as exc:
        result["hard_failures"].append("PDF audit error: " + str(exc))
    try:
        root = ET.parse(svg).getroot()
        text_nodes = [node for node in root.iter() if node.tag.split("}")[-1] == "text"]
        width = root.attrib.get("width", "")
        height = root.attrib.get("height", "")
        def mm(value):
            match = re.match(r"^([0-9.+-eE]+)(pt|mm|in|px)?$", value)
            if not match:
                return None
            number = float(match.group(1))
            factor = {"pt": 25.4 / 72, "mm": 1, "in": 25.4, "px": 25.4 / 96, None: 1}[match.group(2)]
            return number * factor
        actual_width = mm(width)
        result["files"]["svg"] = {"live_text_elements": len(text_nodes), "width_attribute": width, "height_attribute": height, "width_mm": actual_width, "viewBox": root.attrib.get("viewBox")}
        if not text_nodes:
            result["hard_failures"].append("SVG has no live <text> elements.")
        if actual_width is None or abs(actual_width - width_mm) > 0.2:
            result["hard_failures"].append("SVG physical width differs from the requested width by more than 0.2 mm.")
    except Exception as exc:
        result["hard_failures"].append("SVG audit error: " + str(exc))
    result["status"] = "pass" if not result["hard_failures"] else "fail"
    return result


def source_descriptor(path: Path):
    return {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}


def write_csv(path: Path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_captions(context):
    lines = [
        "# 图注（可独立阅读）", "",
        "本文件中的图均为本次输入数据的实际计算结果。图内统一使用稳定的 ASCII 变量代码（V01…）与组别代码（G1…），避免运行环境缺少 CJK 字体时出现豆腐块；完整映射如下。颜色不是唯一的组别编码，多组散点同时使用不同形状。", "",
        "## 来源与统一清洗口径", "",
        f"- 来源表：`{context['source_name']}`；SHA-256：`{context['source_hash']}`。任务说明与 case 文件哈希见 `run_manifest.json`。",
        f"- 共读取 {context['row_count']} 行；默认保留全部源记录，不删除缺失行、重复行或 IQR 异常行，也不改写源文件。缺失与非法数值不参与对应数值计算；其他可用单元格仍保留。",
        "- 重复记录按整行原始值识别；IQR 异常仅留痕，界线为 Q1−1.5×IQR 与 Q3+1.5×IQR。逐行标记见 `cleaning/row_audit.csv`，完整口径见 `cleaning.json`。",
        "- 描述统计的 SD 为样本标准差（n−1），SEM=SD/√n；n 为该变量或该组内的非缺失观测数。Pearson 相关按变量对完整观测计算，无序类别（包括分组/class）不作为连续变量纳入。",
        "- 直方图排除该变量缺失值；箱线图的箱体为 Q1–Q3，箱须为 1.5×IQR 规则下最远的非异常点，叠加散点为实际观测，黑色十字及误差线为 mean±SD（不是箱须，也不是标准误）。",
        "- 颜色与形状映射见下表。灰度、protanopia 和 deuteranopia 检查只是诊断，不宣称任何色板在所有条件下均可分；请以位置和形状冗余识别组别。",
        "- 所有图件默认宽 " + f"{context['width_mm']:g} mm；PNG 为 300 dpi，PDF 嵌入字体程序，SVG 保留活文本。实际检查见 `export_audit.json`、`layout_audit.json` 与 `accessibility_report.json`。", "",
        "## 变量代码、原始字段与单位", "",
        "| 代码 | 原始字段 | 单位 | 角色 |", "|---|---|---|---|"
    ]
    for col in context["columns"]:
        role = "无序分组变量（不进入 Pearson 连续变量矩阵）" if col == context["group"] else ("数值变量" if col in context["numeric"] else "未用于数值图")
        lines.append(f"| {context['codes'][col]} | `{col}` | {context['units'].get(col) or '输入未提供'} | {role} |")
    lines += ["", "## 组别代码", "", "| 代码 | 原始组别 | 标记形状 | 颜色 |", "|---|---|---|---|"]
    for i, level in enumerate(context["levels"]):
        lines.append(f"| G{i+1} | `{level}` | {context['shape_names'][i]} | {PALETTE[i]} |")
    if not context["levels"]:
        lines.append("| G1 | 全部观测（未识别到可靠分组字段） | circle | #0072B2 |")
    lines.append("")
    for caption in context["figure_captions"]:
        lines += ["## " + caption["title"], "", caption["text"], "", "文件：" + "、".join(f"`{caption['stem']}{ext}`" for ext in (".png", ".pdf", ".svg")), ""]
    if context.get("synthetic"):
        lines += ["## 合成示例声明", "", "这是为压力测试排版而生成的合成示例，不是正式案例、实验结论或外部数据集答案。", ""]
    lines += ["## 可复算", "", "`figure_data/` 保存每张图对应的实际绘图数据；`statistics.json` 保存描述统计和分组 mean、SD 等结果；`reproduce.py` 是同一运行脚本的副本。运行时需重新指定输入、工作和输出路径，不依赖生成机器上的绝对路径。", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--width-mm", type=float, default=89.0)
    args = parser.parse_args(argv)
    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case_path, task_path, input_dir = Path(args.case), Path(args.task), Path(args.input_dir)
    case = {}
    result = initial_result(case)
    write_json(out / "result.json", result)  # Startup partial exists before data work.
    run = {"skill": "accessible-publication-figures", "version": VERSION, "started_at": result["started_at"], "arguments": vars(args), "events": [], "source_files": [], "status": "partial"}
    write_json(work / "run_manifest.json", run)
    figure_records, layout_records, export_records, all_changes = [], [], [], []
    try:
        if args.width_mm < 60 or args.width_mm > 500:
            raise ValueError("--width-mm must be between 60 and 500 mm")
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        if not isinstance(case, dict):
            raise ValueError("case.json must contain an object")
        result = initial_result(case)
        write_json(out / "result.json", result)
        task = task_path.read_text(encoding="utf-8-sig")
        run["case_file"] = source_descriptor(case_path)
        run["task_file"] = source_descriptor(task_path)
        run["events"].append({"time": utc_now(), "event": "Read case and task; startup result written."})
        files = discover_files(input_dir)
        selected, read_failures = choose_primary_source(files, case_path)
        run["read_failures"] = read_failures
        if selected is None:
            result["lifecycle"] = "input_unavailable"
            result["errors"] = [{"stage": "data_read", "message": "No readable tabular data with rows and columns were found.", "read_failures": read_failures}]
            result["uncertainties"] = ["No data-dependent statistics or figures were produced."]
            result["uncertainty"] = list(result["uncertainties"])
            result["summary"] = "No readable tabular data were available; statistics and figures were not generated."
            result["run_manifest"] = "run_manifest.json"
            run.update({"status": "partial", "finished_at": utc_now(), "error": result["errors"][0]["message"]})
            write_json(out / "run_manifest.json", run)
            write_json(out / "result.json", result)
            shutil.copyfile(Path(__file__), out / "reproduce.py")
            return 4
        source = selected["path"]
        rows, columns = selected["rows"], selected["columns"]
        run["source_files"] = [source_descriptor(p) for p in files]
        run["primary_source"] = source_descriptor(source)
        run["primary_source"].update(selected["metadata"])
        run["other_readable_tables"] = selected.get("other_readable_tables", [])
        snapshot_dir = work / "source_snapshot"
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, snapshot_dir / source.name)
        result["sources"] = [{"path": str(source), "sha256": sha256(source), "role": "primary input; read only"}, {"path": str(task_path), "sha256": sha256(task_path), "role": "task"}]
        numeric, conversions = infer_numeric(rows, columns)
        group, group_diagnostics, group_note = infer_group(rows, columns, numeric, task)
        continuous = [c for c in numeric if c != group]
        if not continuous:
            raise LookupError("No usable continuous numeric columns were found.")
        units = extract_units(case, task, columns)
        codes = {col: f"V{i+1:02d}" for i, col in enumerate(columns)}
        values = {col: np.array([as_float(row.get(col)) for row in rows], dtype=float) for col in continuous}
        levels = []
        if group:
            levels = sorted(set(str(row.get(group)).strip() for row in rows if not is_missing(row.get(group))))
        if len(levels) > len(PALETTE):
            raise ValueError(f"Grouping has {len(levels)} levels; at most {len(PALETTE)} can be redundantly encoded by this implementation.")
        raw_signatures = [tuple(str(row.get(c)) if row.get(c) is not None else "" for c in columns) for row in rows]
        first_seen, duplicate_of = {}, {}
        for i, signature in enumerate(raw_signatures):
            if signature in first_seen:
                duplicate_of[i + 1] = first_seen[signature]
            else:
                first_seen[signature] = i + 1
        missing = {}
        missing_by_row = {i + 1: [] for i in range(len(rows))}
        for col in columns:
            indices = [i + 1 for i, row in enumerate(rows) if is_missing(row.get(col)) or (col in continuous and not np.isfinite(values[col][i]))]
            for index in indices:
                missing_by_row[index].append(col)
            missing[col] = {"count": len(indices), "fraction": len(indices) / len(rows), "source_rows_first_100": indices[:100]}
        iqr = {}
        row_outliers = {i + 1: [] for i in range(len(rows))}
        for col in continuous:
            finite = values[col][np.isfinite(values[col])]
            q1, q3 = (np.percentile(finite, [25, 75]) if len(finite) else [np.nan, np.nan])
            spread = q3 - q1
            low, high = q1 - 1.5 * spread, q3 + 1.5 * spread
            indices = [i + 1 for i, v in enumerate(values[col]) if np.isfinite(v) and (v < low or v > high)]
            for index in indices:
                row_outliers[index].append(col)
            iqr[col] = {"q1": float(q1) if np.isfinite(q1) else None, "q3": float(q3) if np.isfinite(q3) else None, "iqr": float(spread) if np.isfinite(spread) else None, "lower_fence": float(low) if np.isfinite(low) else None, "upper_fence": float(high) if np.isfinite(high) else None, "outlier_count": len(indices), "source_rows": indices, "action": "flag_only_retained"}
        cleaning = {
            "source": str(source), "source_sha256": sha256(source), "rows_read": len(rows), "rows_removed": 0,
            "source_records_modified": False, "default_policy": "Retain all source rows; flag missing, exact duplicates, nonfinite values and 1.5-IQR outliers.",
            "missing": missing, "exact_duplicate_rows": {"count": len(duplicate_of), "duplicate_source_row_to_first_source_row": duplicate_of},
            "iqr_outliers": iqr, "type_inference": conversions, "group_inference": {"selected": group, "candidates": group_diagnostics, "note": group_note},
            "read_failures": read_failures
        }
        write_json(out / "cleaning.json", cleaning)
        cleaned_rows, audit_rows = [], []
        for i, row in enumerate(rows):
            cleaned = {}
            for col in columns:
                cleaned[col] = None if is_missing(row.get(col)) else (float(values[col][i]) if col in continuous and np.isfinite(values[col][i]) else row.get(col))
            cleaned_rows.append(cleaned)
            audit_rows.append({"source_row": i + 1, "exact_duplicate_of": duplicate_of.get(i + 1), "iqr_outlier_fields": ";".join(row_outliers[i + 1]), "missing_fields": ";".join(missing_by_row[i + 1])})
        write_csv(out / "cleaning" / "cleaned_data.csv", columns, cleaned_rows)
        write_csv(out / "cleaning" / "row_audit.csv", ["source_row", "exact_duplicate_of", "iqr_outlier_fields", "missing_fields"], audit_rows)
        descriptive = {col: describe(values[col]) for col in continuous}
        for col in continuous:
            descriptive[col]["unit"] = units.get(col) or "not supplied"
        grouped = {}
        if group:
            for col in continuous:
                grouped[col] = {}
                for level in levels:
                    mask = np.array([str(row.get(group)).strip() == level and not is_missing(row.get(group)) for row in rows])
                    stat = describe(values[col][mask])
                    stat["unit"] = units.get(col) or "not supplied"
                    grouped[col][level] = stat
        correlation, pair_n = {}, {}
        for x in continuous:
            correlation[x], pair_n[x] = {}, {}
            for y in continuous:
                r, n = pearson_with_n(values[x], values[y])
                correlation[x][y], pair_n[x][y] = r, n
        pair = select_scatter(continuous, group, task, values)
        statistics = {
            "row_count": len(rows), "group_column": group, "continuous_columns": continuous,
            "descriptive": descriptive, "grouped": grouped,
            "categorical_frequencies": categorical_frequencies(rows, columns, continuous),
            "pearson": correlation,
            "pearson_pairwise_n": pair_n, "pearson_excludes_unordered_class": True,
            "scatter_selection": {"x": pair[0], "y": pair[1], "basis": "Task-named target/predictors first, otherwise strongest absolute pairwise Pearson correlation with task-mention tie preference."} if pair else None,
            "definitions": {"sd": "sample standard deviation, n-1", "sem": "sample standard deviation divided by sqrt(n)", "box_whiskers": "1.5 IQR non-outlier extremes", "error_overlay": "mean +/- sample SD", "correlation": "Pearson on pairwise-complete continuous observations"}
        }
        write_json(out / "statistics.json", statistics)
        set_plot_style(args.width_mm)
        figure_data_dir = out / "figure_data"
        figure_data_dir.mkdir(exist_ok=True)
        figure_data_manifest, figure_captions = [], []
        page_sets = balanced_chunks(continuous, 4) if len(continuous) <= 4 else [continuous[i:i + 4] for i in range(0, len(continuous), 4)]
        for page, cols in enumerate(page_sets, 1):
            nrows = int(math.ceil(len(cols) / 2))
            fig = new_figure(args.width_mm, max(62, 48 * nrows))
            axes = fig.subplots(nrows, 2, squeeze=False)
            for index, col in enumerate(cols):
                ax = axes.flat[index]
                finite = values[col][np.isfinite(values[col])]
                bins = min(20, max(6, int(math.ceil(math.sqrt(len(finite)))))) if len(finite) else 6
                ax.hist(finite, bins=bins, color="#56B4E9", edgecolor="#222222", linewidth=0.6)
                ax.axvline(np.mean(finite), color="#D55E00", linestyle="--", linewidth=0.8, label="Mean")
                ax.set_title(f"{chr(65+index)} | {codes[col]}", loc="left")
                ax.set_xlabel(axis_label(codes[col], units.get(col)))
                ax.set_ylabel("Count")
                ax.legend(frameon=False, loc="best")
            for index in range(len(cols), len(axes.flat)):
                axes.flat[index].set_visible(False)
            stem = f"distribution_{page:02d}"
            figure_records.append({"id": stem, "kind": "all_numeric_distributions", "variables": cols, "fig": fig, "base": out / stem})
            # Variable is explicit so one tidy file can serve several panels.
            data_rows = []
            for col in cols:
                data_rows.extend({"source_row": i + 1, "variable": col, "variable_code": codes[col], "value": float(values[col][i]), "unit": units.get(col) or "not supplied"} for i in range(len(rows)) if np.isfinite(values[col][i]))
            data_path = figure_data_dir / f"{stem}.csv"
            write_csv(data_path, ["source_row", "variable", "variable_code", "value", "unit"], data_rows)
            figure_data_manifest.append({"figure_id": stem, "path": str(data_path.relative_to(out)), "rows": len(data_rows)})
            figure_captions.append({"stem": stem, "title": f"全数值分布，第 {page} 页", "text": "；".join(f"{codes[c]}（`{c}`，单位：{units.get(c) or '输入未提供'}）n={descriptive[c]['n']}，均值={descriptive[c]['mean']:.6g}，SD={descriptive[c]['sd']:.6g}" if descriptive[c]["sd"] is not None else f"{codes[c]} n={descriptive[c]['n']}，SD 无法计算" for c in cols) + f"。直方图箱数按各变量非缺失样本量平方根确定并限制在 6–20；虚线为均值。缺失值不参与，n 可能因变量而异。数据来自上述来源，清洗口径不变。"})
        if group:
            for page, cols in enumerate([continuous[i:i + 4] for i in range(0, len(continuous), 4)], 1):
                nrows = int(math.ceil(len(cols) / 2))
                fig = new_figure(args.width_mm, max(70, 52 * nrows))
                axes = fig.subplots(nrows, 2, squeeze=False)
                tidy = []
                for index, col in enumerate(cols):
                    ax = axes.flat[index]
                    arrays = []
                    for level in levels:
                        mask = np.array([str(row.get(group)).strip() == level and not is_missing(row.get(group)) for row in rows])
                        arrays.append(values[col][mask])
                    positions = np.arange(1, len(levels) + 1)
                    ax.boxplot(arrays, positions=positions, widths=0.56, whis=1.5, showfliers=False, patch_artist=True, medianprops={"color": "#222222", "linewidth": 0.8}, boxprops={"facecolor": "#DDDDDD", "edgecolor": "#333333", "linewidth": 0.7}, whiskerprops={"linewidth": 0.7}, capprops={"linewidth": 0.7})
                    rng = np.random.default_rng(2025 + index)
                    for gi, (level, array) in enumerate(zip(levels, arrays)):
                        finite_indices = np.where(np.isfinite(array))[0]
                        finite = array[finite_indices]
                        jitter = rng.uniform(-0.13, 0.13, len(finite))
                        ax.scatter(np.full(len(finite), positions[gi]) + jitter, finite, s=12, marker=SHAPES[gi], c=PALETTE[gi], edgecolors="#222222", linewidths=0.6, alpha=0.78, label=f"G{gi+1}")
                        if len(finite):
                            mean = float(np.mean(finite))
                            sd = sample_sd(finite)
                            if sd is not None:
                                ax.errorbar([positions[gi]], [mean], yerr=[sd], fmt="P", color="black", markerfacecolor="white", markersize=5, capsize=3, elinewidth=0.9, markeredgewidth=0.8, zorder=5)
                        original_indices = [i for i, row in enumerate(rows) if str(row.get(group)).strip() == level and not is_missing(row.get(group)) and np.isfinite(values[col][i])]
                        tidy.extend({"source_row": i + 1, "variable": col, "group": level, "group_code": f"G{gi+1}", "value": float(values[col][i])} for i in original_indices)
                    ax.set_xticks(positions, [f"G{i+1}" for i in range(len(levels))])
                    ax.set_title(f"{chr(65+index)} | {codes[col]}", loc="left")
                    ax.set_ylabel(axis_label(codes[col], units.get(col)))
                    # Deliberately start with the fully explicit repeated label;
                    # renderer preflight may shorten it and records that repair.
                    ax.set_xlabel("Group (box: 1.5 IQR; black: mean +/- SD)")
                for index in range(len(cols), len(axes.flat)):
                    axes.flat[index].set_visible(False)
                fig.suptitle("Boxes: 1.5 IQR | Black crosses: mean +/- SD", fontsize=7.2)
                handles, labels = axes.flat[0].get_legend_handles_labels()
                fig.legend(handles, labels, loc="outside lower center", ncol=min(4, len(levels)), frameon=False)
                stem = f"grouped_box_scatter_{page:02d}"
                figure_records.append({"id": stem, "kind": "grouped_box_scatter_mean_sd", "variables": cols, "fig": fig, "base": out / stem})
                data_path = figure_data_dir / f"{stem}.csv"
                write_csv(data_path, ["source_row", "variable", "group", "group_code", "value"], tidy)
                figure_data_manifest.append({"figure_id": stem, "path": str(data_path.relative_to(out)), "rows": len(tidy)})
                pieces = []
                for col in cols:
                    ns = "、".join(f"G{gi+1} n={grouped[col][level]['n']}" for gi, level in enumerate(levels))
                    pieces.append(f"{codes[col]}（`{col}`，单位：{units.get(col) or '输入未提供'}）：{ns}")
                figure_captions.append({"stem": stem, "title": f"分组箱线图、散点与 mean±SD，第 {page} 页", "text": "；".join(pieces) + f"。分组字段为 `{group}`。灰色箱体为 Q1–Q3，中线为中位数，箱须是 1.5×IQR 规则下最远的非异常点；为免双重编码混淆，不额外绘制箱线异常点，但所有实际观测均由彩色散点显示。黑色十字和误差线为 mean±SD（样本 SD，n−1），与箱须含义不同。颜色与 G 代码、形状一一对应，不依赖颜色单独识别。"})
        if pair:
            xcol, ycol = pair
            fig = new_figure(args.width_mm, 78)
            ax = fig.subplots(1, 1)
            xlog, xinfo = log_decision(values[xcol])
            ylog, yinfo = log_decision(values[ycol])
            if xlog:
                ax.set_xscale("log")
            if ylog:
                ax.set_yscale("log")
            scatter_rows = []
            active_levels = levels if levels else ["All observations"]
            for gi, level in enumerate(active_levels):
                mask = np.array([(str(row.get(group)).strip() == level and not is_missing(row.get(group))) if group else True for row in rows])
                mask &= np.isfinite(values[xcol]) & np.isfinite(values[ycol])
                if xlog:
                    mask &= values[xcol] > 0
                if ylog:
                    mask &= values[ycol] > 0
                ax.scatter(values[xcol][mask], values[ycol][mask], s=17, c=PALETTE[gi], marker=SHAPES[gi], edgecolors="#222222", linewidths=0.6, alpha=0.8, label=f"G{gi+1}")
                for i in np.where(mask)[0]:
                    scatter_rows.append({"source_row": int(i + 1), "x_variable": xcol, "x": float(values[xcol][i]), "y_variable": ycol, "y": float(values[ycol][i]), "group": level, "group_code": f"G{gi+1}", "x_log10_axis": xlog, "y_log10_axis": ylog})
            ax.set_xlabel(axis_label(codes[xcol], units.get(xcol), xlog))
            ax.set_ylabel(axis_label(codes[ycol], units.get(ycol), ylog))
            ax.set_title("Key scatter | original values, log10 axis where marked", loc="left")
            ax.legend(frameon=False, title="Group", loc="best")
            stem = "key_scatter_01"
            figure_records.append({"id": stem, "kind": "key_scatter", "variables": list(pair), "log_axes": {"x": xinfo, "y": yinfo}, "fig": fig, "base": out / stem})
            data_path = figure_data_dir / f"{stem}.csv"
            write_csv(data_path, list(scatter_rows[0].keys()) if scatter_rows else ["source_row", "x", "y", "group"], scatter_rows)
            figure_data_manifest.append({"figure_id": stem, "path": str(data_path.relative_to(out)), "rows": len(scatter_rows)})
            r, pn = pearson_with_n(values[xcol], values[ycol])
            logtext = []
            if xlog:
                logtext.append(f"横轴 {codes[xcol]} 使用 log10 标尺（原始值未变换，偏度={xinfo['skewness']:.4g}）")
            if ylog:
                logtext.append(f"纵轴 {codes[ycol]} 使用 log10 标尺（原始值未变换，偏度={yinfo['skewness']:.4g}）")
            if not logtext:
                logtext.append("两轴均为线性标尺；未满足全正且显著右偏的自动对数标尺规则")
            group_counts = Counter(row["group_code"] for row in scatter_rows)
            group_n_text = "、".join(f"{code} n={group_counts[code]}" for code in sorted(group_counts)) or "无可绘制完整观测"
            r_text = f"{r:.6g}" if r is not None else "不可计算（少于三对或零方差）"
            figure_captions.append({"stem": stem, "title": "关键散点", "text": f"横轴 {codes[xcol]}=`{xcol}`（单位：{units.get(xcol) or '输入未提供'}），纵轴 {codes[ycol]}=`{ycol}`（单位：{units.get(ycol) or '输入未提供'}）；两变量完整观测 n={pn}，Pearson r={r_text}；实际绘制{group_n_text}。" + "；".join(logtext) + "。对数轴仅改变显示标尺，统计量仍在原始值上计算。组别同时使用颜色与形状。"})
        chunks = balanced_chunks(continuous, 6)
        heatmap_cmap = LinearSegmentedColormap.from_list("blue_grey_orange", ["#2166AC", "#F7F7F7", "#B2182B"])
        heat_page = 0
        full_corr_rows = [{"x_variable": x, "y_variable": y, "pearson_r": correlation[x][y], "pairwise_n": pair_n[x][y]} for x in continuous for y in continuous]
        write_csv(figure_data_dir / "pearson_full_matrix_tidy.csv", ["x_variable", "y_variable", "pearson_r", "pairwise_n"], full_corr_rows)
        for xi, xs in enumerate(chunks):
            for yi in range(xi, len(chunks)):
                ys = chunks[yi]
                heat_page += 1
                matrix = np.array([[correlation[x][y] if correlation[x][y] is not None else np.nan for y in ys] for x in xs])
                fig = new_figure(args.width_mm, max(67, 19 + 11 * len(xs)))
                ax = fig.subplots(1, 1)
                image = ax.imshow(matrix, vmin=-1, vmax=1, cmap=heatmap_cmap, aspect="auto", origin="upper")
                ax.set_xticks(range(len(ys)), [codes[y] for y in ys])
                ax.set_yticks(range(len(xs)), [codes[x] for x in xs])
                annotation_contrasts = []
                if matrix.size <= 36:
                    for i in range(len(xs)):
                        for j in range(len(ys)):
                            value = matrix[i, j]
                            if np.isfinite(value):
                                background = heatmap_cmap((float(value) + 1) / 2)
                                black_contrast = contrast("#000000", background)
                                white_contrast = contrast("#FFFFFF", background)
                                text_colour = "#000000" if black_contrast >= white_contrast else "#FFFFFF"
                                selected_contrast = max(black_contrast, white_contrast)
                                annotation_contrasts.append({"x_code": codes[ys[j]], "y_code": codes[xs[i]], "background_srgb": list(background[:3]), "text_colour": text_colour, "black_contrast": black_contrast, "white_contrast": white_contrast, "selected_contrast": selected_contrast})
                                ax.text(j, i, f"{value:.2f}", ha="center", va="center", fontsize=6.5, color=text_colour)
                cbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04)
                cbar.set_label("Pearson r")
                cbar.outline.set_linewidth(0.7)
                ax.set_title(f"Pearson | tile {heat_page} (fixed scale -1 to +1)", loc="left")
                ax.grid(False)
                stem = f"pearson_heatmap_{heat_page:02d}"
                figure_records.append({"id": stem, "kind": "pearson_heatmap", "variables": xs + [y for y in ys if y not in xs], "annotation_contrasts": annotation_contrasts, "fig": fig, "base": out / stem})
                tile_rows = [{"x_variable": x, "x_code": codes[x], "y_variable": y, "y_code": codes[y], "pearson_r": correlation[x][y], "pairwise_n": pair_n[x][y]} for x in xs for y in ys]
                data_path = figure_data_dir / f"{stem}.csv"
                write_csv(data_path, ["x_variable", "x_code", "y_variable", "y_code", "pearson_r", "pairwise_n"], tile_rows)
                figure_data_manifest.append({"figure_id": stem, "path": str(data_path.relative_to(out)), "rows": len(tile_rows), "full_matrix": "figure_data/pearson_full_matrix_tidy.csv"})
                exclusion_note = f"无序分组字段 `{group}` 未作为连续变量纳入。" if group else "未识别无序分组字段；仅纳入连续数值变量。"
                figure_captions.append({"stem": stem, "title": f"Pearson 相关热图，第 {heat_page} 块", "text": f"行变量：{', '.join(codes[x] for x in xs)}；列变量：{', '.join(codes[y] for y in ys)}。色标固定为 −1（蓝）到 +1（红），0 为近白；单元格数值为 Pearson r，每对 n 为 pairwise-complete 观测数，详见 `{data_path.relative_to(out)}`。单元格文字按实际底色选择黑色或白色，逐格对比度见 `accessibility_report.json`。为避免缩小字号，多变量按最多 6 个变量分块，所有行块×列块的上三角组合均输出；完整矩阵另存 `figure_data/pearson_full_matrix_tidy.csv`。" + exclusion_note})
        write_json(figure_data_dir / "manifest.json", figure_data_manifest)
        # Actual renderer preflight, then one automatic repair/re-render when needed.
        for record in figure_records:
            fig = record["fig"]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                before = inspect_layout(fig, record["id"])
            after = before
            repairs = []
            if before["status"] != "pass":
                repairs = repair_layout(fig, before)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    after = inspect_layout(fig, record["id"])
            layout_records.append({"figure_id": record["id"], "before": before, "after": after, "repair_performed": bool(repairs), "hard_failure": after["status"] != "pass"})
            if repairs:
                all_changes.append({"time": utc_now(), "figure_id": record["id"], "change": "renderer-guided layout repair", "actions": repairs, "before_issue_count": len(before["issues"]), "after_issue_count": len(after["issues"])})
            export_figure(fig, record["base"])
            export_records.append(audit_export(record["base"], args.width_mm))
            plt.close(fig)
        accessibility = accessibility_audit(len(levels), redundant_encoding=bool(levels and len(levels) <= len(SHAPES)), figure_records=figure_records)
        write_json(out / "accessibility_report.json", accessibility)
        layout_summary = {"status": "pass" if all(not r["hard_failure"] for r in layout_records) else "fail", "method": "Matplotlib Agg renderer window extents after canvas.draw(); figure bounds for drawn in-view text, clip-enabled annotation bounds, and pairwise same-axis tick intersections in display pixels.", "font_size_reduction_allowed": False, "figures": layout_records, "change_records": all_changes}
        export_summary = {"status": "pass" if all(r["status"] == "pass" for r in export_records) else "fail", "figures": export_records, "independent_checks": ["PNG binary pHYs chunk", "PDF binary embedded-font program markers", "SVG XML live text and physical width"]}
        write_json(out / "layout_audit.json", layout_summary)
        write_json(out / "export_audit.json", export_summary)
        write_json(out / "style_contract.json", STYLE)
        synthetic = bool(case.get("synthetic")) or "合成示例" in task
        shape_names = ["circle", "square", "triangle_up", "diamond", "triangle_down", "pentagon", "X", "hexagon"]
        captions = build_captions({"source_name": source.name, "source_hash": sha256(source), "row_count": len(rows), "width_mm": args.width_mm, "columns": columns, "codes": codes, "units": units, "numeric": continuous, "group": group, "levels": levels, "shape_names": shape_names, "figure_captions": figure_captions, "synthetic": synthetic})
        (out / "captions.md").write_text(captions, encoding="utf-8")
        public_figures = []
        for record in figure_records:
            public = {k: v for k, v in record.items() if k not in {"fig", "base", "annotation_contrasts"}}
            public.update({"png": record["base"].with_suffix(".png").name, "pdf": record["base"].with_suffix(".pdf").name, "svg": record["base"].with_suffix(".svg").name, "width_mm": args.width_mm})
            public_figures.append(public)
        hard_failures = []
        if layout_summary["status"] != "pass":
            hard_failures.append("Renderer layout audit has unresolved hard failures.")
        if export_summary["status"] != "pass":
            hard_failures.append("Independent export audit has unresolved hard failures.")
        if accessibility["status"] != "pass":
            hard_failures.append("Accessibility hard check failed.")
        status = "partial" if hard_failures else "success"
        uncertainties = ["No palette is claimed to be universally separable; consult pairwise diagnostics and redundant shapes."]
        if group_note:
            uncertainties.append(group_note)
        if read_failures:
            uncertainties.append(f"{len(read_failures)} candidate input file(s) could not be read; see cleaning.json and run_manifest.json.")
        result.update({
            "status": status, "lifecycle": "completed_with_preflight_failures" if hard_failures else "completed",
            "finished_at": utc_now(), "figures": public_figures,
            "summary": (f"Analyzed {len(rows)} retained source rows and generated {len(public_figures)} figure pages; "
                        f"renderer, accessibility, and export preflight status: {status}."),
            "statistics": statistics, "statistics_file": "statistics.json",
            "cleaning": "cleaning.json", "cleaning_file": "cleaning.json",
            "cleaning_report": cleaning,
            "captions": "captions.md", "captions_file": "captions.md",
            "run_manifest": "run_manifest.json", "manifest": "run_manifest.json",
            "style_contract": "style_contract.json", "accessibility_report": "accessibility_report.json",
            "layout_audit": "layout_audit.json", "export_audit": "export_audit.json",
            "figure_data": "figure_data/", "reproduce": "reproduce.py", "reproduce_script": "reproduce.py",
            "change_records": all_changes + [{"time": utc_now(), "change": "No source records deleted or modified; all cleaning is flag-only."}],
            "uncertainties": uncertainties, "uncertainty": list(uncertainties), "errors": hard_failures,
            "preflight": {"status": "pass" if not hard_failures else "fail", "hard_failures": hard_failures},
            "row_count": len(rows), "primary_source": str(source), "group_column": group,
            "continuous_columns": continuous, "key_scatter": {"x": pair[0], "y": pair[1]} if pair else None,
            "width_mm": args.width_mm, "figure_count": len(public_figures)
        })
        # Fill known nested contract destinations while retaining unknown fields
        # verbatim.  The original contract itself always remains intact.
        def resolve_contract(obj):
            if isinstance(obj, dict):
                for key in list(obj.keys()):
                    normalized = key.lower()
                    if normalized == "output_contract":
                        continue  # preserve the original request byte-for-byte in value terms
                    if normalized in result:
                        obj[key] = result[normalized]
                    elif normalized in {"statistics_path", "stats"}:
                        obj[key] = "statistics.json"
                    elif normalized in {"cleaning_path", "quality"}:
                        obj[key] = "cleaning.json"
                    elif isinstance(obj[key], (dict, list)):
                        resolve_contract(obj[key])
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, (dict, list)):
                        resolve_contract(item)
        resolve_contract(result)
        run.update({
            "status": status, "finished_at": result["finished_at"],
            "python": sys.version, "numpy": np.__version__, "matplotlib": matplotlib.__version__,
            "platform": sys.platform, "figure_text_policy": STYLE["figure_text_policy"],
            "outputs": sorted(set(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p.name not in {"run_manifest.json", "result.json"}) | {"reproduce.py"}),
            "source_snapshot_in_work": str(snapshot_dir / source.name),
            "hard_failures": hard_failures, "change_records": result["change_records"]
        })
        write_json(out / "run_manifest.json", run)
        write_json(work / "run_manifest.json", run)
        shutil.copyfile(Path(__file__), out / "reproduce.py")
        try:
            os.chmod(out / "reproduce.py", 0o755)
        except OSError:
            pass
        result["missing_contract_fields"] = [key for key in result.get("contract_requested_fields", []) if key not in result]
        write_json(out / "result.json", result)
        return 0 if status == "success" else 3
    except Exception as exc:
        result["status"] = "partial"
        result["lifecycle"] = "failed"
        result["finished_at"] = utc_now()
        result.setdefault("errors", []).append({"stage": "analysis_or_render", "message": str(exc), "traceback": traceback.format_exc()})
        result["uncertainties"] = list(dict.fromkeys(result.get("uncertainties", []) + ["The run did not complete all requested analyses and exports."]))
        result["uncertainty"] = list(result["uncertainties"])
        result["summary"] = "The run ended with a partial result; inspect errors and uncertainty before using any artifacts."
        result["run_manifest"] = "run_manifest.json"
        run.update({"status": "partial", "finished_at": result["finished_at"], "error": str(exc), "traceback": traceback.format_exc()})
        write_json(out / "run_manifest.json", run)
        write_json(work / "run_manifest.json", run)
        try:
            shutil.copyfile(Path(__file__), out / "reproduce.py")
        except OSError:
            pass
        write_json(out / "result.json", result)
        return 2


if __name__ == "__main__":
    sys.exit(main())
