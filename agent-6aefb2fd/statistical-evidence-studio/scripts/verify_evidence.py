#!/usr/bin/env python3
"""Independent checks for statistical-evidence-studio artifacts; nonzero on failure."""

import argparse
import json
import math
from pathlib import Path
import sqlite3
import struct
import sys
import traceback

from evidence_common import ARTIFACT_FILES, clean_json, contract_fields, sha256_file, write_json
from evidence_report import render_report


class Verification:
    def __init__(self):
        self.checks = []

    def check(self, name, condition, details=None):
        self.checks.append({"name": name, "passed": bool(condition), "details": clean_json(details)})
        return bool(condition)

    def close(self, left, right, rtol=1e-7, atol=1e-10):
        if left is None or right is None:
            return left is None and right is None
        try:
            return math.isclose(float(left), float(right), rel_tol=rtol, abs_tol=atol)
        except (TypeError, ValueError):
            return False


def safe_output_path(output, relative):
    candidate = (output / str(relative).rstrip("/")).resolve()
    try:
        candidate.relative_to(output.resolve())
    except ValueError:
        raise ValueError(f"artifact path escapes output directory: {relative}")
    return candidate


def read_source(source, pd):
    path = Path(source["path"])
    suffix = path.suffix.lower()
    if source.get("format") == "sqlite" or suffix in (".sqlite", ".sqlite3", ".db"):
        connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            quoted = str(source["table"]).replace('"', '""')
            return pd.read_sql_query(f'SELECT * FROM "{quoted}"', connection)
        finally:
            connection.close()
    if suffix in (".tsv", ".tab"):
        return pd.read_csv(path, sep="\t")
    return pd.read_csv(path)


def recompute_cleaning_rows(raw, statistics, pd, np):
    cleaning = statistics["cleaning"]
    columns = cleaning["analysis_columns"]
    numeric_columns = cleaning["numeric_columns"]
    duplicate_mask = raw.duplicated(keep="first")
    frame = raw.loc[~duplicate_mask].copy()
    source_rows = list(np.flatnonzero(~duplicate_mask.to_numpy()) + 1)
    for column in numeric_columns:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    kept_raw_indices = raw.index[~duplicate_mask]
    source_numbers = np.flatnonzero(~duplicate_mask.to_numpy()) + 1
    source_by_index = {index: int(number) for index, number in zip(kept_raw_indices, source_numbers)}
    if cleaning["missing_policy"] == "complete":
        frame = frame.loc[~frame[columns].isna().any(axis=1)].copy()
        source_rows = [source_by_index[index] for index in frame.index]
    elif cleaning["missing_policy"] == "median":
        non_numeric_missing = [column for column in columns if column not in numeric_columns]
        if non_numeric_missing:
            frame = frame.loc[~frame[non_numeric_missing].isna().any(axis=1)].copy()
        source_rows = [source_by_index[index] for index in frame.index]
        for column in numeric_columns:
            if frame[column].isna().any():
                median = float(frame[column].dropna().median())
                frame.loc[frame[column].isna(), column] = median
    else:
        raise ValueError("unknown missing policy")
    return int(len(raw)), int(len(frame)), source_rows


def welch_p(groups, stats):
    k = len(groups)
    ns = [len(group) for group in groups]
    variances = [float(group.var(ddof=1)) for group in groups]
    if any(n < 2 for n in ns) or any(v <= 0 for v in variances):
        return None
    means = [float(group.mean()) for group in groups]
    weights = [n / v for n, v in zip(ns, variances)]
    sw = sum(weights)
    mean = sum(w * m for w, m in zip(weights, means)) / sw
    numerator = sum(w * (m - mean) ** 2 for w, m in zip(weights, means)) / (k - 1)
    correction = sum((1 - w / sw) ** 2 / (n - 1) for w, n in zip(weights, ns))
    statistic = numerator / (1 + 2 * (k - 2) / (k ** 2 - 1) * correction)
    df2 = (k ** 2 - 1) / (3 * correction)
    return float(stats.f.sf(statistic, k - 1, df2))


def verify_cleaning(v, raw, cleaned, statistics, pd, np):
    rows_in, rows_out, source_rows = recompute_cleaning_rows(raw, statistics, pd, np)
    cleaning = statistics["cleaning"]
    v.check("cleaning.rows_in_recomputed", cleaning.get("rows_in") == rows_in == len(raw), {"reported": cleaning.get("rows_in"), "recomputed": rows_in})
    v.check("cleaning.rows_out_recomputed", cleaning.get("rows_out") == rows_out == len(cleaned), {"reported": cleaning.get("rows_out"), "recomputed": rows_out, "cleaned_csv": len(cleaned)})
    v.check("cleaning.source_row_provenance", list(cleaned["__source_row"].astype(int)) == source_rows, {"expected_count": len(source_rows)})
    steps = cleaning.get("steps", [])
    chain = bool(steps) and steps[0].get("rows_in") == rows_in and steps[-1].get("rows_out") == rows_out
    for first, second in zip(steps, steps[1:]):
        chain = chain and first.get("rows_out") == second.get("rows_in")
    for step in steps:
        chain = chain and step.get("affected_rows") is not None and step.get("rows_in") - step.get("rows_out") >= 0
    v.check("cleaning.step_row_ledger", chain, {"steps": len(steps)})
    v.check("cleaning.iqr_did_not_remove_rows", cleaning.get("iqr_policy") == "flag_only_no_rows_removed")


def verify_grouped(v, cleaned, statistics, stats):
    failures = []
    for result in statistics.get("grouped_results", []):
        feature = result["feature"]
        groups = [(str(label), part[feature].astype(float)) for label, part in cleaned.groupby(statistics["group"], sort=True, dropna=False)]
        expected_groups = {label: values for label, values in groups}
        for description in result.get("groups", []):
            label = description["label"]
            if label not in expected_groups:
                failures.append({"feature": feature, "group": label, "issue": "missing group"})
                continue
            values = expected_groups[label]
            comparisons = {
                "n": len(values) == description.get("n"),
                "mean": v.close(float(values.mean()), description.get("mean")),
                "sd": v.close(float(values.std(ddof=1)) if len(values) > 1 else None, description.get("sd")),
                "median": v.close(float(values.median()), description.get("median")),
            }
            if not all(comparisons.values()):
                failures.append({"feature": feature, "group": label, "statistics": comparisons})
        arrays = [values for _, values in groups]
        method = result["omnibus"].get("method")
        expected_p = None
        try:
            if len(arrays) >= 2 and len({float(value) for array in arrays for value in array}) >= 2:
                if method == "classic_anova" and all(len(array) >= 2 for array in arrays):
                    expected_p = float(stats.f_oneway(*arrays).pvalue)
                elif method == "welch_anova":
                    expected_p = welch_p(arrays, stats)
                elif method == "kruskal_wallis" and sum(len(array) for array in arrays) >= 3:
                    expected_p = float(stats.kruskal(*arrays).pvalue)
        except Exception:
            expected_p = None
        actual_p = result["omnibus"].get("p_value")
        if not v.close(actual_p, expected_p):
            failures.append({"feature": feature, "omnibus_method": method, "reported_p": actual_p, "recomputed_p": expected_p})
    v.check("grouped.descriptive_and_omnibus_recomputed", not failures, {"failures": failures})
    def effect_value(item):
        return item.get("omnibus", {}).get("effect_size", {}).get("value")
    expected_order = [
        item["feature"] for item in sorted(
            statistics.get("grouped_results", []),
            key=lambda item: (effect_value(item) is None, -effect_value(item) if effect_value(item) is not None else 0.0, item["feature"]),
        )
    ]
    ranking = statistics.get("effect_size_ranking", [])
    actual_order = [item.get("feature") for item in ranking]
    ranks_valid = [item.get("rank") for item in ranking] == list(range(1, len(ranking) + 1))
    v.check("grouped.effect_size_ranking", actual_order == expected_order and ranks_valid, {"expected": expected_order, "actual": actual_order})


def verify_continuous(v, cleaned, statistics, stats, np):
    failures = []
    continuous = statistics.get("continuous_results", {})
    target = statistics["target"]
    for result in continuous.get("features", []):
        feature = result["feature"]
        expected_rho, expected_p = None, None
        x, y = cleaned[feature].astype(float), cleaned[target].astype(float)
        if len(cleaned) >= 3 and x.nunique() >= 2 and y.nunique() >= 2:
            test = stats.spearmanr(x, y)
            expected_rho, expected_p = float(test.statistic), float(test.pvalue)
        reported = result["spearman"]
        if not v.close(reported.get("rho"), expected_rho) or not v.close(reported.get("p_value"), expected_p):
            failures.append({"feature": feature, "reported": reported, "recomputed": {"rho": expected_rho, "p_value": expected_p}})
    ols = continuous.get("ols", {})
    if ols.get("status") == "estimated":
        terms = [item["term"] for item in ols.get("coefficients", []) if item["term"] != "intercept_standardized"]
        y = cleaned[target].astype(float)
        y = ((y - y.mean()) / y.std(ddof=1)).to_numpy()
        columns = []
        for term in terms:
            x = cleaned[term].astype(float)
            columns.append(((x - x.mean()) / x.std(ddof=1)).to_numpy())
        design = np.column_stack([np.ones(len(cleaned))] + columns)
        beta, _, _, _ = np.linalg.lstsq(design, y, rcond=None)
        residual = y - design @ beta
        sse = float(residual @ residual)
        sst = float(((y - y.mean()) @ (y - y.mean())))
        r2 = 1 - sse / sst
        adjusted = 1 - (1 - r2) * (len(cleaned) - 1) / ols["df_resid"]
        if not v.close(r2, ols.get("r2")) or not v.close(adjusted, ols.get("adjusted_r2")):
            failures.append({"ols": "R2 mismatch", "reported": [ols.get("r2"), ols.get("adjusted_r2")], "recomputed": [r2, adjusted]})
        for index, item in enumerate([c for c in ols["coefficients"] if c["term"] == "intercept_standardized"] + [c for c in ols["coefficients"] if c["term"] != "intercept_standardized"]):
            if not v.close(float(beta[index]), item.get("beta")):
                failures.append({"coefficient": item["term"], "reported": item.get("beta"), "recomputed": float(beta[index])})
    v.check("continuous.spearman_and_ols_recomputed", not failures, {"failures": failures})


def png_dimensions(path):
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a valid PNG/IHDR")
    return struct.unpack(">II", data[16:24]), len(data)


def verify_figures(v, output, statistics, manifest):
    entries = manifest.get("figures", [])
    v.check("figures.manifest_matches_statistics", clean_json(entries) == clean_json(statistics.get("figures", [])), {"count": len(entries)})
    failures = []
    for entry in entries:
        try:
            png = safe_output_path(output, entry["path"])
            data = safe_output_path(output, entry["figure_data"])
            if not png.is_file() or sha256_file(png) != entry.get("sha256"):
                failures.append({"path": entry.get("path"), "issue": "PNG missing or hash mismatch"})
                continue
            if not data.is_file() or sha256_file(data) != entry.get("figure_data_sha256"):
                failures.append({"path": entry.get("figure_data"), "issue": "figure_data missing or hash mismatch"})
                continue
            (width, height), size = png_dimensions(png)
            if size < 1000 or width < 200 or height < 150 or width > 10000 or height > 10000:
                failures.append({"path": entry.get("path"), "issue": "PNG size/dimensions invalid", "bytes": size, "width": width, "height": height})
            if entry.get("source_sha256") != statistics["source"]["sha256"] or entry.get("dpi") != 150:
                failures.append({"path": entry.get("path"), "issue": "source hash or dpi mismatch"})
            if not entry.get("x_axis") or not entry.get("y_axis") or not entry.get("aggregation"):
                failures.append({"path": entry.get("path"), "issue": "axis/aggregation metadata missing"})
        except Exception as exc:
            failures.append({"path": entry.get("path"), "issue": f"{type(exc).__name__}: {exc}"})
    v.check("figures.hashes_png_axes_and_data", not failures and bool(entries), {"failures": failures, "count": len(entries)})


def verify_result(v, case, result, output, statistics, manifest):
    v.check("result.case_id_exact", result.get("case_id") == case.get("case_id"), {"expected": case.get("case_id"), "actual": result.get("case_id")})
    fields = contract_fields(case)
    missing = [field for field in fields if field not in result]
    v.check("result.all_output_contract_fields", not missing, {"fields": fields, "missing": missing})
    path_failures = []
    empty_fields = []
    for field in fields:
        if field in {"schema_version", "case_id", "status", "mode", "sources", "uncertainty", "change_records", "exceptions", "outputs"}:
            continue
        value = result.get(field)
        if value in (None, "", [], {}):
            empty_fields.append(field)
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, str):
                try:
                    if not safe_output_path(output, item).exists():
                        path_failures.append({"field": field, "path": item})
                except Exception as exc:
                    path_failures.append({"field": field, "path": item, "error": str(exc)})
    v.check("result.contract_values_nonempty", not empty_fields, {"empty_fields": empty_fields})
    for key, filename in ARTIFACT_FILES.items():
        if not (output / filename).is_file():
            path_failures.append({"required_artifact": filename})
        if result.get("outputs", {}).get(key) != filename:
            path_failures.append({"output_index": key, "expected": filename, "actual": result.get("outputs", {}).get(key)})
    v.check("result.artifact_paths_exist", not path_failures, {"failures": path_failures})
    source_failures = []
    sources = result.get("sources", [])
    if not sources:
        source_failures.append("sources is empty")
    for source in sources:
        try:
            path = Path(source["path"])
            if not path.is_file() or sha256_file(path) != source.get("sha256"):
                source_failures.append({"path": source.get("path"), "issue": "missing or SHA256 mismatch"})
        except Exception as exc:
            source_failures.append(str(exc))
    if sources and sources[0].get("sha256") != statistics.get("source", {}).get("sha256"):
        source_failures.append("result/statistics source hash mismatch")
    if manifest.get("source_sha256") != statistics.get("source", {}).get("sha256"):
        source_failures.append("manifest/statistics source hash mismatch")
    v.check("result.sources_verified", not source_failures, {"failures": source_failures})
    v.check("result.success_and_accounting_fields", result.get("status") == "success" and all(key in result for key in ("sources", "uncertainty", "change_records")), {"status": result.get("status")})


def verify_run_manifest(v, output):
    try:
        manifest = json.loads((output / "run_manifest.json").read_text(encoding="utf-8"))
        failures = []
        for item in manifest.get("code_files", []):
            path = safe_output_path(output, item["path"])
            if not path.is_file() or sha256_file(path) != item.get("sha256"):
                failures.append({"path": item.get("path"), "issue": "code copy missing or hash mismatch"})
        v.check("run_manifest.code_hashes", bool(manifest.get("code_files")) and not failures, {"failures": failures})
        v.check("run_manifest.runtime_and_arguments", bool(manifest.get("runtime", {}).get("python")) and isinstance(manifest.get("arguments"), dict), {"runtime": manifest.get("runtime")})
    except Exception as exc:
        v.check("run_manifest.readable", False, {"type": type(exc).__name__, "message": str(exc)})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--summary", help="Summary path; default OUTPUT/verification_summary.json")
    args = parser.parse_args(argv)
    output = Path(args.output).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    summary_path = Path(args.summary).expanduser().resolve() if args.summary else output / "verification_summary.json"
    v = Verification()
    try:
        import numpy as np
        import pandas as pd
        from scipy import stats
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        statistics = json.loads((output / "statistics.json").read_text(encoding="utf-8"))
        cleaning_log = json.loads((output / "cleaning_log.json").read_text(encoding="utf-8"))
        manifest = json.loads((output / "figures_manifest.json").read_text(encoding="utf-8"))
        v.check("cleaning_log.matches_statistics", clean_json(cleaning_log) == clean_json(statistics.get("cleaning")))
        verify_result(v, case, result, output, statistics, manifest)
        verify_run_manifest(v, output)
        raw = read_source(statistics["source"], pd)
        cleaned = pd.read_csv(output / "cleaned_data.csv")
        verify_cleaning(v, raw, cleaned, statistics, pd, np)
        if statistics.get("mode") == "grouped":
            verify_grouped(v, cleaned, statistics, stats)
        elif statistics.get("mode") == "continuous":
            verify_continuous(v, cleaned, statistics, stats, np)
        else:
            v.check("statistics.valid_mode", False, {"mode": statistics.get("mode")})
        verify_figures(v, output, statistics, manifest)
        expected_report = render_report(statistics).encode("utf-8")
        actual_report = (output / "report.md").read_bytes()
        v.check("report.byte_identical_single_template", actual_report == expected_report, {"expected_bytes": len(expected_report), "actual_bytes": len(actual_report)})
    except Exception as exc:
        v.check("verifier.completed", False, {"type": type(exc).__name__, "message": str(exc)})
        if __import__("os").environ.get("EVIDENCE_VERIFIER_TRACEBACK") == "1":
            traceback.print_exc()
    summary = {
        "schema_version": "statistical-evidence-verification/1.0",
        "case_id": None,
        "status": "pass" if v.checks and all(item["passed"] for item in v.checks) else "fail",
        "checks_passed": sum(item["passed"] for item in v.checks),
        "checks_total": len(v.checks),
        "checks": v.checks,
    }
    try:
        summary["case_id"] = json.loads(Path(args.case).read_text(encoding="utf-8")).get("case_id")
    except Exception:
        pass
    write_json(summary_path, summary)
    print(json.dumps({"status": summary["status"], "checks_passed": summary["checks_passed"], "checks_total": summary["checks_total"], "summary": str(summary_path)}, ensure_ascii=False))
    return 0 if summary["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
