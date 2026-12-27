#!/usr/bin/env python3
"""独立数值验证：不导入run_case.py，不信任statistics.json中的计算值。"""
import os
import sys
sys.dont_write_bytecode = True
import csv
import hashlib
import io
import json
import math
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np

MISSING = {"", "na", "n/a", "nan", "null", "none"}


def missing(v):
    return v is None or (isinstance(v, float) and not math.isfinite(v)) or (isinstance(v, str) and v.strip().lower() in MISSING)


def number(v):
    if missing(v) or isinstance(v, bool):
        return None
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def text(v):
    if missing(v):
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def read_text(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return Path(path).read_text(encoding=enc)
        except UnicodeDecodeError:
            pass
    raise ValueError("无法解码 " + str(path))


def delimited(path):
    content = read_text(path)
    try:
        dialect = csv.Sniffer().sniff(content[:8192], delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel_tab if path.suffix.lower() == ".tsv" else csv.excel
    sample = list(csv.reader(io.StringIO(content), dialect=dialect))
    headerless = False
    if len(sample) >= 2:
        width = min(len(sample[0]), len(sample[1]))
        headerless = any(number(sample[0][j]) is not None and number(sample[1][j]) is not None for j in range(width))
    if headerless:
        fields = ["column_%d" % (j + 1) for j in range(len(sample[0]))]
        return list(csv.DictReader(io.StringIO(content), fieldnames=fields, dialect=dialect))
    return list(csv.DictReader(io.StringIO(content), dialect=dialect))


def json_rows(path):
    content = read_text(path)
    obj = [json.loads(s) for s in content.splitlines() if s.strip()] if path.suffix.lower() in (".jsonl", ".ndjson") else json.loads(content)
    if isinstance(obj, dict):
        for key in ("records", "data", "rows", "items"):
            if isinstance(obj.get(key), list):
                obj = obj[key]
                break
        else:
            if obj and all(isinstance(v, list) for v in obj.values()) and len({len(v) for v in obj.values()}) == 1:
                keys = list(obj)
                obj = [{k: obj[k][i] for k in keys} for i in range(len(obj[keys[0]]))]
            if isinstance(obj, dict):
                obj = [obj]
    return [(x if isinstance(x, dict) else {"value": x}) for x in obj]


def quoted(s):
    return '"' + s.replace('"', '""') + '"'


def sqlite_rows(path, table):
    uri = "file:" + str(path.resolve()).replace("?", "%3f").replace("#", "%23") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        try:
            cur = con.execute("SELECT rowid AS __sqlite_rowid__, * FROM %s ORDER BY rowid" % quoted(table))
            has_rowid = True
        except sqlite3.DatabaseError:
            cur = con.execute("SELECT * FROM %s" % quoted(table))
            has_rowid = False
        names = [d[0] for d in cur.description]
        rows, ids = [], []
        for i, vals in enumerate(cur.fetchall(), 1):
            row = dict(zip(names, vals))
            rid = row.pop("__sqlite_rowid__", None) if has_rowid else None
            ids.append("sqlite-rowid-%s" % rid if has_rowid else "row-%06d" % i)
            rows.append(row)
        return rows, ids
    finally:
        con.close()


def load_source(root, entry):
    path = (root / entry["source_file"]).resolve()
    if root.resolve() not in path.parents:
        raise ValueError("源文件路径越出input目录")
    if sha(path) != entry["sha256"]:
        raise ValueError("SHA-256不匹配：" + entry["source_file"])
    kind = entry["kind"]
    if kind in ("csv", "tsv"):
        rows = delimited(path)
        ids = ["row-%06d" % i for i in range(1, len(rows) + 1)]
    elif kind == "json":
        rows = json_rows(path)
        ids = ["row-%06d" % i for i in range(1, len(rows) + 1)]
    elif kind == "sqlite":
        rows, ids = sqlite_rows(path, entry["table"])
    else:
        raise ValueError("未知数据类型 " + str(kind))
    return {"rows": rows, "ids": ids, "index": {rid: i for i, rid in enumerate(ids)}}


def close(actual, expected, label, errors):
    if expected is None:
        if actual is not None:
            errors.append(label + "：期望null，得到" + repr(actual))
        return
    if actual is None or not math.isfinite(float(actual)) or not math.isclose(float(actual), float(expected), rel_tol=1e-9, abs_tol=1e-9):
        errors.append(label + "：复算%s，记录%s" % (actual, expected))


def check_ids(actual, expected, label, errors):
    if list(actual) != list(expected):
        errors.append(label + "：row_ids不一致（复算%d，记录%d）" % (len(actual), len(expected)))


def values_for(data, ids, col):
    try:
        vals = [number(data["rows"][data["index"][rid]].get(col)) for rid in ids]
    except KeyError as exc:
        raise ValueError("未知row_id " + str(exc))
    if any(v is None for v in vals):
        raise ValueError("统计row_ids含非有限数值")
    return np.asarray(vals, dtype=float)


def verify_statistics(data, ds, errors):
    prefix = ds["source_file"] + "::" + str(ds.get("table"))
    if len(data["rows"]) != ds["n_rows"]:
        errors.append(prefix + "：行数不一致")
    for st in ds["numeric_summary"]:
        col = st["column"]
        idx = [i for i, row in enumerate(data["rows"]) if number(row.get(col)) is not None]
        ids = [data["ids"][i] for i in idx]
        label = prefix + "/" + col
        check_ids(ids, st["row_ids"], label, errors)
        x = np.asarray([number(data["rows"][i].get(col)) for i in idx], dtype=float)
        if st["n"] != len(x) or st["missing_n"] != len(data["rows"]) - len(x):
            errors.append(label + "：n或missing_n不一致")
        if len(x):
            expected = {"mean": np.mean(x), "std": np.std(x, ddof=1) if len(x) > 1 else None,
                        "min": np.min(x), "q1": np.percentile(x, 25), "median": np.percentile(x, 50),
                        "q3": np.percentile(x, 75), "max": np.max(x)}
            for key, value in expected.items():
                close(value, st[key], label + "/" + key, errors)
    for st in ds["categorical_frequencies"]:
        ids = [rid for rid, row in zip(data["ids"], data["rows"]) if ("__MISSING__" if missing(row.get(st["column"])) else text(row.get(st["column"]))) == st["category"]]
        check_ids(ids, st["row_ids"], prefix + "/frequency/" + st["column"], errors)
        if st["count"] != len(ids):
            errors.append(prefix + "/frequency：count不一致")
        close(len(ids) / len(data["rows"]), st["fraction"], prefix + "/frequency/fraction", errors)
    for st in ds["grouped_statistics"]:
        idx = [i for i, row in enumerate(data["rows"]) if text(row.get(st["group_column"])) == st["group_value"] and number(row.get(st["column"])) is not None]
        ids = [data["ids"][i] for i in idx]
        check_ids(ids, st["row_ids"], prefix + "/grouped", errors)
        x = np.asarray([number(data["rows"][i].get(st["column"])) for i in idx], dtype=float)
        expected = {"n": len(x), "mean": np.mean(x), "std": np.std(x, ddof=1) if len(x) > 1 else None,
                    "median": np.median(x), "min": np.min(x), "max": np.max(x)}
        for key, value in expected.items():
            if key == "n":
                if st[key] != value:
                    errors.append(prefix + "/grouped/n不一致")
            else:
                close(value, st[key], prefix + "/grouped/" + key, errors)
    for st in ds["correlations"]:
        a, b = st["column"], st["column_b"]
        idx = [i for i, row in enumerate(data["rows"]) if number(row.get(a)) is not None and number(row.get(b)) is not None]
        ids = [data["ids"][i] for i in idx]
        check_ids(ids, st["row_ids"], prefix + "/correlation", errors)
        x = np.asarray([number(data["rows"][i].get(a)) for i in idx], dtype=float)
        y = np.asarray([number(data["rows"][i].get(b)) for i in idx], dtype=float)
        expected = float(np.corrcoef(x, y)[0, 1]) if len(x) >= 2 and np.std(x) > 0 and np.std(y) > 0 else None
        if st["n"] != len(x):
            errors.append(prefix + "/correlation/n不一致")
        close(expected, st["pearson_r"], prefix + "/correlation/r", errors)


def verify_figures(data, entry, errors):
    prefix = "figure:" + entry["title"]
    svg_root = None
    for ext in ("png", "pdf", "svg"):
        path = OUT / entry["files"][ext]
        if not path.exists() or path.stat().st_size == 0:
            errors.append(prefix + "：缺失/空图文件 " + entry["files"][ext])
        if ext == "svg" and path.exists():
            svg_root = ET.parse(path).getroot()
    svg_ids = {node.attrib.get("id") for node in svg_root.iter()} if svg_root is not None else set()
    for mark in entry["marks"]:
        kind = mark["type"]
        if mark.get("gid") and mark["gid"] not in svg_ids:
            errors.append(prefix + "：SVG缺少图形锚点 " + mark["gid"])
        if kind == "histogram":
            col = mark["column"]
            allids = [rid for rid, row in zip(data["ids"], data["rows"]) if number(row.get(col)) is not None]
            values = np.asarray([number(data["rows"][data["index"][rid]].get(col)) for rid in allids], dtype=float)
            edges = np.histogram_bin_edges(values, bins="auto") if len(values) else []
            if len(edges) != len(mark["bins"]) + 1:
                errors.append(prefix + "/histogram：bin数量不一致")
            for b in mark["bins"]:
                ids = [rid for rid in allids if (b["left"] <= number(data["rows"][data["index"][rid]].get(col)) < b["right"]) or (b is mark["bins"][-1] and number(data["rows"][data["index"][rid]].get(col)) == b["right"])]
                check_ids(ids, b["row_ids"], prefix + "/histogram", errors)
                if b["count"] != len(ids):
                    errors.append(prefix + "/histogram/count不一致")
            for i, edge in enumerate(edges):
                recorded = mark["bins"][i]["left"] if i < len(mark["bins"]) else mark["bins"][-1]["right"]
                close(edge, recorded, prefix + "/histogram/edge", errors)
        elif kind == "boxplot":
            for group in mark["groups"]:
                ids = [rid for rid, row in zip(data["ids"], data["rows"]) if text(row.get(mark["group_column"])) == group["group"] and number(row.get(mark["column"])) is not None]
                check_ids(ids, group["row_ids"], prefix + "/boxplot", errors)
                vals = values_for(data, ids, mark["column"])
                if not np.allclose(vals, group["values"], rtol=1e-10, atol=1e-10):
                    errors.append(prefix + "/boxplot原始值不一致")
                q1, median, q3 = np.percentile(vals, [25, 50, 75])
                iqr = q3 - q1
                inside = vals[(vals >= q1 - 1.5 * iqr) & (vals <= q3 + 1.5 * iqr)]
                expected = {"q1": q1, "median": median, "q3": q3, "lower_whisker": np.min(inside),
                            "upper_whisker": np.max(inside)}
                for key, value in expected.items():
                    close(value, group.get(key), prefix + "/boxplot/" + key, errors)
                expected_fliers = vals[(vals < q1 - 1.5 * iqr) | (vals > q3 + 1.5 * iqr)]
                if not np.allclose(expected_fliers, group.get("fliers", []), rtol=1e-10, atol=1e-10):
                    errors.append(prefix + "/boxplot/fliers不一致")
                expected_flier_ids = [ids[list(vals).index(v)] for v in expected_fliers]
                check_ids(expected_flier_ids, group.get("flier_row_ids", []), prefix + "/boxplot/flier_ids", errors)
        elif kind == "scatter":
            check_ids([p["row_id"] for p in mark["points"]], mark["row_ids"], prefix + "/scatter/ids", errors)
            for p in mark["points"]:
                if p["row_id"] not in data["index"]:
                    errors.append(prefix + "/scatter未知row_id")
                    continue
                row = data["rows"][data["index"][p["row_id"]]]
                close(number(row.get(mark["column"])), p["x"], prefix + "/scatter/x", errors)
                close(number(row.get(mark["column_b"])), p["y"], prefix + "/scatter/y", errors)
                if mark["group_column"]:
                    expected_group = text(row.get(mark["group_column"]))
                    if expected_group != p["group"]:
                        errors.append(prefix + "/scatter/group不一致")
        elif kind == "heatmap_cell":
            a, b = mark["column"], mark["column_b"]
            idx = [i for i, row in enumerate(data["rows"]) if number(row.get(a)) is not None and number(row.get(b)) is not None]
            ids = [data["ids"][i] for i in idx]
            check_ids(ids, mark["row_ids"], prefix + "/heatmap/ids", errors)
            x = np.asarray([number(data["rows"][i].get(a)) for i in idx], dtype=float)
            y = np.asarray([number(data["rows"][i].get(b)) for i in idx], dtype=float)
            expected = float(np.corrcoef(x, y)[0, 1]) if len(x) >= 2 and np.std(x) > 0 and np.std(y) > 0 else None
            close(expected, mark["pearson_r"], prefix + "/heatmap/r", errors)
            expected_text = "%.2f" % expected if expected is not None else ""
            if mark.get("display_text") != expected_text:
                errors.append(prefix + "/heatmap/display_text不一致")
        elif kind == "bar":
            for category in mark["categories"]:
                ids = [rid for rid, row in zip(data["ids"], data["rows"]) if ("__MISSING__" if missing(row.get(mark["column"])) else text(row.get(mark["column"]))) == category["category"]]
                check_ids(ids, category["row_ids"], prefix + "/bar/ids", errors)
                if category["count"] != len(ids):
                    errors.append(prefix + "/bar/count不一致")


def main():
    import argparse
    global OUT
    parser = argparse.ArgumentParser(description="独立重读原始输入并核验统计与figure_data")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    root, OUT = Path(args.input_dir).resolve(), Path(args.out).resolve()
    report_path = Path(args.report)
    errors, checks = [], []
    try:
        manifest = json.loads((OUT / "source_manifest.json").read_text(encoding="utf-8"))
        statistics = json.loads((OUT / "statistics.json").read_text(encoding="utf-8"))
        figure_data = json.loads((OUT / "figure_data.json").read_text(encoding="utf-8"))
        sources = {(x["source_file"], x.get("table")): x for x in manifest["sources"]}
        loaded = {}
        for key, entry in sources.items():
            loaded[entry["dataset_id"]] = load_source(root, entry)
            snapshot = OUT / "source_snapshot" / entry["source_file"]
            if not snapshot.is_file() or sha(snapshot) != entry["sha256"]:
                errors.append("来源快照缺失或SHA-256不匹配：" + entry["source_file"])
            checks.append("重读并验证SHA-256：" + entry["source_file"] + ("::" + entry["table"] if entry["table"] else ""))
        for name in ("layout_audit.json", "export_audit.json"):
            audit = json.loads((OUT / name).read_text(encoding="utf-8"))
            if audit.get("status") != "passed":
                errors.append(name + "未通过")
        for ds in statistics["datasets"]:
            if ds["dataset_id"] not in loaded:
                errors.append("statistics存在未知dataset_id：" + ds["dataset_id"])
            else:
                verify_statistics(loaded[ds["dataset_id"]], ds, errors)
        for entry in figure_data["figures"]:
            if entry["dataset_id"] not in loaded:
                errors.append("figure_data存在未知dataset_id：" + entry["dataset_id"])
            else:
                verify_figures(loaded[entry["dataset_id"]], entry, errors)
        checks.append("复算numeric_summary/categorical_frequencies/grouped_statistics/correlations")
        checks.append("逐元素核验histogram边界/计数、boxplot四分位/须线/离群点、scatter、heatmap文本/色标、bar")
    except Exception as exc:
        errors.append(type(exc).__name__ + "：" + str(exc))
    report = {"status": "passed" if not errors else "failed", "independent_of": "run_case.py（未导入；直接重读原始文件）",
              "checks": checks, "errors": errors, "passed": not errors}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
