#!/usr/bin/env python3
"""通用、无预置答案的数据审计、统计、绘图与来源账本生成器。"""
import os
import sys
sys.dont_write_bytecode = True
import csv
import copy
import hashlib
import io
import json
import math
import re
import shutil
import sqlite3
import subprocess
import struct
import traceback
from collections import Counter
from pathlib import Path

MISSING = {"", "na", "n/a", "nan", "null", "none"}
CLASS_HINTS = ("class", "target", "label", "species", "category", "cultivar", "variety", "类别", "分类", "物种", "品种")
REGRESSION_HINTS = ("regression", "strength", "response", "outcome", "回归", "强度", "响应", "预测")
ARTIFACT_EXTS = (".md", ".json", ".csv", ".png", ".pdf", ".svg", ".py")
EXPORT_AUDIT = []
LAYOUT_AUDIT = []
MARK_COUNTER = [0]


def dump_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def is_missing(v):
    return v is None or (isinstance(v, float) and not math.isfinite(v)) or (isinstance(v, str) and v.strip().lower() in MISSING)


def as_number(v):
    if is_missing(v) or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    if isinstance(v, str):
        try:
            x = float(v.strip())
            return x if math.isfinite(x) else None
        except ValueError:
            return None
    return None


def clean_text(v):
    if is_missing(v):
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def value_key(v):
    if is_missing(v):
        return "missing:"
    if isinstance(v, bool):
        return "bool:true" if v else "bool:false"
    n = as_number(v)
    if n is not None:
        return "number:" + repr(n)
    return "value:" + clean_text(v)


def read_text(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return Path(path).read_text(encoding=enc)
        except UnicodeDecodeError:
            pass
    raise ValueError("无法用 UTF-8/GB18030 解码")


def read_delimited(path):
    text = read_text(path)
    if not text.strip():
        raise ValueError("空文件")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel_tab if Path(path).suffix.lower() == ".tsv" else csv.excel
    # 仅当前两行在同一列都为数值时推断无表头；纯文本首行保守地当作表头。
    sample = list(csv.reader(io.StringIO(text), dialect=dialect))
    headerless = False
    if len(sample) >= 2:
        width = min(len(sample[0]), len(sample[1]))
        headerless = any(as_number(sample[0][j]) is not None and as_number(sample[1][j]) is not None for j in range(width))
    if headerless:
        fields = ["column_%d" % (j + 1) for j in range(len(sample[0]))]
        rows = list(csv.DictReader(io.StringIO(text), fieldnames=fields, dialect=dialect))
    else:
        rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    if not rows or not rows[0]:
        raise ValueError("没有数据行或表头")
    return rows


def read_json_rows(path):
    text = read_text(path)
    if path.suffix.lower() in (".jsonl", ".ndjson"):
        obj = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        obj = json.loads(text)
    if isinstance(obj, dict):
        for key in ("records", "data", "rows", "items"):
            if isinstance(obj.get(key), list):
                obj = obj[key]
                break
        else:
            if obj and all(isinstance(v, list) for v in obj.values()):
                keys = list(obj)
                if len({len(obj[k]) for k in keys}) == 1:
                    obj = [{k: obj[k][i] for k in keys} for i in range(len(obj[keys[0]]))]
            if isinstance(obj, dict):
                obj = [obj]
    if not isinstance(obj, list) or not obj:
        raise ValueError("JSON 不是非空记录数组/列数组")
    return [(r if isinstance(r, dict) else {"value": r}) for r in obj]


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def sqlite_tables(path):
    uri = "file:" + str(Path(path).resolve()).replace("?", "%3f").replace("#", "%23") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        answer = []
        for table in names:
            try:
                cur = con.execute("SELECT rowid AS __sqlite_rowid__, * FROM %s ORDER BY rowid" % quote_identifier(table))
                uses_rowid = True
            except sqlite3.DatabaseError:
                cur = con.execute("SELECT * FROM %s" % quote_identifier(table))
                uses_rowid = False
            names2 = [x[0] for x in cur.description]
            raw = cur.fetchall()
            rows = []
            rowids = []
            for i, vals in enumerate(raw, 1):
                d = dict(zip(names2, vals))
                rid = d.pop("__sqlite_rowid__", None) if uses_rowid else None
                rowids.append("sqlite-rowid-%s" % rid if uses_rowid else "row-%06d" % i)
                rows.append(d)
            if rows:
                answer.append((table, rows, rowids))
        return answer
    finally:
        con.close()


def safe_name(text):
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("._") or "dataset"
    return stem[:70] + "-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def discover(input_dir, case, errors):
    root = Path(input_dir)
    datasets = []
    files = sorted(p for p in root.rglob("*") if p.is_file())
    for path in files:
        rel = path.relative_to(root).as_posix()
        ext = path.suffix.lower()
        if rel == "case.json" or ext in (".metadata", ".schema") or rel.endswith((".metadata.json", ".schema.json")):
            continue
        try:
            if ext in (".csv", ".tsv", ".txt", ".data"):
                rows = read_delimited(path)
                datasets.append(make_dataset(path, rel, "csv" if ext != ".tsv" else "tsv", None, rows, None, case))
            elif ext in (".json", ".jsonl", ".ndjson"):
                rows = read_json_rows(path)
                datasets.append(make_dataset(path, rel, "json", None, rows, None, case))
            elif ext in (".sqlite", ".sqlite3", ".db"):
                for table, rows, rowids in sqlite_tables(path):
                    datasets.append(make_dataset(path, rel, "sqlite", table, rows, rowids, case))
        except Exception as exc:
            if ext in (".csv", ".tsv", ".txt", ".data", ".json", ".jsonl", ".ndjson", ".sqlite", ".sqlite3", ".db"):
                errors.append({"source_file": rel, "error": str(exc), "action": "跳过不可解析数据源"})
    return datasets


def metadata_for(rel, table, case, input_dir, source_path):
    merged = {}
    sidecars = [Path(str(source_path) + ".metadata.json"), Path(source_path).with_suffix(".metadata.json")]
    for p in sidecars:
        if p.exists() and p.is_file():
            try:
                obj = json.loads(read_text(p))
                merged.update(obj.get("columns", obj))
                if isinstance(obj.get("units"), dict):
                    for k, v in obj["units"].items():
                        merged[k] = {"unit": v}
            except Exception:
                pass
    top = case.get("column_metadata", {}) if isinstance(case, dict) else {}
    if isinstance(top, dict):
        candidates = [top]
        for key in (rel, Path(rel).stem, table):
            if key and isinstance(top.get(key), dict):
                candidates.insert(0, top[key])
        for obj in reversed(candidates):
            for k, v in obj.items():
                if isinstance(v, dict) and ("unit" in v or "description" in v):
                    merged[k] = v
                elif isinstance(v, (str, int, float)):
                    merged[k] = {"unit": str(v)}
    units = case.get("units", {}) if isinstance(case, dict) else {}
    if isinstance(units, dict):
        for k, v in units.items():
            if isinstance(v, (str, int, float)):
                merged.setdefault(k, {})["unit"] = str(v)
    return merged


def make_dataset(path, rel, kind, table, rows, rowids, case):
    columns = []
    for row in rows:
        for key in row:
            key = str(key)
            if key not in columns:
                columns.append(key)
    normalized = [{str(k): v for k, v in row.items()} for row in rows]
    identity = rel + ("::" + table if table else "")
    return {
        "id": safe_name(identity), "identity": identity, "path": Path(path), "source_file": rel,
        "kind": kind, "table": table, "sha256": sha256(path), "bytes": Path(path).stat().st_size,
        "rows": normalized, "columns": columns, "row_ids": rowids or ["row-%06d" % i for i in range(1, len(rows) + 1)],
        "metadata": metadata_for(rel, table, case, path.parent, path), "colinfo": {}
    }


def inspect_columns(ds):
    for col in ds["columns"]:
        vals = [r.get(col) for r in ds["rows"]]
        numeric, text, missing, booleans = [], [], [], []
        raw_types = Counter()
        for i, v in enumerate(vals):
            raw_types[type(v).__name__] += 1
            if is_missing(v):
                missing.append(ds["row_ids"][i])
            elif isinstance(v, bool):
                booleans.append(ds["row_ids"][i])
            elif as_number(v) is not None:
                numeric.append(i)
            else:
                text.append(i)
        is_numeric = len(numeric) >= 2
        unique = len({value_key(v) for v in vals if not is_missing(v)})
        integer_like = is_numeric and all(float(as_number(vals[i])).is_integer() for i in numeric)
        ds["colinfo"][col] = {"numeric": is_numeric, "integer_like": integer_like, "numeric_indices": numeric,
                              "text_indices": text, "missing_ids": missing, "bool_ids": booleans,
                              "raw_types": dict(raw_types), "unique": unique,
                              "unit": ds["metadata"].get(col, {}).get("unit") if isinstance(ds["metadata"].get(col), dict) else None}


def audit(ds):
    issues = []
    n = len(ds["rows"])
    for col in ds["columns"]:
        info = ds["colinfo"][col]
        if info["missing_ids"]:
            issues.append(issue(ds, col, "missing", len(info["missing_ids"]), info["missing_ids"], "原值保留；统计按各指标规则排除缺失"))
        nonmissing = n - len(info["missing_ids"])
        present_types = int(bool(info["numeric_indices"])) + int(bool(info["text_indices"])) + int(bool(info["bool_ids"]))
        if present_types > 1:
            ids = [ds["row_ids"][i] for i in info["text_indices"]] + info["bool_ids"]
            issues.append(issue(ds, col, "mixed_types", len(ids), ids, json.dumps(info["raw_types"], ensure_ascii=False) + "；仅可转换的有限数值进入数值统计"))
    signatures = {}
    for i, row in enumerate(ds["rows"]):
        sig = json.dumps([value_key(row.get(c)) for c in ds["columns"]], ensure_ascii=False)
        signatures.setdefault(sig, []).append(ds["row_ids"][i])
    for ids in signatures.values():
        if len(ids) > 1:
            issues.append(issue(ds, None, "duplicate_full_row", len(ids), ids, "完整行重复；只标记，不删除"))
    outliers = {c: [] for c in ds["columns"]}
    for col in ds["columns"]:
        info = ds["colinfo"][col]
        if not info["numeric"] or len(info["numeric_indices"]) < 4:
            continue
        vals = [as_number(ds["rows"][i].get(col)) for i in info["numeric_indices"]]
        q1, q3 = np.percentile(np.asarray(vals, dtype=float), [25, 75])
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        ids, flagged = [], []
        for i, v in zip(info["numeric_indices"], vals):
            if v < lo or v > hi:
                ids.append(ds["row_ids"][i])
                outliers[col].append(ds["row_ids"][i])
                flagged.append({"row_id": ds["row_ids"][i], "value": v})
        if ids:
            issues.append(issue(ds, col, "iqr_outlier", len(ids), ids, json.dumps({"q1": q1, "q3": q3, "lower_fence": lo, "upper_fence": hi, "values": flagged}, ensure_ascii=False) + "；只标记，不删除"))
    return issues, outliers, signatures


def issue(ds, col, kind, count, ids, detail):
    return {"dataset_id": ds["id"], "source_file": ds["source_file"], "table": ds["table"], "column": col,
            "issue": kind, "count": count, "row_ids": ";".join(ids), "detail": detail}


def base_stat(ds, col, indices, computation):
    return {"dataset_id": ds["id"], "source_file": ds["source_file"], "sha256": ds["sha256"], "table": ds["table"],
            "column": col, "filter": "指定行中可转换为有限数值；非缺失、非布尔；不删除重复或IQR异常值",
            "row_ids": [ds["row_ids"][i] for i in indices], "computation": computation}


def numeric_summary(ds, col):
    idx = ds["colinfo"][col]["numeric_indices"]
    x = np.asarray([as_number(ds["rows"][i].get(col)) for i in idx], dtype=float)
    ans = base_stat(ds, col, idx, "numpy mean/std(ddof=1)/min/percentile(linear)/max")
    ans.update({"unit": ds["colinfo"][col]["unit"], "n": int(x.size), "missing_n": len(ds["rows"]) - int(x.size)})
    if x.size:
        ans.update({"mean": float(np.mean(x)), "std": float(np.std(x, ddof=1)) if x.size > 1 else None,
                    "min": float(np.min(x)), "q1": float(np.percentile(x, 25)), "median": float(np.percentile(x, 50)),
                    "q3": float(np.percentile(x, 75)), "max": float(np.max(x))})
    return ans


def categorical_frequency(ds, col):
    groups = {}
    for i, row in enumerate(ds["rows"]):
        label = "__MISSING__" if is_missing(row.get(col)) else clean_text(row.get(col))
        groups.setdefault(label, []).append(ds["row_ids"][i])
    return [{"dataset_id": ds["id"], "source_file": ds["source_file"], "sha256": ds["sha256"], "table": ds["table"],
             "column": col, "category": k, "count": len(ids), "fraction": len(ids) / len(ds["rows"]), "row_ids": ids,
             "filter": "全部原始行；空值统一显示为 __MISSING__", "computation": "count / all rows"} for k, ids in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))]


def choose_group(ds, task):
    candidates = []
    for col in ds["columns"]:
        info = ds["colinfo"][col]
        if 2 <= info["unique"] <= 20 and (info["text_indices"] or info["bool_ids"] or (info["integer_like"] and info["unique"] < len(ds["rows"]))):
            score = 0
            if col.lower() in task.lower():
                score += 100
            if any(h in col.lower() for h in CLASS_HINTS):
                score += 30
            if any(h in task.lower() for h in CLASS_HINTS + ("classification", "分类")):
                score += 10
            candidates.append((score, info["unique"], -ds["columns"].index(col), col))
    if not candidates:
        return None, "没有2–20个水平的低基数类别/整数列；不做人为分组"
    candidates.sort(reverse=True)
    chosen = candidates[0]
    regression = any(h in task.lower() for h in REGRESSION_HINTS)
    explicitly_named = chosen[3].lower() in task.lower()
    if regression and not explicitly_named and chosen[0] < 30:
        return None, "任务为回归且未发现自然类别列；不做人为分组"
    return chosen[3], "按任务文本提及、类别语义、低基数与原始列顺序确定"


def choose_target(ds, task):
    numeric = [c for c in ds["columns"] if ds["colinfo"][c]["numeric"]]
    mentioned = [c for c in numeric if c.lower() in task.lower() and any(h in task.lower() for h in REGRESSION_HINTS)]
    if mentioned:
        return mentioned[-1]
    scored = []
    for i, col in enumerate(numeric):
        score = 20 if any(h in col.lower() for h in ("strength", "target", "response", "outcome", "强度", "响应")) else 0
        scored.append((score, i, col))
    scored.sort(reverse=True)
    return scored[0][2] if numeric and any(h in task.lower() for h in REGRESSION_HINTS) else None


def compute_statistics(ds, task):
    numeric, categorical, grouped, correlations = [], [], [], []
    numcols = [c for c in ds["columns"] if ds["colinfo"][c]["numeric"]]
    for col in numcols:
        numeric.append(numeric_summary(ds, col))
    group, reason = choose_group(ds, task)
    catcols = [c for c in ds["columns"] if ds["colinfo"][c]["text_indices"] or ds["colinfo"][c]["bool_ids"]]
    if group and group not in catcols:
        catcols.append(group)
    for col in catcols:
        categorical.extend(categorical_frequency(ds, col))
    if group:
        labels = {i: clean_text(ds["rows"][i].get(group)) for i in range(len(ds["rows"]))}
        for level in sorted(set(labels.values())):
            for col in numcols:
                idx = [i for i in ds["colinfo"][col]["numeric_indices"] if labels[i] == level]
                if not idx:
                    continue
                st = base_stat(ds, col, idx, "按 %s=%s 分组；numpy count/mean/std(ddof=1)/median/min/max" % (group, level))
                x = np.asarray([as_number(ds["rows"][i].get(col)) for i in idx], dtype=float)
                st.update({"group_column": group, "group_value": level, "n": len(idx), "mean": float(np.mean(x)),
                           "std": float(np.std(x, ddof=1)) if len(idx) > 1 else None, "median": float(np.median(x)),
                           "min": float(np.min(x)), "max": float(np.max(x))})
                grouped.append(st)
    for ai, a in enumerate(numcols):
        for b in numcols[ai + 1:]:
            idx = sorted(set(ds["colinfo"][a]["numeric_indices"]).intersection(ds["colinfo"][b]["numeric_indices"]))
            x = np.asarray([as_number(ds["rows"][i].get(a)) for i in idx], dtype=float)
            y = np.asarray([as_number(ds["rows"][i].get(b)) for i in idx], dtype=float)
            st = base_stat(ds, a, idx, "Pearson；两列均为有限数值的pairwise-complete行；numpy.corrcoef")
            st.update({"column_b": b, "n": len(idx)})
            if len(idx) >= 2 and np.std(x) > 0 and np.std(y) > 0:
                st["pearson_r"] = float(np.corrcoef(x, y)[0, 1])
            else:
                st.update({"pearson_r": None, "reason": "有效行少于2或至少一列常数"})
            correlations.append(st)
    return {"dataset_id": ds["id"], "source_file": ds["source_file"], "table": ds["table"], "sha256": ds["sha256"],
            "n_rows": len(ds["rows"]), "group_column": group, "group_reason": reason, "numeric_summary": numeric,
            "categorical_frequencies": categorical, "grouped_statistics": grouped, "correlations": correlations}


def rows_for_ids(ds, ids):
    mapping = dict(zip(ds["row_ids"], ds["rows"]))
    return [mapping[x] for x in ids]


def cross_checks(datasets):
    answers = []
    tabular = [d for d in datasets if d["kind"] != "sqlite"]
    sql = [d for d in datasets if d["kind"] == "sqlite"]
    for a in tabular:
        for b in sql:
            same_name = Path(a["source_file"]).stem.lower() == str(b["table"]).lower()
            sig_a = (a["columns"], [[value_key(r.get(c)) for c in a["columns"]] for r in a["rows"]])
            sig_b_cols = [c for c in a["columns"] if c in b["columns"]]
            exact = sig_b_cols == a["columns"] == b["columns"] and len(a["rows"]) == len(b["rows"]) and sig_a[1] == [[value_key(r.get(c)) for c in b["columns"]] for r in b["rows"]]
            if not same_name and not exact:
                continue
            mismatch = None
            if not exact and a["columns"] == b["columns"] and len(a["rows"]) == len(b["rows"]):
                mismatch = sum(value_key(ra.get(c)) != value_key(rb.get(c)) for ra, rb in zip(a["rows"], b["rows"]) for c in a["columns"])
            answers.append({"file_a": a["source_file"], "file_b": b["source_file"], "table_b": b["table"],
                            "sha256_a": a["sha256"], "sha256_b": b["sha256"], "exact_logical_match": exact,
                            "cell_mismatch_count": mismatch,
                            "note": "相同逻辑内容不代表原始字节哈希相同" if exact else "同名候选快照不完全一致；需人工确认，未合并或覆盖"})
    return answers


def visible_text_violations(fig):
    """Measure actual renderer text bounds, not estimated character counts."""
    engine = fig.get_layout_engine()
    if engine is not None:
        engine.execute(fig)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    width, height = fig.canvas.get_width_height()
    violations, sizes = [], []
    clipped_ticks = set()
    for ax in fig.axes:
        for axis, limits in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            lo, hi = sorted(limits)
            for tick in axis.get_major_ticks():
                if tick.get_loc() < lo or tick.get_loc() > hi:
                    clipped_ticks.add(id(tick.label1)); clipped_ticks.add(id(tick.label2))
    for text in fig.findobj(match=lambda artist: hasattr(artist, "get_text") and hasattr(artist, "get_fontsize")):
        if id(text) in clipped_ticks or not text.get_visible() or not text.get_text().strip():
            continue
        sizes.append(float(text.get_fontsize()))
        box = text.get_window_extent(renderer=renderer)
        if box.x0 < -1 or box.y0 < -1 or box.x1 > width + 1 or box.y1 > height + 1:
            violations.append({"text": text.get_text(), "bbox_px": [round(v, 2) for v in (box.x0, box.y0, box.x1, box.y1)],
                               "canvas_px": [width, height]})
    return violations, min(sizes) if sizes else 0.0


def png_metadata(path):
    raw = Path(path).read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("不是有效PNG")
    width, height = struct.unpack(">II", raw[16:24])
    dpi, offset = None, 8
    while offset < len(raw):
        length = struct.unpack(">I", raw[offset:offset + 4])[0]
        kind = raw[offset + 4:offset + 8]
        payload = raw[offset + 8:offset + 8 + length]
        if kind == b"pHYs":
            x, y, unit = struct.unpack(">IIB", payload)
            if unit == 1:
                dpi = x * 0.0254
            break
        offset += length + 12
    return width, height, dpi


def ensure_mark_ids(marks, stem):
    for mark in marks:
        if "gid" not in mark:
            MARK_COUNTER[0] += 1
            mark["mark_id"] = "%s-mark-%03d" % (stem, MARK_COUNTER[0])
            mark["gid"] = "mark-%03d" % MARK_COUNTER[0]


def save_figure(fig, out, stem, figure_id, marks):
    ensure_mark_ids(marks, stem)
    if marks and len(fig.axes) == 1:
        fig.axes[0].set_gid(marks[0]["gid"])
    try:
        fig.set_layout_engine("constrained")
    except RuntimeError:
        # A colorbar was created after its parent layout engine.
        pass
    paths = {}
    for ext in ("png", "pdf", "svg"):
        path = out / "figures" / (stem + "." + ext)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Fixed dimensions preserve publication width; fixed metadata and SVG
        # hash salt make repeated renders byte-identical.
        kwargs = {"metadata": None}
        if ext == "png":
            kwargs = {"dpi": 300, "metadata": {"Software": "visual-provenance"}}
        elif ext == "pdf":
            kwargs = {"metadata": {"Title": figure_id, "Creator": "visual-provenance", "Producer": "visual-provenance", "CreationDate": None, "ModDate": None}}
        elif ext == "svg":
            kwargs = {"metadata": {"Date": None, "Creator": "visual-provenance"}}
        fig.savefig(path, **kwargs)
        paths[ext] = path.relative_to(out).as_posix()
    # savefig executes the final layout pass; audit that actual final state.
    violations, minimum_font = visible_text_violations(fig)
    png_w, png_h, dpi = png_metadata(out / paths["png"])
    svg = (out / paths["svg"]).read_text(encoding="utf-8")
    pdf = (out / paths["pdf"]).read_bytes()
    EXPORT_AUDIT.append({"figure_id": figure_id, "width_mm": round(fig.get_figwidth() * 25.4, 4),
                         "height_mm": round(fig.get_figheight() * 25.4, 4), "png_pixels": [png_w, png_h],
                         "png_dpi": round(dpi, 4) if dpi else 0.0, "svg_live_text": "<text" in svg,
                         "pdf_embedded_font": b"/FontFile" in pdf, "files": paths})
    LAYOUT_AUDIT.append({"figure_id": figure_id, "violations": violations, "minimum_font_pt": minimum_font,
                         "layout_engine": "constrained", "width_mm": round(fig.get_figwidth() * 25.4, 4),
                         "height_mm": round(fig.get_figheight() * 25.4, 4)})
    return paths


def figure_entry(ds, title, paths, marks, caption):
    for mark in marks:
        if "mark_id" not in mark:
            MARK_COUNTER[0] += 1
            mark["mark_id"] = "%s-mark-%03d" % (paths["png"].rsplit(".", 1)[0], MARK_COUNTER[0])
            mark["gid"] = "mark-%03d" % MARK_COUNTER[0]
    return {"dataset_id": ds["id"], "source_file": ds["source_file"], "table": ds["table"], "sha256": ds["sha256"],
            "figure_id": paths["png"].rsplit(".", 1)[0], "title": title, "files": paths, "marks": marks, "caption": caption,
            "source_locator": "source_snapshot/" + ds["source_file"], "editable_data": "chart_data.csv"}


def make_figures(datasets, stats_by_id, out, plt, np, task):
    entries, captions = [], ["# 图注\n", "所有图由 `code/run_case.py` 直接读取原始数据生成；PNG 为300 dpi，同时提供PDF与SVG。每个点、柱、箱线图组和热图单元的行级依据见 `figure_data.json`。\n"]
    for ds in datasets:
        stats = stats_by_id[ds["id"]]
        numcols = [c for c in ds["columns"] if ds["colinfo"][c]["numeric"]]
        if numcols:
            shown = numcols[:12]
            ncol = min(3, len(shown))
            nrow = math.ceil(len(shown) / ncol)
            width_mm = 89 if len(shown) <= 2 else 183
            fig, axes = plt.subplots(nrow, ncol, figsize=(width_mm / 25.4, 3.0 * nrow), squeeze=False)
            marks = []
            for panel_index, (ax, col) in enumerate(zip(axes.flat, shown)):
                panel = ax.text(-0.02, 1.02, "(%s)" % chr(97 + panel_index), transform=ax.transAxes, fontweight="bold", fontsize=9)
                panel.set_gid("panel-%s" % chr(97 + panel_index))
                idx = ds["colinfo"][col]["numeric_indices"]
                x = np.asarray([as_number(ds["rows"][i].get(col)) for i in idx], dtype=float)
                if len(x):
                    counts, edges, patches = ax.hist(x, bins="auto", color="#4472C4", edgecolor="white", linewidth=0.5)
                    for j, patch in enumerate(patches):
                        patch.set_gid("hist-bin-%03d" % j)
                    bins = []
                    for j, count in enumerate(counts):
                        ids = [ds["row_ids"][i] for i, v in zip(idx, x) if (edges[j] <= v < edges[j + 1]) or (j == len(counts) - 1 and v == edges[-1])]
                        bins.append({"left": float(edges[j]), "right": float(edges[j + 1]), "count": int(count), "row_ids": ids})
                    marks.append({"type": "histogram", "column": col, "filter": "有限数值，全行", "computation": "matplotlib hist bins=auto；末bin含右端点", "bins": bins})
                unit = ds["colinfo"][col]["unit"]
                ax.set_xlabel(col + (" (%s)" % unit if unit else ""))
                ax.set_ylabel("Count")
                ax.set_title(col)
            for ax in list(axes.flat)[len(shown):]:
                ax.axis("off")
            fig.suptitle("Distributions: " + ds["identity"])
            ensure_mark_ids(marks, ds["id"] + "-distributions")
            for ax, mark in zip(axes.flat, marks):
                ax.set_gid(mark["gid"])
            paths = save_figure(fig, out, ds["id"] + "-distributions", ds["id"] + "-distributions", marks)
            plt.close(fig)
            entries.append(figure_entry(ds, "数值分布", paths, marks, "数值列直方图；未剔除重复或IQR异常值。最多展示前12个数值列。"))
        group = stats["group_column"]
        if group and numcols:
            shown = numcols[:8]
            ncol = min(2, len(shown))
            width_mm = 89 if len(shown) == 1 else min(183, 89 + (len(shown) - 1) * 18)
            fig, axes = plt.subplots(math.ceil(len(shown) / ncol), ncol, figsize=(width_mm / 25.4, 3.6 * math.ceil(len(shown) / ncol)), squeeze=False)
            levels = sorted({clean_text(r.get(group)) for r in ds["rows"]})
            marks = []
            for panel_index, (ax, col) in enumerate(zip(axes.flat, shown)):
                panel = ax.text(-0.02, 1.02, "(%s)" % chr(97 + panel_index), transform=ax.transAxes, fontweight="bold", fontsize=9)
                panel.set_gid("panel-%s" % chr(97 + panel_index))
                arrays, allgroups = [], []
                for level in levels:
                    idx = [i for i in ds["colinfo"][col]["numeric_indices"] if clean_text(ds["rows"][i].get(group)) == level]
                    vals = [as_number(ds["rows"][i].get(col)) for i in idx]
                    if vals:
                        arrays.append(vals)
                        allgroups.append({"group": level, "row_ids": [ds["row_ids"][i] for i in idx], "values": vals})
                box_specs = []
                for record in allgroups:
                    values = np.asarray(record["values"], dtype=float)
                    q1, median, q3 = np.percentile(values, [25, 50, 75])
                    iqr = q3 - q1
                    inside = values[(values >= q1 - 1.5 * iqr) & (values <= q3 + 1.5 * iqr)]
                    outside = values[(values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)]
                    record.update({"q1": float(q1), "median": float(median), "q3": float(q3),
                                   "lower_whisker": float(np.min(inside)), "upper_whisker": float(np.max(inside)),
                                   "fliers": [float(v) for v in outside],
                                   "flier_row_ids": [record["row_ids"][record["values"].index(float(v))] for v in outside]})
                    box_specs.append({"label": "%s\nn=%d" % (record["group"], len(values)), "med": float(median),
                                      "q1": float(q1), "q3": float(q3), "whislo": float(np.min(inside)),
                                      "whishi": float(np.max(inside)), "fliers": outside})
                rendered = ax.bxp(box_specs, showfliers=True, patch_artist=True, widths=0.55)
                # Read back artists: no implicit renderer heuristic can alter
                # the independently defined quartiles, caps or fliers.
                for k, group_record in enumerate(allgroups):
                    box_vertices = rendered["boxes"][k].get_path().vertices
                    box_stats = {"q1": float(box_vertices[0, 1]),
                                 "median": float(rendered["medians"][k].get_ydata()[0]),
                                 "q3": float(box_vertices[2, 1]),
                                 "lower_whisker": float(rendered["whiskers"][2 * k].get_ydata()[1]),
                                 "upper_whisker": float(rendered["whiskers"][2 * k + 1].get_ydata()[1])}
                    flier_values = [float(v) for v in rendered["fliers"][k].get_ydata()] if k < len(rendered.get("fliers", [])) else []
                    box_stats["fliers"] = flier_values
                    box_stats["flier_row_ids"] = [group_record["row_ids"][group_record["values"].index(v)] for v in flier_values]
                    group_record.update(box_stats)
                    for artist_key in ("boxes", "medians", "whiskers"):
                        for artist in rendered[artist_key]:
                            artist.set_gid("box-%03d-%s" % (k, artist_key))
                ax.set_title(col)
                unit = ds["colinfo"][col]["unit"]
                ax.set_ylabel(col + (" (%s)" % unit if unit else ""))
                marks.append({"type": "boxplot", "column": col, "group_column": group, "groups": allgroups,
                              "computation": "matplotlib boxplot默认四分位/1.5 IQR须线；原始值与行号完整给出；未删点"})
            for ax in list(axes.flat)[len(shown):]:
                ax.axis("off")
            fig.suptitle("Grouped distributions by " + group)
            ensure_mark_ids(marks, ds["id"] + "-grouped-boxplots")
            for ax, mark in zip(axes.flat, marks):
                ax.set_gid(mark["gid"])
            paths = save_figure(fig, out, ds["id"] + "-grouped-boxplots", ds["id"] + "-grouped-boxplots", marks)
            plt.close(fig)
            entries.append(figure_entry(ds, "按%s分组的箱线图" % group, paths, marks, "按%s分组的数值分布；最多展示前8个数值列。" % group))
        if len(numcols) >= 2:
            shown = numcols[:15]
            corrmap = {(s["column"], s["column_b"]): s for s in stats["correlations"]}
            matrix = np.full((len(shown), len(shown)), np.nan)
            for i, a in enumerate(shown):
                matrix[i, i] = 1.0
                for j, b in enumerate(shown):
                    if i != j:
                        key = (a, b) if (a, b) in corrmap else (b, a)
                        matrix[i, j] = corrmap[key]["pearson_r"] if corrmap[key]["pearson_r"] is not None else np.nan
            width_mm = min(183, max(89, len(shown) * 13))
            fig, ax = plt.subplots(figsize=(width_mm / 25.4, max(3.5, width_mm / 25.4 * 0.85)), layout="constrained")
            im = ax.imshow(matrix, vmin=-1, vmax=1, cmap="RdBu_r", interpolation="nearest", aspect="equal")
            im.set_gid("heatmap-matrix")
            ax.set_xticks(range(len(shown)), shown, rotation=60, ha="right")
            ax.set_yticks(range(len(shown)), shown)
            fig.colorbar(im, ax=ax, label="Pearson r (pairwise complete)")
            if len(shown) <= 12:
                for i in range(len(shown)):
                    for j in range(len(shown)):
                        if np.isfinite(matrix[i, j]):
                            label = ax.text(j, i, "%.2f" % matrix[i, j], ha="center", va="center", fontsize=7)
                            label.set_gid("heatmap-label-%02d-%02d" % (i, j))
            marks = []
            for i, a in enumerate(shown):
                for j, b in enumerate(shown):
                    if i == j:
                        idx = ds["colinfo"][a]["numeric_indices"]
                        r = 1.0 if len(idx) >= 2 and np.std([as_number(ds["rows"][k].get(a)) for k in idx]) > 0 else None
                        marks.append({"type": "heatmap_cell", "column": a, "column_b": b, "pearson_r": r,
                                       "display_text": "%.2f" % r if r is not None else "",
                                      "row_ids": [ds["row_ids"][k] for k in idx], "filter": "对角线；同列有限数值", "computation": "定义值1；常数/有效行不足则为空"})
                    else:
                        key = (a, b) if (a, b) in corrmap else (b, a)
                        mark = dict(corrmap[key]); mark["type"] = "heatmap_cell"
                        mark["display_text"] = "%.2f" % mark["pearson_r"] if mark["pearson_r"] is not None else ""
                        marks.append(mark)
            ensure_mark_ids(marks, ds["id"] + "-correlations")
            cell_marks = iter(marks)
            for text in ax.texts:
                try:
                    text.set_gid(next(cell_marks)["gid"])
                except StopIteration:
                    pass
            if marks:
                im.set_gid(marks[0]["gid"])
                ax.set_gid(marks[0]["gid"])
            paths = save_figure(fig, out, ds["id"] + "-correlations", ds["id"] + "-correlations", marks)
            plt.close(fig)
            entry = figure_entry(ds, "Pearson相关矩阵", paths, marks, "两列共同有限数值行的Pearson相关；空色块表示常数或有效行不足。")
            entry["color_scale"] = {"vmin": -1.0, "vmax": 1.0, "cmap": "RdBu_r", "normalization": "linear", "missing": "NaN blank"}
            entry["encoding"] = "position=cell(row,column); color=Pearson r with RdBu_r on [-1,1]; text=rounded r to 2 decimals"
            entries.append(entry)
        target = choose_target(ds, task)
        scatter_specs = []
        if target and target in numcols:
            others = [c for c in numcols if c != target]
            scored = []
            for col in others:
                match = next((s for s in stats["correlations"] if {s["column"], s["column_b"]} == {target, col}), None)
                scored.append((abs(match["pearson_r"]) if match and match["pearson_r"] is not None else -1, col))
            scored.sort(reverse=True)
            scatter_specs = [(col, target, None) for _, col in scored[:6]]
        elif group and len(numcols) >= 2:
            # 以组间平方和占总平方和比例选择两个区分度高的列，不依赖数据集名称。
            eta = []
            for col in numcols:
                idx = ds["colinfo"][col]["numeric_indices"]
                x = np.asarray([as_number(ds["rows"][i].get(col)) for i in idx], dtype=float)
                labels = [clean_text(ds["rows"][i].get(group)) for i in idx]
                total = float(np.sum((x - np.mean(x)) ** 2))
                between = 0.0
                for level in set(labels):
                    z = x[np.asarray(labels) == level]
                    between += len(z) * float((np.mean(z) - np.mean(x)) ** 2)
                eta.append((between / total if total > 0 else -1, col))
            eta.sort(reverse=True)
            if len(eta) >= 2:
                scatter_specs = [(eta[1][1], eta[0][1], group)]
        if scatter_specs:
            width_mm = 120 if len(scatter_specs) == 1 else 183
            fig, axes = plt.subplots(math.ceil(len(scatter_specs) / 2), min(2, len(scatter_specs)), figsize=(width_mm / 25.4, 4.0 * math.ceil(len(scatter_specs) / 2)), squeeze=False)
            marks = []
            for panel_index, (ax, (xcol, ycol, color_group)) in enumerate(zip(axes.flat, scatter_specs)):
                panel = ax.text(-0.02, 1.02, "(%s)" % chr(97 + panel_index), transform=ax.transAxes, fontweight="bold", fontsize=9)
                panel.set_gid("panel-%s" % chr(97 + panel_index))
                idx = sorted(set(ds["colinfo"][xcol]["numeric_indices"]).intersection(ds["colinfo"][ycol]["numeric_indices"]))
                points = []
                if color_group:
                    levels = sorted({clean_text(ds["rows"][i].get(color_group)) for i in idx})
                    for level in levels:
                        ii = [i for i in idx if clean_text(ds["rows"][i].get(color_group)) == level]
                        collection = ax.scatter([as_number(ds["rows"][i].get(xcol)) for i in ii], [as_number(ds["rows"][i].get(ycol)) for i in ii], s=25, alpha=0.75, label=level)
                        collection.set_gid("scatter-group-%03d" % len(points))
                    ax.legend(title=color_group, fontsize=8)
                else:
                    collection = ax.scatter([as_number(ds["rows"][i].get(xcol)) for i in idx], [as_number(ds["rows"][i].get(ycol)) for i in idx], s=22, alpha=0.7, color="#4472C4")
                    collection.set_gid("scatter-single")
                for i in idx:
                    points.append({"row_id": ds["row_ids"][i], "x": as_number(ds["rows"][i].get(xcol)), "y": as_number(ds["rows"][i].get(ycol)), "group": clean_text(ds["rows"][i].get(color_group)) if color_group else None})
                marks.append({"type": "scatter", "column": xcol, "column_b": ycol, "group_column": color_group,
                              "row_ids": [ds["row_ids"][i] for i in idx], "points": points, "filter": "x/y共同有限数值；重复和异常值保留",
                              "computation": "每个点=(原始x,原始y)，颜色仅由group_column决定"})
                xunit, yunit = ds["colinfo"][xcol]["unit"], ds["colinfo"][ycol]["unit"]
                ax.set_xlabel(xcol + (" (%s)" % xunit if xunit else ""))
                ax.set_ylabel(ycol + (" (%s)" % yunit if yunit else ""))
            for ax in list(axes.flat)[len(scatter_specs):]:
                ax.axis("off")
            fig.suptitle("Relationships: " + ds["identity"])
            ensure_mark_ids(marks, ds["id"] + "-relationships")
            for ax, mark in zip(axes.flat, marks):
                ax.set_gid(mark["gid"])
            paths = save_figure(fig, out, ds["id"] + "-relationships", ds["id"] + "-relationships", marks)
            plt.close(fig)
            entries.append(figure_entry(ds, "变量关系散点图", paths, marks, "分类任务按类别着色并选两个组间区分度较高特征；回归任务展示目标与最多6个高相关预测变量。"))
        if not numcols:
            cats = [c for c in ds["columns"] if ds["colinfo"][c]["text_indices"] or ds["colinfo"][c]["bool_ids"]]
            if cats:
                col = cats[0]
                freq = categorical_frequency(ds, col)[:20]
                fig, ax = plt.subplots(figsize=(183 / 25.4, 4.5))
                bars = ax.bar([f["category"] for f in freq], [f["count"] for f in freq], color="#4472C4")
                for k, bar in enumerate(bars):
                    bar.set_gid("bar-%03d" % k)
                ax.tick_params(axis="x", rotation=45, labelsize=8)
                ax.set_ylabel("Count"); ax.set_title(col)
                frequency_mark = {"type": "bar", "column": col, "categories": freq, "computation": "全部行类别计数"}
                paths = save_figure(fig, out, ds["id"] + "-frequencies", ds["id"] + "-frequencies",
                                    [frequency_mark])
                plt.close(fig)
                entries.append(figure_entry(ds, "类别频数", paths, [frequency_mark], "类别频数，最多20类。"))
    for i, entry in enumerate(entries, 1):
        captions.append("## 图%d：%s\n\n%s\n\n- 数据集：`%s`\n- 源文件：`%s`%s\n- SHA-256：`%s`\n- 文件：%s\n" % (i, entry["title"], entry["caption"], entry["dataset_id"], entry["source_file"], ("；表：`%s`" % entry["table"]) if entry["table"] else "", entry["sha256"], "、".join("`%s`" % entry["files"][e] for e in ("png", "pdf", "svg"))))
    (out / "captions.md").write_text("\n".join(captions), encoding="utf-8")
    return entries


def chart_rows(figure):
    rows = []
    common = {"dataset_id": figure["dataset_id"], "figure_id": figure["figure_id"], "source_file": figure["source_file"],
              "sha256": figure["sha256"]}
    for mark in figure["marks"]:
        base = dict(common, mark_id=mark["mark_id"], gid=mark["gid"], type=mark["type"])
        def add(kind, **values):
            row = {k: "" for k in ("dataset_id", "figure_id", "mark_id", "gid", "type", "column", "column_b", "group",
                                   "category", "bin_index", "stat_name", "x", "y", "value", "row_id", "row_ids",
                                   "source_file", "sha256")}
            row.update(base); row["type"] = kind; row.update(values); rows.append(row)
        kind = mark["type"]
        if kind == "histogram":
            for i, b in enumerate(mark["bins"]):
                add("histogram_bin", column=mark["column"], bin_index=i, x=b["left"], y=b["right"], value=b["count"], row_ids=";".join(b["row_ids"]))
        elif kind == "boxplot":
            for group in mark["groups"]:
                for stat in ("q1", "median", "q3", "lower_whisker", "upper_whisker"):
                    add("boxplot_stat", column=mark["column"], group=group["group"], stat_name=stat, value=group[stat], row_ids=";".join(group["row_ids"]))
                for value, rid in zip(group["fliers"], group["flier_row_ids"]):
                    add("boxplot_flier", column=mark["column"], group=group["group"], value=value, row_id=rid)
        elif kind == "scatter":
            for point in mark["points"]:
                add("scatter_point", column=mark["column"], column_b=mark["column_b"], group=point["group"],
                    x=point["x"], y=point["y"], row_id=point["row_id"])
        elif kind == "heatmap_cell":
            add("heatmap_cell", column=mark["column"], column_b=mark["column_b"], value=mark["pearson_r"],
                row_ids=";".join(mark["row_ids"]))
        elif kind == "bar":
            for category in mark["categories"]:
                add("bar_category", column=mark["column"], category=category["category"], value=category["count"],
                    row_ids=";".join(category["row_ids"]))
    return rows


def write_editable_backlinks(out, figures):
    fields = ["dataset_id", "figure_id", "mark_id", "gid", "type", "column", "column_b", "group", "category",
              "bin_index", "stat_name", "x", "y", "value", "row_id", "row_ids", "source_file", "sha256"]
    rows = [row for figure in figures for row in chart_rows(figure)]
    write_csv(out / "chart_data.csv", rows, fields)
    links = {"schema_version": "2.0", "source_index": "source_manifest.json", "editable_data": "chart_data.csv",
             "row_identity": "tables/cleaned_<dataset>.csv __row_id__", "figures": []}
    cards = ["<!doctype html><html lang=\"zh\"><meta charset=\"utf-8\"><title>科研图件来源索引</title>",
             "<style>body{font:16px/1.5 system-ui;max-width:1000px;margin:2em auto;padding:0 1em}code{background:#eee;padding:.1em .3em}img{max-width:100%;border:1px solid #ccc}li{margin:1.5em 0}</style>",
             "<h1>科研图件来源与可编辑数据</h1><p>本页所有链接均为相对路径。图表数值见 <a href=\"chart_data.csv\">chart_data.csv</a>，完整行级账本见 <a href=\"figure_data.json\">figure_data.json</a>，来源哈希见 <a href=\"source_manifest.json\">source_manifest.json</a>。</p><ol>"]
    for i, figure in enumerate(figures, 1):
        anchor = "figure-%03d" % i
        link_marks = [{"mark_id": m["mark_id"], "gid": m["gid"], "type": m["type"],
                       "source_locator": "source_snapshot/" + figure["source_file"], "sha256": figure["sha256"],
                       "chart_data": "chart_data.csv", "svg_anchor": figure["files"]["svg"] + "#" + m["gid"],
                       "figure_data": "figure_data.json"} for m in figure["marks"]]
        links["figures"].append({"figure_id": figure["figure_id"], "title": figure["title"], "index_anchor": "figure_index.html#" + anchor,
                                 "svg": figure["files"]["svg"], "png": figure["files"]["png"], "pdf": figure["files"]["pdf"],
                                 "chart_data": "chart_data.csv", "figure_data": "figure_data.json", "marks": link_marks})
        cards.append("<li id=\"%s\"><h2>图%d：%s</h2><img src=\"%s\" alt=\"%s\"><p>%s</p><p><a href=\"%s\">SVG（活文本/可编辑）</a> · <a href=\"%s\">PNG</a> · <a href=\"%s\">PDF</a> · <a href=\"source_snapshot/%s\">原始来源快照</a></p><p><code>%s</code></p></li>" %
                     (anchor, i, figure["title"], figure["files"]["png"], figure["title"], figure["caption"],
                      figure["files"]["svg"], figure["files"]["png"], figure["files"]["pdf"], figure["source_file"], figure["sha256"]))
    cards.append("</ol></html>")
    (out / "figure_index.html").write_text("\n".join(cards) + "\n", encoding="utf-8")
    dump_json(out / "provenance_links.json", links)


def finalize_audits(out):
    layout_errors = [{"figure_id": a["figure_id"], "violations": a["violations"]} for a in LAYOUT_AUDIT if a["violations"] or a["minimum_font_pt"] < 7]
    export_errors = []
    for record in EXPORT_AUDIT:
        if record["png_dpi"] < 299.9:
            export_errors.append({"figure_id": record["figure_id"], "error": "PNG dpi不足300"})
        if not record["svg_live_text"]:
            export_errors.append({"figure_id": record["figure_id"], "error": "SVG缺少活文本"})
        if not record["pdf_embedded_font"]:
            export_errors.append({"figure_id": record["figure_id"], "error": "PDF字体未嵌入"})
        if not 89 - 0.01 <= record["width_mm"] <= 183 + 0.01:
            export_errors.append({"figure_id": record["figure_id"], "error": "画布宽度不在89–183mm"})
    dump_json(out / "layout_audit.json", {"status": "passed" if not layout_errors else "failed", "figures_checked": len(LAYOUT_AUDIT),
                                           "minimum_font_pt": min((a["minimum_font_pt"] for a in LAYOUT_AUDIT), default=0),
                                           "violations": layout_errors, "method": "renderer text window extents within fixed canvas; constrained layout; minimum 7pt"})
    dump_json(out / "export_audit.json", {"status": "passed" if not export_errors else "failed", "errors": export_errors,
                                          "figures": EXPORT_AUDIT, "method": "PNG IHDR/pHYs; SVG text; PDF FontFile; fixed 89–183mm canvas"})
    return not layout_errors and not export_errors


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0].keys()) if rows else (fields or ["message"])
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in row.items()})


def flatten_for_csv(stats):
    numeric, categorical, grouped, corr = [], [], [], []
    for ds in stats:
        for x in ds["numeric_summary"]:
            numeric.append({k: v for k, v in x.items() if k != "row_ids"} | {"row_ids": ";".join(x["row_ids"])})
        for x in ds["categorical_frequencies"]:
            categorical.append({k: v for k, v in x.items() if k != "row_ids"} | {"row_ids": ";".join(x["row_ids"])})
        for x in ds["grouped_statistics"]:
            grouped.append({k: v for k, v in x.items() if k != "row_ids"} | {"row_ids": ";".join(x["row_ids"])})
        for x in ds["correlations"]:
            corr.append({k: v for k, v in x.items() if k != "row_ids"} | {"row_ids": ";".join(x["row_ids"])})
    return numeric, categorical, grouped, corr


def contract_resolved(contract, out):
    artifacts = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    names = {Path(a).name: a for a in artifacts}
    def resolve(v, hint=""):
        if isinstance(v, dict):
            return {k: resolve(x, k) for k, x in v.items()}
        if isinstance(v, list):
            return [resolve(x, hint) for x in v]
        if isinstance(v, str):
            candidate = v.lstrip("/")
            if candidate in artifacts:
                return candidate
            if v in names:
                return names[v]
            for ext in ARTIFACT_EXTS:
                if hint + ext in names:
                    return names[hint + ext]
        return copy.deepcopy(v)
    return resolve(contract)


def initialize_result(case, out):
    result = copy.deepcopy(case) if isinstance(case, dict) else {}
    result["case_id"] = case.get("case_id") if isinstance(case, dict) else None
    result["status"] = "partial"
    result["success"] = False
    result["sources"] = []
    result["uncertainty"] = ["流程尚未完成；该文件在启动时立即写入"]
    result["change_records"] = [{"stage": "initialize", "change": "创建部分结果；未修改任何原始输入"}]
    result["artifacts"] = []
    result["contract_fields"] = copy.deepcopy(result.get("output_contract", []))
    if isinstance(result.get("output_contract"), dict):
        for key, value in result["output_contract"].items():
            result.setdefault(key, copy.deepcopy(value))
    dump_json(out / "result.json", result)
    return result


def make_report(case, task, datasets, stats, issues, checks, out, errors):
    lines = ["# 数据来源、统计语义与核验报告", "", "- case_id：`%s`" % case.get("case_id"), "- 本报告由程序读取实际输入后生成，无官方答案或数据集预置结果。", "- 原始文件只读；重复、缺失、混合类型和IQR异常均标记而未静默删除。", "", "## 任务文本", "", task.strip() or "（空）", "", "## 数据源"]
    for ds in datasets:
        lines.append("- `%s`%s：%d行，SHA-256 `%s`" % (ds["source_file"], ("，表`%s`" % ds["table"]) if ds["table"] else "", len(ds["rows"]), ds["sha256"]))
    lines += ["", "## 统计结果概览"]
    for s in stats:
        lines.append("### %s" % s["source_file"] + ("::" + s["table"] if s["table"] else ""))
        lines.append("分组列：`%s`。%s" % (s["group_column"], s["group_reason"]))
        for x in s["numeric_summary"]:
            lines.append("- `%s`%s：n=%d，均值=%s，标准差=%s，中位数=%s，范围=[%s, %s]" % (x["column"], (" (%s)" % x["unit"]) if x["unit"] else "", x["n"], fmt(x.get("mean")), fmt(x.get("std")), fmt(x.get("median")), fmt(x.get("min")), fmt(x.get("max"))))
        if s["correlations"]:
            valid = [x for x in s["correlations"] if x["pearson_r"] is not None]
            valid.sort(key=lambda x: abs(x["pearson_r"]), reverse=True)
            for x in valid[:5]:
                lines.append("- 相关：`%s` vs `%s`，r=%s，pairwise n=%d" % (x["column"], x["column_b"], fmt(x["pearson_r"]), x["n"]))
    lines += ["", "## 审计与快照交叉检查", "", "审计问题共%d条，详见 `tables/audit_issues.csv`；问题不自动等同于错误。" % len(issues)]
    if checks:
        for c in checks:
            lines.append("- `%s` 与 `%s::%s`：逻辑完全一致=%s，单元格不一致数=%s。" % (c["file_a"], c["file_b"], c["table_b"], c["exact_logical_match"], c["cell_mismatch_count"]))
    else:
        lines.append("未发现可按完全相同逻辑内容或同名表匹配的CSV/JSON与SQLite快照；未宣称完成一致性证明。")
    if errors:
        lines.append("解析问题：" + json.dumps(errors, ensure_ascii=False))
    lines += ["", "## 图与复现", "", "见 `captions.md`、`figures/`、`figure_data.json`。生成代码原样保存在 `code/`。统计使用有效有限数值；相关系数为pairwise-complete Pearson，样本标准差ddof=1，四分位为numpy线性插值，IQR界为1.5×IQR。", "", "单位只来自case.json的column_metadata/units或旁车.metadata.json；不会从列名猜测。", "", "完整数值、行号与计算过滤条件见 `statistics.json`，核验结论见 `verification.json` 和 `result.json`。"]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def fmt(v):
    return "NA" if v is None else ("%.6g" % v if isinstance(v, float) else str(v))


def execute(input_dir, work, out, result):
    global task_global, np
    import numpy as np_module
    np = np_module
    errors, uncertainties, changes = [], [], []
    case = json.loads(read_text(Path(input_dir) / "case.json"))
    task_path = Path(input_dir) / "task.md"
    task = read_text(task_path) if task_path.exists() else ""
    task_global = task
    if not task.strip():
        uncertainties.append("task.md缺失或为空；分组与目标仅按保守规则判断")
    datasets = discover(input_dir, case, errors)
    if not datasets:
        result.update({"status": "unable_to_determine", "success": False, "sources": [],
                       "uncertainty": ["未发现可读取的CSV/TSV/JSON/SQLite数据"] + errors,
                       "change_records": result["change_records"] + [{"stage": "discover", "change": "没有生成统计或图；原始输入未修改"}]})
        dump_json(out / "result.json", result)
        return 2
    all_stats, all_issues = [], []
    clean_rows_summary = []
    for ds in datasets:
        inspect_columns(ds)
        issues, outliers, signatures = audit(ds)
        all_issues.extend(issues)
        stat = compute_statistics(ds, task)
        all_stats.append(stat)
        if not stat["group_column"]:
            uncertainties.append("%s：%s" % (ds["identity"], stat["group_reason"]))
        duplicate_ids = {rid for i in issues if i["issue"] == "duplicate_full_row" for rid in i["row_ids"].split(";")}
        rows = []
        for i, raw in enumerate(ds["rows"]):
            row = {"__row_id__": ds["row_ids"][i]}
            for col in ds["columns"]:
                v = raw.get(col)
                row[col] = as_number(v) if ds["colinfo"][col]["numeric"] and as_number(v) is not None else clean_text(v)
            row["__duplicate_full_row__"] = ds["row_ids"][i] in duplicate_ids
            row["__iqr_outlier_columns__"] = ";".join(c for c in ds["columns"] if ds["row_ids"][i] in outliers[c])
            rows.append(row)
        clean_path = out / "tables" / ("cleaned_" + ds["id"] + ".csv")
        write_csv(clean_path, rows, ["__row_id__"] + ds["columns"] + ["__duplicate_full_row__", "__iqr_outlier_columns__"])
        changes.append({"dataset_id": ds["id"], "source_file": ds["source_file"], "table": ds["table"],
                        "change": "标准化缺失显示与可转换数值；保留全部%d行及原顺序；添加重复/IQR标记；无原始文件写操作" % len(rows),
                        "cleaned_table": clean_path.relative_to(out).as_posix()})
        clean_rows_summary.append({"dataset_id": ds["id"], "rows_in": len(ds["rows"]), "rows_out": len(rows), "rows_dropped": 0})
    checks = cross_checks(datasets)
    for c in checks:
        if not c["exact_logical_match"]:
            uncertainties.append("候选跨格式快照不一致：" + c["file_a"] + " / " + c["file_b"] + "::" + str(c["table_b"]))
    uncertainties.extend(e["source_file"] + "：" + e["error"] for e in errors)
    manifest = [{"dataset_id": d["id"], "source_file": d["source_file"], "kind": d["kind"], "table": d["table"], "sha256": d["sha256"], "bytes": d["bytes"], "rows": len(d["rows"]), "columns": d["columns"]} for d in datasets]
    snapshot_root = out / "source_snapshot"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for ds in datasets:
        snapshot = snapshot_root / ds["source_file"]
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        if not snapshot.exists():
            shutil.copyfile(ds["path"], snapshot)
        if sha256(snapshot) != ds["sha256"]:
            raise ValueError("原始来源快照哈希不一致：" + ds["source_file"])
    for entry in manifest:
        entry["snapshot"] = "source_snapshot/" + entry["source_file"]
        entry["source_locator"] = "/input/" + entry["source_file"]
    dump_json(out / "source_manifest.json", {"hash_algorithm": "SHA-256", "sources": manifest, "snapshot_cross_checks": checks})
    write_csv(out / "tables" / "source_manifest.csv", [{**m, "columns": ";".join(m["columns"])} for m in manifest])
    dump_json(out / "statistics.json", {"method": "见 references/method.md；所有行号以cleaned表__row_id__为准", "datasets": all_stats})
    numeric, categorical, grouped, corr = flatten_for_csv(all_stats)
    write_csv(out / "tables" / "numeric_summary.csv", numeric, ["dataset_id", "source_file", "sha256", "table", "column", "unit", "n", "missing_n", "mean", "std", "min", "q1", "median", "q3", "max", "row_ids", "filter", "computation"])
    write_csv(out / "tables" / "categorical_frequencies.csv", categorical, ["dataset_id", "source_file", "sha256", "table", "column", "category", "count", "fraction", "row_ids", "filter", "computation"])
    write_csv(out / "tables" / "grouped_statistics.csv", grouped, ["dataset_id", "source_file", "sha256", "table", "group_column", "group_value", "column", "n", "mean", "std", "median", "min", "max", "row_ids", "filter", "computation"])
    write_csv(out / "tables" / "correlations.csv", corr, ["dataset_id", "source_file", "sha256", "table", "column", "column_b", "n", "pearson_r", "reason", "row_ids", "filter", "computation"])
    write_csv(out / "tables" / "audit_issues.csv", all_issues, ["dataset_id", "source_file", "table", "column", "issue", "count", "row_ids", "detail"])
    write_csv(out / "tables" / "row_retention.csv", clean_rows_summary)
    mpl_dir = work / ".matplotlib"
    mpl_dir.mkdir(parents=True, exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str(mpl_dir)
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams.update({"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "svg.hashsalt": "visual-provenance-v2", "axes.unicode_minus": False})
    import matplotlib.pyplot as plt
    EXPORT_AUDIT.clear(); LAYOUT_AUDIT.clear(); MARK_COUNTER[0] = 0
    figures = make_figures(datasets, {s["dataset_id"]: s for s in all_stats}, out, plt, np, task)
    dump_json(out / "figure_data.json", {"schema_version": "1.0", "datasets": manifest, "figures": figures})
    write_editable_backlinks(out, figures)
    audits_passed = finalize_audits(out)
    code_dir = out / "code"
    code_dir.mkdir(exist_ok=True)
    shutil.copyfile(Path(__file__).resolve(), code_dir / "run_case.py")
    verifier = Path(__file__).resolve().with_name("verify_case.py")
    if verifier.exists():
        shutil.copyfile(verifier, code_dir / "verify_case.py")
    make_report(case, task, datasets, all_stats, all_issues, checks, out, errors)
    result.update({"sources": manifest, "uncertainty": uncertainties, "change_records": result["change_records"] + changes,
                   "analysis": {"datasets": len(datasets), "figures": len(figures), "audit_issues": len(all_issues), "snapshot_cross_checks": checks}})
    # 独立验证器不导入主脚本，重新发现并重读原始输入。
    verify_report = out / "verification.json"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, str(verifier), "--input-dir", str(input_dir), "--out", str(out), "--report", str(verify_report)], env=env, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        uncertainties.append("独立复算未通过；详见verification.json")
        if proc.stderr:
            uncertainties.append("验证器stderr：" + proc.stderr[-1500:])
    result["uncertainty"] = uncertainties
    snapshot_conflict = any(not c["exact_logical_match"] for c in checks)
    verified = proc.returncode == 0 and not errors and not snapshot_conflict
    if not audits_passed:
        verified = False
        uncertainties.append("版式或导出预检未通过；详见layout_audit.json/export_audit.json")
    result["status"] = "success" if verified else "partial"
    result["success"] = verified
    result["verification"] = {"status": "passed" if proc.returncode == 0 else "failed", "report": "verification.json"}
    artifacts = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != "result.json")
    result["artifacts"] = artifacts
    for key in ("figures", "chart_data", "figure_index", "provenance_links", "layout_audit", "export_audit"):
        result[key] = {"figures": figures, "chart_data": "chart_data.csv", "figure_index": "figure_index.html",
                       "provenance_links": "provenance_links.json", "layout_audit": "layout_audit.json", "export_audit": "export_audit.json"}[key]
    result["contract_fields"] = contract_resolved(result.get("output_contract", []), out)
    if isinstance(result.get("output_contract"), dict):
        for key in result["output_contract"]:
            if key not in ("status", "success", "sources", "uncertainty", "change_records"):
                result[key] = contract_resolved(result["output_contract"][key], out)
    result["change_records"].append({"stage": "finalize", "change": "完成报告、图、账本及独立复算；状态=%s" % result["status"]})
    dump_json(out / "result.json", result)
    return 0 if result["success"] else 1


def main():
    import argparse
    parser = argparse.ArgumentParser(description="数据来源审计、可复现统计绘图与独立数值核验")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    input_dir, work, out = Path(args.input_dir).resolve(), Path(args.work).resolve(), Path(args.out).resolve()
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    case = {}
    try:
        case = json.loads(read_text(input_dir / "case.json"))
    except Exception:
        pass
    result = initialize_result(case, out)
    try:
        return execute(input_dir, work, out, result)
    except Exception as exc:
        result["status"] = "unable_to_determine" if not result.get("sources") else "partial"
        result["success"] = False
        result["uncertainty"] = result.get("uncertainty", []) + ["运行异常：%s" % exc]
        result["change_records"] = result.get("change_records", []) + [{"stage": "exception", "change": "保留已生成产物；未伪造缺失结果"}]
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
        dump_json(out / "result.json", result)
        (work / "traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
