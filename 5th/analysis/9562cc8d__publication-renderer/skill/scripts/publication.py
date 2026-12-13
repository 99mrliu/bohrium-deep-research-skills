#!/usr/bin/env python3
"""仅依赖 Python 标准库、numpy 与 matplotlib 的通用出版渲染核心。"""
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

MISSING = {"", "na", "n/a", "nan", "null", "none", "missing", "-", "--"}
COLORS = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#000000"]
SHAPES = ["o", "s", "^", "D", "v", "P", "X", "<"]
HATCHES = ["", "//", "xx", "\\\\", "..", "++", "--", "oo"]
CJK_FONTS = [
    "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Noto Sans SC",
    "Source Han Sans SC", "Source Han Sans CN", "Microsoft YaHei", "SimHei",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Arial Unicode MS",
]


def json_dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_text(path):
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            pass
    return path.read_text(encoding="utf-8", errors="replace")


def scalar(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def records_from_json(value):
    if isinstance(value, list) and all(isinstance(row, dict) for row in value):
        return [{str(k): scalar(v) for k, v in row.items()} for row in value]
    if isinstance(value, dict):
        for key in ("data", "rows", "records", "items", "observations"):
            if key in value:
                rows = records_from_json(value[key])
                if rows:
                    return rows
        if value and all(isinstance(v, list) for v in value.values()):
            lengths = {len(v) for v in value.values()}
            if len(lengths) == 1:
                n = lengths.pop()
                return [{str(k): scalar(v[i]) for k, v in value.items()} for i in range(n)]
    return []


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def read_sqlite(path):
    uri = path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        tables = [r[0] for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        candidates = []
        for table in tables:
            count = connection.execute(f"SELECT COUNT(*) FROM {quote_identifier(table)}").fetchone()[0]
            candidates.append((count, table))
        if not candidates:
            return [], None
        _, table = max(candidates)
        cursor = connection.execute(f"SELECT * FROM {quote_identifier(table)}")
        names = [item[0] for item in cursor.description]
        return [dict(zip(names, row)) for row in cursor], table
    finally:
        connection.close()


def read_dataset(path):
    suffix = path.suffix.lower()
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        rows, table = read_sqlite(path)
        return rows, {"table": table}
    if suffix == ".json":
        return records_from_json(json.loads(read_text(path))), {}
    delimiter = "\t" if suffix == ".tsv" else ","
    text = read_text(path)
    if suffix not in {".csv", ".tsv"}:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",\t;").delimiter
        except csv.Error:
            pass
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter, restkey="__extra_fields__")
    if not reader.fieldnames:
        return [], {}
    return [{str(k): scalar(v) for k, v in row.items() if k is not None} for row in reader], {}


def discover(input_dir, case_path=None):
    paths = []
    if input_dir.is_file():
        candidates = [input_dir]
    else:
        candidates = sorted(p for p in input_dir.rglob("*") if p.is_file())
    for path in candidates:
        if path.name.startswith(".") or path.name.lower() in {"case.json", "result.json", "figure_spec.json", "preflight.json", "run_manifest.json"}:
            continue
        if path.suffix.lower() in {".csv", ".tsv", ".json", ".sqlite", ".sqlite3", ".db"}:
            if case_path is None or path.resolve() != case_path.resolve():
                paths.append(path)
    return paths


def is_missing(value):
    return value is None or (isinstance(value, str) and value.strip().lower() in MISSING)


def number(value):
    if is_missing(value) or isinstance(value, bool):
        return None
    try:
        text = str(value).strip()
        if "," in text:
            if not re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?([eE][+-]?\d+)?", text):
                return None
            text = text.replace(",", "")
        result = float(text)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def normalized_headers(rows):
    headers, seen = [], Counter()
    for row in rows:
        for original in row:
            base = str(original).strip().lstrip("\ufeff") or "unnamed"
            if base not in seen:
                seen[base] = 0
            if base not in headers:
                headers.append(base)
    renamed, used = {}, set()
    for header in headers:
        seen[header] += 1
        candidate = header if seen[header] == 1 else f"{header}_{seen[header]}"
        while candidate in used:
            seen[header] += 1
            candidate = f"{header}_{seen[header]}"
        renamed[header] = candidate
        used.add(candidate)
    return headers, renamed


def clean(rows):
    if not rows:
        return [], [], {}, [], 0
    headers, renamed = normalized_headers(rows)
    unique, seen = [], set()
    duplicates = 0
    for row in rows:
        signature = tuple(json.dumps(scalar(row.get(h)), ensure_ascii=False, sort_keys=True) for h in headers)
        if signature in seen:
            duplicates += 1
        else:
            seen.add(signature)
            unique.append(row)
    numeric_columns, invalid = set(), Counter()
    for header in headers:
        values = [row.get(header) for row in unique if not is_missing(row.get(header))]
        numeric_count = sum(number(value) is not None for value in values)
        if values and numeric_count / len(values) >= 0.8 and numeric_count > 0:
            numeric_columns.add(header)
    cleaned = []
    for row in unique:
        output = {}
        for header in headers:
            value = row.get(header)
            if header in numeric_columns:
                converted = number(value)
                if converted is None:
                    output[renamed[header]] = ""
                    if not is_missing(value):
                        invalid[header] += 1
                else:
                    output[renamed[header]] = format(converted, ".15g")
            else:
                output[renamed[header]] = "" if is_missing(value) else str(value).strip()
        cleaned.append(output)
    final_headers = [renamed[h] for h in headers]
    # 原始表头通常唯一；若曾重名，按最终表头继续识别数值列。
    numeric_final = {renamed[h] for h in numeric_columns}
    report = {
        "input_rows": len(rows), "cleaned_rows": len(cleaned), "duplicate_rows_removed": duplicates,
        "columns": final_headers, "numeric_columns": [h for h in final_headers if h in numeric_final],
        "categorical_columns": [h for h in final_headers if h not in numeric_final],
        "missing_by_column": {h: sum(row[h] == "" for row in cleaned) for h in final_headers},
        "invalid_numeric_coerced_to_missing": {renamed[h]: invalid[h] for h in headers if invalid[h]},
        "numeric_rule": "非缺失值至少 80% 可解析为有限数值；其余无效数值置为缺失。",
        "missing_tokens": sorted(MISSING),
    }
    return cleaned, final_headers, report, sorted(numeric_final), duplicates


def write_csv(path, rows, headers):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def safe(value):
    return None if value is None or not math.isfinite(value) else float(value)


def describe(values):
    import numpy as np
    array = np.asarray(values, dtype=float)
    n = int(array.size)
    if not n:
        return {"n": 0, "missing": None}
    mean = float(np.mean(array))
    std = float(np.std(array, ddof=1)) if n > 1 else None
    sem = std / math.sqrt(n) if std is not None else None
    result = {
        "n": n, "mean": mean, "std_sample": safe(std), "sem": safe(sem),
        "ci95_normal_lower": safe(mean - 1.96 * sem) if sem is not None else None,
        "ci95_normal_upper": safe(mean + 1.96 * sem) if sem is not None else None,
        "min": float(np.min(array)), "q1": float(np.quantile(array, 0.25)),
        "median": float(np.median(array)), "q3": float(np.quantile(array, 0.75)),
        "max": float(np.max(array)),
    }
    return result


def choose_columns(rows, headers, numeric, task):
    """Select semantics without treating integer class codes as measurements."""
    categorical = [h for h in headers if h not in numeric]
    class_hints = ("class", "label", "species", "category", "cultivar", "variety", "类别", "分类", "物种", "品种")
    classification_task = any(word in task.lower() for word in ("classification", "class", "类别", "分类", "物种"))

    def mentioned(column):
        return column.lower() in task.lower() if column else False

    def integer_code(header):
        values = [float(row[header]) for row in rows if row[header] != ""]
        return bool(values) and all(value.is_integer() for value in values)

    viable = []
    for header in headers:
        counts = Counter(row[header] if row[header] else "(missing)" for row in rows)
        unique = len(counts)
        named_class = any(hint in header.lower() for hint in class_hints)
        coded_class = header in numeric and integer_code(header) and 2 <= unique <= 20 and (named_class or classification_task)
        if unique >= 2 and (header in categorical or coded_class):
            score = (0 if mentioned(header) else 1, 0 if named_class else 1,
                     0 if unique <= 12 else 1,
                     1 if unique > 20 and unique / max(1, len(rows)) > 0.5 else 0,
                     headers.index(header))
            viable.append((score, header))
    group = min(viable)[1] if viable else (categorical[0] if categorical and not numeric else None)
    target_pool = [h for h in numeric if h != group]
    target = next((h for h in target_pool if mentioned(h)), target_pool[0] if target_pool else None)
    x = next((h for h in target_pool if h != target and mentioned(h)), None)
    if x is None and len(target_pool) > 1:
        x = next(h for h in target_pool if h != target)
    return target, group, x


def unit_label(column):
    return column if column else "value"


def display_labels(labels, cjk_available):
    mapping, translated = {}, []
    for index, label in enumerate(labels, 1):
        if not cjk_available and any(ord(char) > 127 for char in label):
            code = f"C{index:02d}"
            mapping[code] = label
            translated.append(code)
        else:
            translated.append(label)
    return translated, mapping


def collapse_categories(rows, group, target=None, maximum=7):
    counts = Counter(row[group] if row[group] else "(missing)" for row in rows)
    ordered = sorted(counts, key=lambda x: (-counts[x], x))
    keep = ordered[:maximum]
    other_count = len(ordered) - len(keep) if len(ordered) > maximum else 0
    labels = keep + (["Other"] if other_count else [])
    def value(row):
        original = row[group] if row[group] else "(missing)"
        return original if original in keep else "Other"
    return value, labels, {label: counts[label] for label in keep}, other_count


def font_configuration():
    from matplotlib import font_manager
    installed = {font.name: font.fname for font in font_manager.fontManager.ttflist}
    found = None if os.environ.get("PUBLICATION_RENDERER_DISABLE_CJK") == "1" else next((name for name in CJK_FONTS if name in installed), None)
    families = ([found] if found else []) + ["DejaVu Sans"]
    return found, families, installed.get(found) if found else None


def make_figure(rows, headers, numeric, target, group, x_column, profile, dpi, output, seed=9562):
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams.update({
        "font.family": "sans-serif", "font.size": 7.0, "axes.labelsize": 7.0,
        "axes.titlesize": 8.0, "xtick.labelsize": 7.0, "ytick.labelsize": 7.0,
        "legend.fontsize": 7.0, "lines.linewidth": 0.7, "axes.linewidth": 0.6,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "svg.hashsalt": "publication-renderer",
        "savefig.facecolor": "white", "axes.facecolor": "white",
    })
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib import image as mpimage
    cjk_font, families, cjk_path = font_configuration()
    matplotlib.rcParams["font.sans-serif"] = families
    width_mm, height_mm = (89, 72) if profile == "single" else (183, 84)
    n_panels = 1 if profile == "single" else 2
    figure, axes = plt.subplots(1, n_panels, figsize=(width_mm / 25.4, height_mm / 25.4), squeeze=False)
    axes = list(axes[0])
    panels, label_mapping, other_count = [], {}, 0
    rng_note = "固定间隔黄金比例抖动，无随机状态依赖"

    def axis_name(text, code):
        if not cjk_font and any(ord(char) > 127 for char in text):
            label_mapping[code] = text
            return code
        return text

    def tag(axis, text):
        axis.text(-0.16, 1.06, text, transform=axis.transAxes, fontweight="bold", fontsize=8, va="top")
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(width=0.6, length=2.5)

    def counts_panel(axis, labels, counts, colors, hatches, xlabel):
        positions = np.arange(len(labels))
        bars = axis.bar(positions, counts, color=colors, edgecolor="black", linewidth=0.6, width=0.72)
        for bar, hatch in zip(bars, hatches):
            bar.set_hatch(hatch)
        axis.set_xticks(positions, labels, rotation=35 if len(labels) > 4 else 0, ha="right" if len(labels) > 4 else "center")
        axis.set_ylabel("Count (n)")
        axis.set_xlabel(xlabel)
        axis.set_ylim(0, max(counts + [1]) * 1.22)
        for pos, count in zip(positions, counts):
            axis.text(pos, count, str(count), ha="center", va="bottom", fontsize=7)

    plotted = False
    if target and group:
        category_value, original_labels, _, other_count = collapse_categories(rows, group, target)
        available = [row for row in rows if row[target] != ""]
        raw_labels = []
        for label in original_labels:
            if any(category_value(row) == label for row in available):
                raw_labels.append(label)
        labels, label_mapping = display_labels(raw_labels, bool(cjk_font))
        axis = axes[0]
        summary = []
        for index, (raw, label) in enumerate(zip(raw_labels, labels)):
            selected = [row for row in available if category_value(row) == raw]
            values = np.array([float(row[target]) for row in selected], dtype=float)
            stats = describe(values)
            summary.append({"category": raw, **stats})
            positions = index + ((np.arange(values.size) * 0.61803398875) % 1.0 - 0.5) * 0.52
            axis.scatter(positions, values, s=20, marker=SHAPES[index % len(SHAPES)],
                         facecolor=COLORS[index % len(COLORS)], edgecolor="black", linewidth=0.6, alpha=0.88, zorder=2)
            if stats["ci95_normal_lower"] is not None:
                yerr = [[stats["mean"] - stats["ci95_normal_lower"]], [stats["ci95_normal_upper"] - stats["mean"]]]
            else:
                yerr = None
            axis.errorbar([index], [stats["mean"]], yerr=yerr, fmt=SHAPES[index % len(SHAPES)],
                          markersize=5.5, markerfacecolor="white", markeredgecolor="black",
                          ecolor="black", elinewidth=0.8, capsize=2.5, linewidth=0.8, zorder=3)
        axis.set_xticks(range(len(labels)), [f"{label}\nn={s['n']}" for label, s in zip(labels, summary)],
                        rotation=35 if len(labels) > 4 else 0, ha="right" if len(labels) > 4 else "center")
        axis.set_xlabel(axis_name(group, "GROUP"))
        axis.set_ylabel(axis_name(unit_label(target), "VALUE"))
        axis.set_title("Raw values; mean ± 95% normal CI (n>1)")
        axis.grid(axis="y", color="#D9D9D9", linewidth=0.6, zorder=0)
        tag(axis, "a")
        panels.append({"tag": "a", "kind": "grouped_raw_mean_ci", "x": group, "y": target,
                       "groups": summary, "jitter": rng_note})
        if n_panels > 1:
            counts = [s["n"] for s in summary]
            counts_panel(axes[1], labels, counts, COLORS[:len(labels)], HATCHES[:len(labels)], axis_name(group, "GROUP"))
            axes[1].set_title("Non-missing observations")
            tag(axes[1], "b")
            panels.append({"tag": "b", "kind": "group_counts", "x": group, "y": "count", "counts": dict(zip(raw_labels, counts))})
        plotted = True
    elif target and x_column:
        paired = [(float(row[x_column]), float(row[target])) for row in rows if row[x_column] != "" and row[target] != ""]
        x_values, y_values = zip(*paired) if paired else ([], [])
        axis = axes[0]
        axis.scatter(x_values, y_values, s=22, marker="o", facecolor=COLORS[0], edgecolor="black", linewidth=0.6)
        axis.set_xlabel(axis_name(unit_label(x_column), "X_VALUE"))
        axis.set_ylabel(axis_name(unit_label(target), "Y_VALUE"))
        axis.set_title(f"Paired observations (n={len(paired)})")
        axis.grid(color="#E0E0E0", linewidth=0.6)
        tag(axis, "a")
        panels.append({"tag": "a", "kind": "scatter", "x": x_column, "y": target, "n": len(paired)})
        plotted = True
    elif target:
        values = [float(row[target]) for row in rows if row[target] != ""]
        axis = axes[0]
        bins = min(12, max(5, int(math.ceil(math.sqrt(max(1, len(values)))))))
        axis.hist(values, bins=bins, color=COLORS[0], edgecolor="black", linewidth=0.6, hatch="//")
        axis.set_xlabel(axis_name(unit_label(target), "VALUE"))
        axis.set_ylabel("Count (n)")
        axis.set_title(f"Distribution (n={len(values)})")
        tag(axis, "a")
        panels.append({"tag": "a", "kind": "histogram", "x": target, "y": "count", "n": len(values), "bins": bins})
        plotted = True
    elif group:
        category_value, raw_labels, counts_map, other_count = collapse_categories(rows, group)
        labels, label_mapping = display_labels(raw_labels, bool(cjk_font))
        counts = [sum(category_value(row) == raw for row in rows) for raw in raw_labels]
        counts_panel(axes[0], labels, counts, COLORS[:len(labels)], HATCHES[:len(labels)], axis_name(group, "GROUP"))
        axes[0].set_title(f"Category counts (N={len(rows)})")
        tag(axes[0], "a")
        panels.append({"tag": "a", "kind": "category_counts", "x": group, "y": "count", "counts": dict(zip(raw_labels, counts))})
        plotted = True

    if plotted and n_panels > 1 and len(panels) == 1:
        axis = axes[1]
        selected = headers[:12]
        missing = [100.0 * sum(row[h] == "" for row in rows) / len(rows) for h in selected]
        positions = np.arange(len(selected))
        safe_headers, header_mapping = display_labels(selected, bool(cjk_font))
        label_mapping.update({f"COLUMN_{key}": value for key, value in header_mapping.items()})
        axis.barh(positions, missing, color=COLORS[2], edgecolor="black", linewidth=0.6, hatch="..")
        axis.set_yticks(positions, [h if len(h) <= 24 else h[:21] + "..." for h in safe_headers])
        axis.invert_yaxis()
        axis.set_xlabel("Missing values (%)")
        axis.set_xlim(0, max(100, max(missing + [0]) * 1.1))
        axis.set_title(f"Completeness by column (N={len(rows)})")
        tag(axis, "b")
        panels.append({"tag": "b", "kind": "missingness", "columns": selected, "missing_percent": missing})
    if not plotted:
        plt.close(figure)
        return None, [], {}, {"cjk_font": cjk_font, "cjk_path": cjk_path}

    if profile == "single":
        figure.subplots_adjust(left=0.18, right=0.97, bottom=0.27, top=0.85)
    else:
        figure.subplots_adjust(left=0.09, right=0.985, bottom=0.24, top=0.86, wspace=0.32)
    stem = "figure_01"
    exports, export_errors = [], []
    for suffix in ("png", "pdf", "svg"):
        path = output / f"{stem}.{suffix}"
        try:
            metadata = {"Software": "publication-renderer"} if suffix == "png" else {"Creator": "publication-renderer"}
            if suffix == "pdf":
                metadata.update({"CreationDate": None, "ModDate": None})
            if suffix == "svg":
                metadata["Date"] = None
            figure.savefig(path, dpi=dpi if suffix == "png" else None, metadata=metadata)
            exports.append(str(path.name))
        except Exception as exc:
            export_errors.append({"format": suffix, "error": f"{type(exc).__name__}: {exc}"})
    plt.close(figure)
    previews = []
    if (output / f"{stem}.png").is_file():
        try:
            array = mpimage.imread(output / f"{stem}.png")
            factor = max(1, int(round(dpi / 150)))
            small = array[::factor, ::factor].copy()
            preview = output / f"{stem}_preview_150dpi.png"
            mpimage.imsave(preview, small, dpi=150)
            gray = small[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
            gray_path = output / f"{stem}_grayscale_150dpi.png"
            mpimage.imsave(gray_path, gray, cmap="gray", dpi=150)
            previews.extend([preview.name, gray_path.name])
        except Exception as exc:
            export_errors.append({"format": "downsample", "error": f"{type(exc).__name__}: {exc}"})
    info = {"exports": exports, "previews": previews, "errors": export_errors,
            "width_mm": width_mm, "height_mm": height_mm, "dpi": dpi,
            "cjk_font": cjk_font, "cjk_path": cjk_path}
    return panels, exports, label_mapping, info | {"other_count": other_count}


def inspect_png(path, width_mm, minimum_dpi=300):
    result = {"file": path.name, "pass": False, "checks": {}}
    try:
        data = path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("PNG 签名无效")
        offset, dimensions, physical, crc_ok = 8, None, None, True
        while offset + 12 <= len(data):
            length = struct.unpack(">I", data[offset:offset + 4])[0]
            kind = data[offset + 4:offset + 8]
            body = data[offset + 8:offset + 8 + length]
            stored_crc = struct.unpack(">I", data[offset + 8 + length:offset + 12 + length])[0]
            crc_ok = crc_ok and (zlib.crc32(kind + body) & 0xFFFFFFFF) == stored_crc
            if kind == b"IHDR":
                dimensions = struct.unpack(">IIBBBBB", body)
            elif kind == b"pHYs":
                physical = struct.unpack(">IIB", body)
            offset += 12 + length
            if kind == b"IEND":
                break
        if dimensions is None:
            raise ValueError("缺少 IHDR")
        width, height = dimensions[:2]
        dpi_x = physical[0] * 0.0254 if physical and physical[2] == 1 else None
        dpi_y = physical[1] * 0.0254 if physical and physical[2] == 1 else None
        expected_min = int(width_mm / 25.4 * minimum_dpi * 0.98)
        checks = {
            "crc_valid": crc_ok, "pixel_width": width, "pixel_height": height,
            "expected_min_width_px": expected_min, "width_sufficient": width >= expected_min,
            "dpi_x": dpi_x, "dpi_y": dpi_y,
            "physical_dpi_metadata": dpi_x is not None and dpi_x >= minimum_dpi - 1 and dpi_y >= minimum_dpi - 1,
        }
        result["checks"] = checks
        result["pass"] = bool(crc_ok and checks["width_sufficient"] and checks["physical_dpi_metadata"])
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def inspect_pdf(path):
    result = {"file": path.name, "pass": False}
    try:
        raw = path.read_bytes()
        result.update({"pdf_header": raw.startswith(b"%PDF-"), "fontfile2_marker": b"/FontFile2" in raw,
                       "fontfile3_marker": b"/FontFile3" in raw, "truetype_marker": b"/TrueType" in raw,
                       "cid_fonttype2_marker": b"/CIDFontType2" in raw,
                       "embedded_font_marker": any(marker in raw for marker in (b"/FontFile2", b"/FontFile3"))})
        result["pass"] = bool(result["pdf_header"] and result["fontfile2_marker"] and result["embedded_font_marker"])
        if not result["pass"]:
            result["uncertainty"] = "PDF 为二进制且标记可能被压缩；需再用 pdffonts 或出版系统核验。"
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def inspect_svg(path):
    result = {"file": path.name, "pass": False}
    try:
        root = ElementTree.parse(path).getroot()
        texts = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "text"]
        content = ["".join(node.itertext()).strip() for node in texts]
        result.update({"root_is_svg": root.tag.rsplit("}", 1)[-1] == "svg", "text_elements": len(texts),
                       "nonempty_text_elements": sum(bool(x) for x in content), "live_text": any(content)})
        result["pass"] = bool(result["root_is_svg"] and result["live_text"])
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def caption_text(panels, info, target, group, label_mapping, report, export_ok):
    lines = ["# 图注", "", "**图 1｜输入数据的分布与样本量。**"]
    descriptions = []
    for panel in panels:
        if panel["kind"] == "grouped_raw_mean_ci":
            descriptions.append(f"**a** 按 `{panel['x']}` 分组的 `{panel['y']}` 原始观测；白色大符号表示均值，误差线为均值 ±1.96×标准误（正态近似 95% 区间），仅在 n>1 时计算。")
        elif panel["kind"] == "group_counts":
            descriptions.append("**b** 各组非缺失观测数；柱顶数字为 n。")
        elif panel["kind"] == "scatter":
            descriptions.append(f"**a** `{panel['x']}` 与 `{panel['y']}` 的成对非缺失观测（n={panel['n']}），未添加回归或因果暗示。")
        elif panel["kind"] == "histogram":
            descriptions.append(f"**a** `{panel['x']}` 的分布直方图（非缺失 n={panel['n']}，{panel['bins']} 个等宽箱）。")
        elif panel["kind"] == "category_counts":
            descriptions.append(f"**a** `{panel['x']}` 各类别计数（N={info.get('row_count', 'N')}）。")
        elif panel["kind"] == "missingness":
            descriptions.append(f"**b** 各列缺失比例，分母为清洗后全部 {info.get('row_count', 'N')} 行。")
    lines.extend(descriptions)
    has_hatching = any(panel["kind"] in {"group_counts", "category_counts", "histogram", "missingness"} for panel in panels)
    redundant = "不同点形与填充纹理" if has_hatching and target and group else ("填充纹理" if has_hatching and not group else "不同点形")
    lines.append(f"颜色采用 Okabe–Ito 调色板；类别同时使用{redundant}，因此灰度图仍保留冗余身份编码。未使用饼图或双纵轴。轴变量与已有单位来自输入列名；无 CJK 字体时使用代码映射，输入未提供的单位不作推断。")
    lines.append(f"成品尺寸 {info['width_mm']}×{info['height_mm']} mm；PNG 请求 {info['dpi']} dpi；基础文字 7 pt、轴线 0.6 pt、数据线 0.7 pt。PNG/PDF/SVG 导出预检：{'通过' if export_ok else '未完全通过，见 preflight.json'}。")
    if info.get("other_count"):
        lines.append(f"类别过多，仅显示计数最多的 7 类，其余 {info['other_count']} 类合并为 Other；合并仅用于绘图，cleaned_data.csv 保留原类别。")
    if label_mapping:
        lines.append("未检测到可用 CJK 字体，为避免豆腐块，图内非 ASCII 标签替换为英文代码：" + "；".join(f"{k}={v}" for k, v in label_mapping.items()) + "。此替换带来标签可读性不确定性，原始中文保留在本图注与数据表中。")
    elif info.get("cjk_font"):
        lines.append(f"检测到 CJK 字体 `{info['cjk_font']}`；若出版环境替换字体，仍需重新检查字形与嵌入。")
    else:
        lines.append("未检测到 CJK 字体；图内固定使用英文，中文说明仅保留在图注中。")
    if target:
        lines.append(f"主要数值变量为 `{target}`；描述统计为样本标准差（ddof=1）。小样本区间未使用 t 分布校正，解释时存在覆盖率不确定性。")
    if group:
        lines.append(f"分组变量为 `{group}`；缺失数值按各面板所需变量成对/逐变量排除，不进行插补。")
    return "\n\n".join(lines) + "\n"


def run(case, input_dir, output, profile_override=None, dpi_override=None):
    import numpy as np
    import matplotlib
    output.mkdir(parents=True, exist_ok=True)
    settings = case.get("render", {}) if isinstance(case.get("render"), dict) else {}
    profile = profile_override or settings.get("column_profile") or case.get("column_profile") or "double"
    if profile not in {"single", "double"}:
        profile = "double"
    dpi = int(dpi_override or settings.get("dpi") or case.get("dpi") or 600)
    dpi = max(300, min(1200, dpi))
    task_path = input_dir / "task.md" if input_dir.is_dir() else input_dir.parent / "task.md"
    task = read_text(task_path) if task_path.is_file() else str(case.get("task", ""))
    case_path = Path(str(case.get("__case_path", ""))) if case.get("__case_path") else None
    paths = discover(input_dir, case_path)
    candidates, sources, read_errors = [], [], []
    for path in paths:
        try:
            rows, extra = read_dataset(path)
            if not rows:
                read_errors.append({"file": str(path), "issue": "未发现可用的表格记录"})
                continue
            cleaned, headers, report, numeric, _ = clean(rows)
            if not cleaned or not headers:
                read_errors.append({"file": str(path), "issue": "记录为空或无表头"})
                continue
            candidates.append((len(cleaned), len(numeric), str(path), rows, cleaned, headers, report, numeric))
            sources.append({"file": str(path), "sha256": sha256(path), "rows": len(rows), **extra})
        except Exception as exc:
            read_errors.append({"file": str(path), "issue": f"{type(exc).__name__}: {exc}"})
    if not candidates:
        preflight = {"status": "fail", "reason": "没有可分析的数据"}
        json_dump(output / "preflight.json", preflight)
        return {
            "case_id": case.get("case_id", "unable_to_determine"), "status": "unable_to_determine",
            "summary": "自动发现范围内没有可分析的 CSV、TSV、JSON 或 SQLite 表格记录。",
            "figures": [], "artifacts": ["preflight.json", "result.json"], "tables": [], "statistics": {},
            "sources": sources, "uncertainty": [str(x) for x in read_errors] or ["未发现输入数据。"],
            "changes": ["已扫描输入；未伪造统计或图形。"], "preflight": preflight,
            "cleaning": {}, "figure_spec": {}, "run_manifest": {}, "analysis": {}, "findings": [],
            "caption_text": "",
        }
    _, _, _, raw_rows, rows, headers, report, numeric = max(candidates, key=lambda x: (x[0], x[1], x[2]))
    selected_source = max(candidates, key=lambda x: (x[0], x[1], x[2]))[2]
    primary = next(s for s in sources if s["file"] == selected_source)
    target, group, x_column = choose_columns(rows, headers, numeric, task)
    missing_total = sum(report["missing_by_column"].values())
    report["selected_source"] = selected_source
    report["other_readable_sources_not_analyzed"] = [s["file"] for s in sources if s["file"] != selected_source]
    write_csv(output / "cleaned_data.csv", rows, headers)
    json_dump(output / "cleaning_report.json", report)

    numeric_stats = {}
    for column in numeric:
        if column == group:
            continue
        values = [float(row[column]) for row in rows if row[column] != ""]
        numeric_stats[column] = describe(values)
        numeric_stats[column]["missing"] = report["missing_by_column"][column]
    categorical_stats = {}
    for column in headers:
        if column not in numeric or column == group:
            counts = Counter(row[column] if row[column] else "(missing)" for row in rows)
            categorical_stats[column] = {"n_nonempty": len(rows) - counts.get("(missing)", 0),
                                         "unique_including_missing": len(counts),
                                         "counts": dict(sorted(counts.items()))}
    stats_rows = []
    stat_headers = ["column", "n", "missing", "mean", "std_sample", "sem", "ci95_normal_lower", "ci95_normal_upper", "min", "q1", "median", "q3", "max"]
    for column, values in numeric_stats.items():
        stats_rows.append({"column": column, **{key: values.get(key) for key in stat_headers if key != "column"}})
    write_csv(output / "numeric_stats.csv", stats_rows, stat_headers)
    category_rows = [{"column": column, "category": cat, "count": count}
                     for column, values in categorical_stats.items() for cat, count in values["counts"].items()]
    write_csv(output / "categorical_stats.csv", category_rows, ["column", "category", "count"])
    group_rows = []
    if target and group:
        groups = sorted({row[group] if row[group] else "(missing)" for row in rows})
        for category in groups:
            values = [float(row[target]) for row in rows if (row[group] if row[group] else "(missing)") == category and row[target] != ""]
            stat = describe(values)
            group_rows.append({"group_column": group, "category": category, "value_column": target, **stat})
        write_csv(output / "group_stats.csv", group_rows,
                  ["group_column", "category", "value_column"] + [h for h in stat_headers if h not in {"column", "missing"}])
    else:
        write_csv(output / "group_stats.csv", [], ["group_column", "category", "value_column", "n", "mean", "std_sample", "sem"])

    panels, exports, label_mapping, info = make_figure(rows, headers, numeric, target, group, x_column, profile, dpi, output)
    info["row_count"] = len(rows)
    checks = {}
    if (output / "figure_01.png").is_file():
        checks["png"] = inspect_png(output / "figure_01.png", info["width_mm"])
    if (output / "figure_01.pdf").is_file():
        checks["pdf"] = inspect_pdf(output / "figure_01.pdf")
    if (output / "figure_01.svg").is_file():
        checks["svg"] = inspect_svg(output / "figure_01.svg")
    expected = {"png", "pdf", "svg"}
    export_ok = expected.issubset(checks) and all(checks[key]["pass"] for key in expected)
    preflight = {
        "status": "pass" if export_ok else "fail", "physical_size": {"width_mm": info["width_mm"], "height_mm": info["height_mm"]},
        "minimums": {"png_dpi": 300, "font_pt": 7, "line_pt": 0.6},
        "font": {"family": (f"{info['cjk_font']} + DejaVu Sans" if info.get("cjk_font") else "DejaVu Sans"),
                 "cjk_detected": info.get("cjk_font"), "cjk_path": info.get("cjk_path"),
                 "pdf_requested_fonttype": 42, "svg_requested_live_text": True},
        "exports": checks, "export_errors": info["errors"], "downsample_previews": info.get("previews", []),
        "manual_visual_qa_still_required": True,
    }
    json_dump(output / "preflight.json", preflight)
    figure_spec = {
        "figure_id": "figure_01", "title": "Distribution and sample size", "seed": 9562,
        "profile": profile, "physical_size_mm": {"width": info["width_mm"], "height": info["height_mm"]},
        "fonts_pt": {"base": 7, "title": 8, "panel_tag": 8}, "lines_pt": {"axes": 0.6, "data": 0.7},
        "palette": {"name": "Okabe-Ito", "hex": COLORS}, "redundant_encoding": {"markers": SHAPES, "hatches": HATCHES},
        "panels": panels, "axis_units": "输入列名中的单位原样保留；无 CJK 字体时以代码映射，未提供单位时不推断。", 
        "error_definition": "mean ± 1.96 * sample standard error; n<=1: unavailable",
        "colorbar": None, "pie_chart": False, "dual_axis": False,
        "category_label_mapping": label_mapping, "exports": exports,
    }
    json_dump(output / "figure_spec.json", figure_spec)
    caption = caption_text(panels, info, target, group, label_mapping, rows, export_ok)
    (output / "caption.md").write_text(caption, encoding="utf-8")
    code_dir = output / "code"
    code_dir.mkdir(exist_ok=True)
    for name in ("run_case.py", "publication.py"):
        source = Path(__file__).with_name(name)
        if source.is_file():
            shutil.copyfile(source, code_dir / name)
    uncertainties = list(info["errors"])
    if read_errors:
        uncertainties.extend(f"部分输入未使用：{item}" for item in read_errors)
    if report["other_readable_sources_not_analyzed"]:
        uncertainties.append("存在多个可读数据表；仅分析记录数最多（并列时数值列较多）的主表，其余来源已列出。")
    if missing_total:
        uncertainties.append(f"清洗后共有 {missing_total} 个缺失单元格；未插补，统计分母随变量改变。")
    small = [column for column, values in numeric_stats.items() if values["n"] < 20]
    if small:
        uncertainties.append("小样本（非缺失 n<20）：" + ", ".join(small) + "；区间为正态近似，不能过度解释。")
    if info.get("other_count"):
        uncertainties.append(f"图中 {info['other_count']} 个低频类别合并为 Other，原始数据未合并。")
    if label_mapping:
        uncertainties.append("无 CJK 字体，图内非 ASCII 类别已替换为代码；映射见 caption.md 和 figure_spec.json。")
    changes = [
        f"自动发现 {len(paths)} 个候选数据文件，读取 {len(sources)} 个；主表 {selected_source}。",
        f"原始 {len(raw_rows)} 行；移除完全重复 {report['duplicate_rows_removed']} 行；保留 {len(rows)} 行。",
        f"识别 {len(numeric)} 个数值列与 {len(headers)-len(numeric)} 个分类列；无效数值转缺失 {sum(report['invalid_numeric_coerced_to_missing'].values())} 个。",
        "生成描述统计、分组统计、清洗数据、可编辑复现代码、独立中文图注与三种出版格式。",
        "执行 PNG 像素/DPI/CRC、PDF 字体标记、SVG 活体文字及 150 dpi 缩图/灰度检查。",
    ]
    artifacts = sorted(p.name for p in output.iterdir() if p.is_file() and p.suffix in {".png", ".pdf", ".svg", ".json", ".md"})
    tables = ["cleaned_data.csv", "numeric_stats.csv", "categorical_stats.csv", "group_stats.csv"]
    artifacts.extend(["code/run_case.py", "code/publication.py"])
    manifest = {
        "case_id": case.get("case_id", "unable_to_determine"), "skill": "publication-renderer",
        "entrypoint": "python3 code/run_case.py --case /input/case.json --input /input --output /app/output",
        "seed": 9562, "deterministic_layout": True, "versions": {"python": sys.version.split()[0], "numpy": np.__version__, "matplotlib": matplotlib.__version__},
        "profile": profile, "dpi": dpi, "primary_source": primary,
        "selected_columns": {"target": target, "group": group, "x": x_column},
        "input_sources": sources, "outputs": {}, "read_errors": read_errors,
    }
    for relative in sorted(set(artifacts + tables)):
        if relative in {"result.json", "run_manifest.json"}:
            continue  # 两者在本清单之后仍会更新，避免记录必然过期的自指哈希。
        path = output / relative
        if path.is_file():
            manifest["outputs"][relative] = {"sha256": sha256(path), "bytes": path.stat().st_size}
    json_dump(output / "run_manifest.json", manifest)
    if "run_manifest.json" not in artifacts:
        artifacts.append("run_manifest.json")
    summary = f"已分析 {len(rows)} 行、{len(headers)} 列；主要数值变量 {target or '无数值变量'}，分组变量 {group or '无合适分组'}。三种格式导出预检{'通过' if export_ok else '未完全通过'}。"
    findings = []
    for column, stat in numeric_stats.items():
        findings.append(f"{column}: n={stat['n']}, mean={stat['mean']:.6g}, sample SD={stat['std_sample'] if stat['std_sample'] is not None else 'NA'}")
    if not findings:
        findings.append(f"分类数据统计完成，共 {len(rows)} 行；无数值均值可报告。")
    status = "success" if export_ok else "partial"
    analysis = {"cleaning": report, "statistics": numeric_stats, "categorical_statistics": categorical_stats,
                "figure_spec": figure_spec, "preflight": preflight}
    return {
        "case_id": case.get("case_id", "unable_to_determine"), "status": status, "summary": summary,
        "figures": [{"id": "figure_01", "files": exports, "caption": "caption.md", "spec": "figure_spec.json"}],
        "artifacts": sorted(set(artifacts)), "tables": tables,
        "statistics": {"n_rows": len(rows), "numeric": numeric_stats, "categorical": categorical_stats},
        "sources": sources, "uncertainty": uncertainties, "changes": changes,
        "cleaning": report, "preflight": preflight, "figure_spec": figure_spec, "run_manifest": manifest,
        "analysis": analysis, "findings": findings, "caption_text": caption,
    }
