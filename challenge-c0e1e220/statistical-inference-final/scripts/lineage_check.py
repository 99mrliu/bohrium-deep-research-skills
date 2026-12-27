#!/usr/bin/env python3
"""Independent artifact checker for data-lineage-guard; does not import the pipeline.

Exit 0 means every applicable assertion passed. Exit 1 means audit failure. Exit 2
means invocation/configuration error. Tampering must never be reported as success.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if math.isfinite(float(value)) else None
    if pd.isna(value) if not isinstance(value, (dict, list, tuple)) else False:
        return None
    return value


def canonical(value: Any) -> str:
    return json.dumps(safe(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def row_hash(record: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()


def cleaned_hash(record: dict[str, Any]) -> str:
    return row_hash({k: v for k, v in record.items() if k != "_cleaned_row_hash"})


def raw_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return "0x" + value.hex()
    if isinstance(value, float):
        return "" if math.isnan(value) else repr(value)
    return str(value)


def observed_label(value: Any) -> str:
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    return str(value)


def raw_hashes_from_snapshot(source: dict[str, Any], snapshot: Path) -> dict[tuple[str, int], str]:
    """Read source rows afresh; keyed by (table name, one-based data row)."""
    result: dict[tuple[str, int], str] = {}
    suffix = snapshot.suffix.lower()
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        connection = sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)
        connection.execute("PRAGMA query_only = ON")
        try:
            for table in source.get("tables", []):
                name = str(table["table"])
                quoted = '"' + name.replace('"', '""') + '"'
                cursor = connection.execute(f"SELECT * FROM {quoted}")
                labels = [item[0] for item in cursor.description]
                for index, values in enumerate(cursor.fetchall(), 1):
                    record = {column: raw_text(value) for column, value in zip(labels, values)}
                    result[(name, index)] = row_hash(record)
        finally:
            connection.close()
    else:
        for table in source.get("tables", []):
            read_options = dict(sep=table.get("delimiter", ","),
                                encoding=table.get("encoding", "utf-8"), dtype=str,
                                keep_default_na=False, na_filter=False, skip_blank_lines=False)
            if table.get("header_detected") is False:
                frame = pd.read_csv(snapshot, header=None, **read_options)
                labels = table.get("columns", [])
                if len(labels) != len(frame.columns):
                    raise ValueError("manifest schema_assignment width differs from raw snapshot")
                frame.columns = [str(column) for column in labels]
            else:
                frame = pd.read_csv(snapshot, **read_options)
            for index in range(len(frame)):
                record = {column: raw_text(frame.iloc[index][column]) for column in frame.columns}
                result[(str(table["table"]), index + 1)] = row_hash(record)
    return result


def required(contract: Any) -> list[str]:
    if isinstance(contract, list):
        return [str(x) for x in contract]
    if isinstance(contract, dict):
        for key in ("required_fields", "required"):
            if isinstance(contract.get(key), list):
                return [str(x) for x in contract[key]]
        for key in ("fields", "properties"):
            if isinstance(contract.get(key), dict):
                return list(contract[key])
        for value in contract.values():
            if isinstance(value, dict) and any(k in value for k in ("required_fields", "required", "fields", "properties")):
                nested = required(value)
                if nested:
                    return nested
        return [str(k) for k in contract if k not in {"title", "description", "type", "version", "additionalProperties"}]
    return []


def close(actual: Any, expected: Any, label: str, errors: list[str], rtol: float = 1e-9) -> None:
    if expected is None:
        return
    try:
        if actual is None or not math.isclose(float(actual), float(expected), rel_tol=rtol, abs_tol=1e-10):
            errors.append(f"numeric mismatch {label}: artifact={actual!r}, recomputed={expected!r}")
    except (TypeError, ValueError):
        errors.append(f"non-numeric mismatch {label}: artifact={actual!r}, recomputed={expected!r}")


def report_has_number(report: str, number: Any) -> bool:
    token = f"{float(number):.8g}"
    return re.search(r"(?<![0-9.eE+\-])" + re.escape(token) + r"(?![0-9.eE])", report) is not None


def read_csv_preserving_lineage(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_filter=False)
    # Match pipeline CSV semantics: lineage/text columns are strings; empty original
    # cells are null, numeric source columns become floats only when unambiguous.
    for column in frame.columns:
        if column in {"_lineage_row_id", "_source_id", "_source_table", "_raw_row_hash",
                      "_cleaned_row_hash", "_quality_flags"}:
            continue
        if column == "_source_row":
            frame[column] = pd.to_numeric(frame[column], errors="raise").astype(int)
            continue
        series = frame[column].replace("", None)
        nonnull = series.dropna()
        if len(nonnull):
            converted = pd.to_numeric(nonnull, errors="coerce")
            if converted.notna().all():
                series = pd.to_numeric(series, errors="coerce")
        frame[column] = series
    return frame


def check(case_path: Path, output: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    passed: list[str] = []
    case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    result_path = output / "result.json"
    manifest_path = output / "source_manifest.json"
    if not result_path.is_file() or not manifest_path.is_file():
        return ["result.json and source_manifest.json must exist"], passed
    result = json.loads(result_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_id = str(case.get("case_id", case.get("id", case_path.stem)))
    if str(result.get("case_id")) != expected_id or str(manifest.get("case_id")) != expected_id:
        errors.append("case_id differs between case, result and manifest")
    else:
        passed.append("case_id matches result and manifest")
    fields = required(case.get("output_contract", {}))
    missing = [field for field in fields if field not in result]
    if missing:
        errors.append(f"output_contract fields absent: {missing}")
    else:
        passed.append(f"all {len(fields)} dynamically declared contract fields exist")
    if digest(case_path) != manifest.get("case_sha256"):
        errors.append("case.json SHA-256 differs from source_manifest")
    else:
        passed.append("case.json SHA-256 verified")
    task_file = manifest.get("task_file")
    if task_file and manifest.get("task_sha256"):
        if not Path(task_file).is_file() or digest(Path(task_file)) != manifest["task_sha256"]:
            errors.append("task.md missing or SHA-256 mismatch")
        else:
            passed.append("task.md SHA-256 verified")
    for source in manifest.get("sources", []):
        sid = source.get("source_id", "<unknown>")
        original = Path(source.get("path", ""))
        snapshot = output / source.get("snapshot", "")
        try:
            snapshot.resolve().relative_to(output.resolve())
        except ValueError:
            errors.append(f"{sid}: snapshot escapes output directory")
            continue
        if not original.is_file():
            errors.append(f"{sid}: original input missing: {original}")
        elif digest(original) != source.get("sha256"):
            errors.append(f"{sid}: original input SHA-256 mismatch")
        if not snapshot.is_file():
            errors.append(f"{sid}: raw snapshot missing")
        elif digest(snapshot) != source.get("sha256") or digest(snapshot) != source.get("snapshot_sha256"):
            errors.append(f"{sid}: snapshot SHA-256 mismatch")
        if original.is_file() and snapshot.is_file() and digest(original) == source.get("sha256") == digest(snapshot):
            passed.append(f"{sid}: original and immutable snapshot SHA-256 agree")
        for table in source.get("tables", []):
            if table.get("header_detected") is not False:
                continue
            assignment = table.get("schema_assignment")
            if not isinstance(assignment, dict) or assignment.get("columns") != table.get("columns"):
                errors.append(f"{sid}: no-header table lacks a consistent schema_assignment")
            matching_uncertainty = [
                item for item in result.get("uncertainty", [])
                if isinstance(item, dict) and item.get("header_detected") is False
                and item.get("source_id") == source.get("source_id")
                and item.get("table") == table.get("table")
                and item.get("schema_assignment") == assignment
            ]
            if not matching_uncertainty:
                errors.append(f"{sid}: no-header schema assignment absent from result uncertainty")

    required_files = ["cleaned.csv", "change_ledger.csv", "report.md", "distribution.svg"]
    for name in required_files:
        if not (output / name).is_file() or (output / name).stat().st_size == 0:
            errors.append(f"required artifact missing/empty: {name}")
    if errors:
        return errors, passed
    svg = (output / "distribution.svg").read_text(encoding="utf-8")
    if "<svg" not in svg or "</svg>" not in svg:
        errors.append("distribution.svg is not a complete SVG")
    else:
        passed.append("SVG is text-readable and complete")
    cleaned = read_csv_preserving_lineage(output / "cleaned.csv")
    ledger = pd.read_csv(output / "change_ledger.csv", dtype=str, keep_default_na=False)
    lineage_columns = {"_lineage_row_id", "_source_id", "_source_table", "_source_row",
                       "_raw_row_hash", "_cleaned_row_hash", "_quality_flags"}
    if not lineage_columns.issubset(cleaned.columns):
        errors.append(f"cleaned.csv lacks lineage columns: {sorted(lineage_columns - set(cleaned.columns))}")
        return errors, passed
    if cleaned["_lineage_row_id"].duplicated().any():
        errors.append("_lineage_row_id is not unique")
    recomputed_hashes: dict[str, str] = {}
    for _, row in cleaned.iterrows():
        record = row.to_dict()
        rid = str(record["_lineage_row_id"])
        actual = cleaned_hash(record)
        recomputed_hashes[rid] = actual
        if actual != record["_cleaned_row_hash"]:
            errors.append(f"cleaned row hash mismatch: {rid}")
    if not any("cleaned row hash mismatch" in e for e in errors):
        passed.append(f"all {len(cleaned)} cleaned row hashes recomputed")
    report = (output / "report.md").read_text(encoding="utf-8")
    # Trace each cleaned row back to the actual raw snapshot cell dictionary, not
    # merely to another generated mapping file.
    raw_hash_cache: dict[str, dict[tuple[str, int], str]] = {}
    for source in manifest.get("sources", []):
        sid = str(source.get("source_id"))
        if source.get("parse_status") == "ok":
            try:
                raw_hash_cache[sid] = raw_hashes_from_snapshot(source, output / source["snapshot"])
            except Exception as exc:
                errors.append(f"{sid}: cannot independently re-read raw snapshot rows: {type(exc).__name__}: {exc}")
    raw_link_failures = 0
    for _, row in cleaned.iterrows():
        sid, table = str(row["_source_id"]), str(row["_source_table"])
        index = int(row["_source_row"])
        expected_raw = raw_hash_cache.get(sid, {}).get((table, index))
        if expected_raw is None or expected_raw != row["_raw_row_hash"]:
            errors.append(f"raw snapshot row hash mismatch: {row['_lineage_row_id']}")
            raw_link_failures += 1
    if raw_link_failures == 0 and not any("independently re-read" in e for e in errors):
        passed.append(f"all {len(cleaned)} cleaned rows trace to independently hashed raw snapshot rows")
    if "row_id" not in ledger.columns or "cleaned_row_hash" not in ledger.columns:
        errors.append("ledger lacks row_id/cleaned_row_hash")
    else:
        cleaned_ids = set(cleaned["_lineage_row_id"].astype(str))
        unknown = sorted(set(ledger["row_id"]) - cleaned_ids)
        if unknown:
            errors.append(f"ledger references rows absent from cleaned.csv: {unknown[:5]}")
        for _, event in ledger.iterrows():
            rid = str(event["row_id"])
            if rid in recomputed_hashes and event["cleaned_row_hash"] != recomputed_hashes[rid]:
                errors.append(f"ledger/cleaned hash mismatch: {rid}")
            source_row = cleaned.loc[cleaned["_lineage_row_id"].astype(str) == rid]
            if len(source_row) and str(event.get("original_row_hash", "")) != str(source_row.iloc[0]["_raw_row_hash"]):
                errors.append(f"ledger/raw-row hash linkage mismatch: {rid}")
        if not unknown and not any("ledger/" in e for e in errors):
            passed.append(f"all {len(ledger)} ledger events map to cleaned rows and hashes")
    if len(cleaned) != result.get("cleaning", {}).get("rows_out"):
        errors.append("result cleaning.rows_out differs from cleaned.csv")
    if result.get("cleaning", {}).get("rows_deleted") != 0:
        errors.append("unexpected row deletion reported under mark-only policy")
    # Recompute every reported numeric mean/n/min/max directly from cleaned.csv.
    numeric_results = result.get("descriptive", {}).get("numeric", {})
    for column, item in numeric_results.items():
        if column not in cleaned:
            errors.append(f"descriptive column absent from cleaned.csv: {column}")
            continue
        values = pd.to_numeric(cleaned[column], errors="coerce").dropna().to_numpy(dtype=float)
        close(item.get("n"), len(values), f"descriptive.{column}.n", errors)
        if len(values):
            for key, expected in (("mean", np.mean(values)), ("median", np.median(values)),
                                  ("min", np.min(values)), ("max", np.max(values))):
                close(item.get(key), expected, f"descriptive.{column}.{key}", errors)
        if len(values) > 1:
            close(item.get("sd"), np.std(values, ddof=1), f"descriptive.{column}.sd", errors)
    if not any(e.startswith("numeric mismatch descriptive") for e in errors):
        passed.append(f"descriptive n/mean/median/min/max/SD checked for {len(numeric_results)} variables")
    plan = result.get("hypothesis_test", {}).get("analysis_plan", result.get("analysis_plan", {}))
    group, outcome = plan.get("group_column"), plan.get("outcome_column")
    alpha = float(plan.get("alpha", 0.05))
    hypothesis = result.get("hypothesis_test", {})
    if (hypothesis.get("method") == "Welch independent two-sample t test" and
            hypothesis.get("status") == "ok" and group in cleaned and outcome in cleaned):
        order = plan.get("group_order", [])
        if len(order) == 2:
            arrays = []
            for level in order:
                mask = cleaned[group].map(observed_label) == str(level)
                arrays.append(pd.to_numeric(cleaned.loc[mask, outcome], errors="coerce").dropna().to_numpy(dtype=float))
            a, b = arrays
            test = stats.ttest_ind(a, b, equal_var=False)
            close(hypothesis.get("t"), test.statistic, "hypothesis_test.t", errors)
            close(hypothesis.get("p_value"), test.pvalue, "hypothesis_test.p_value", errors)
            n1, n2 = len(a), len(b)
            v1, v2 = np.var(a, ddof=1), np.var(b, ddof=1)
            df = (v1/n1 + v2/n2)**2 / ((v1/n1)**2/(n1-1) + (v2/n2)**2/(n2-1))
            close(hypothesis.get("df"), df, "hypothesis_test.df", errors)
            mean_difference = float(np.mean(a) - np.mean(b))
            close(hypothesis.get("mean_difference"), mean_difference, "hypothesis_test.mean_difference", errors)
            se = math.sqrt(v1/n1 + v2/n2)
            alpha = float(plan.get("alpha", 0.05))
            half = stats.t.ppf(1-alpha/2, df) * se
            interval = result.get("confidence_interval", {}).get("ci")
            if not isinstance(interval, list) or len(interval) != 2:
                errors.append("Welch mean-difference CI absent")
            else:
                close(interval[0], mean_difference-half, "confidence_interval.lower", errors)
                close(interval[1], mean_difference+half, "confidence_interval.upper", errors)
            pooled = math.sqrt(((n1-1)*v1+(n2-1)*v2)/(n1+n2-2))
            df_g = n1+n2-2
            correction = math.exp(math.lgamma(df_g/2)-math.lgamma((df_g-1)/2)-0.5*math.log(df_g/2))
            expected_g = correction * mean_difference / pooled
            close(result.get("effect_size", {}).get("value"), expected_g, "effect_size.Hedges_g", errors)
            expected_g_ci = result.get("effect_size", {}).get("ci")
            se_g = math.sqrt((n1+n2)/(n1*n2) + expected_g*expected_g/(2*df_g))
            critical_g = stats.norm.ppf(1-alpha/2)
            if expected_g_ci is None:
                errors.append("Hedges g CI absent")
            else:
                close(expected_g_ci[0], expected_g-critical_g*se_g, "effect_size.ci.lower", errors)
                close(expected_g_ci[1], expected_g+critical_g*se_g, "effect_size.ci.upper", errors)
            diagnostics = hypothesis.get("diagnostics", {})
            if not diagnostics:
                errors.append("group diagnostics absent")
            else:
                for item in diagnostics.get("normality", {}).get("groups", []):
                    values = pd.to_numeric(cleaned.loc[cleaned[group].astype(str) == str(item["group"]), outcome], errors="coerce").dropna().to_numpy(dtype=float)
                    if item.get("status") == "assessed":
                        shapiro = stats.shapiro(values)
                        close(item.get("W"), shapiro.statistic, f"Shapiro W {item['group']}", errors)
                        close(item.get("p_value"), shapiro.pvalue, f"Shapiro p {item['group']}", errors)
                variance = diagnostics.get("variance_homogeneity", {})
                if variance.get("status") == "assessed":
                    levene = stats.levene(*arrays, center="median")
                    close(variance.get("statistic"), levene.statistic, "Brown-Forsythe statistic", errors)
                    close(variance.get("p_value"), levene.pvalue, "Brown-Forsythe p", errors)
            sensitivity = hypothesis.get("sensitivity", {})
            if sensitivity.get("status") == "ok":
                mw = stats.mannwhitneyu(a, b, alternative="two-sided", method="asymptotic", use_continuity=False)
                close(sensitivity.get("U"), mw.statistic, "Mann-Whitney U", errors)
                close(sensitivity.get("p_value"), mw.pvalue, "Mann-Whitney p", errors)
                close(sensitivity.get("rank_biserial_r"), 2*mw.statistic/(len(a)*len(b))-1, "rank-biserial r", errors)
            for number in (mean_difference, test.pvalue):
                if not report_has_number(report, number):
                    errors.append(f"report does not bind recomputed Welch number {number}")
            if not any("hypothesis_test" in e or "confidence_interval" in e or "Hedges" in e or "effect_size" in e for e in errors):
                passed.append("Welch t/df/p, mean-difference CI, exact-J Hedges g/CI, diagnostics and rank sensitivity independently recomputed")
    if (hypothesis.get("method") == "Welch one-way ANOVA" and hypothesis.get("status") == "ok"
            and group in cleaned and outcome in cleaned):
        order = plan.get("group_order", [])
        arrays = []
        for level in order:
            mask = cleaned[group].map(observed_label) == str(level)
            arrays.append(pd.to_numeric(cleaned.loc[mask, outcome], errors="coerce").dropna().to_numpy(dtype=float))
        k = len(arrays)
        if k >= 3 and all(len(a) >= 2 for a in arrays):
            ns = np.array([len(a) for a in arrays], dtype=float)
            means = np.array([np.mean(a) for a in arrays], dtype=float)
            variances = np.array([np.var(a, ddof=1) for a in arrays], dtype=float)
            weights = ns / variances
            sw = np.sum(weights)
            weighted_mean = np.sum(weights * means) / sw
            correction_term = np.sum((1 - weights/sw)**2 / (ns - 1))
            numerator = np.sum(weights * (means - weighted_mean)**2) / (k - 1)
            denominator = 1 + 2*(k-2)/(k*k-1)*correction_term
            expected_f = numerator / denominator
            expected_df2 = (k*k-1)/(3*correction_term)
            close(hypothesis.get("F"), expected_f, "hypothesis_test.Welch_ANOVA.F", errors)
            close(hypothesis.get("df2"), expected_df2, "hypothesis_test.Welch_ANOVA.df2", errors)
            close(hypothesis.get("p_value"), stats.f.sf(expected_f, k-1, expected_df2),
                  "hypothesis_test.Welch_ANOVA.p", errors)
            all_values = np.concatenate(arrays)
            grand = np.mean(all_values)
            ssb = sum(len(a)*(np.mean(a)-grand)**2 for a in arrays)
            ssw = sum(np.sum((a-np.mean(a))**2) for a in arrays)
            msw = ssw/(len(all_values)-k)
            close(result.get("effect_size", {}).get("eta_squared"), ssb/(ssb+ssw),
                  "effect_size.eta_squared", errors)
            close(result.get("effect_size", {}).get("omega_squared"),
                  (ssb-(k-1)*msw)/(ssb+ssw+msw), "effect_size.omega_squared", errors)
            posthoc = hypothesis.get("posthoc", {}).get("tests", [])
            if posthoc:
                recomputed = []
                for i in range(k):
                    for j in range(i+1, k):
                        pvalue = float(stats.ttest_ind(arrays[i], arrays[j], equal_var=False).pvalue)
                        recomputed.append({"pair": (str(order[i]), str(order[j])), "p": pvalue})
                adjusted = {}
                running = 0.0
                for rank, item in enumerate(sorted(recomputed, key=lambda x: x["p"])):
                    running = max(running, min(1.0, (len(recomputed)-rank)*item["p"]))
                    adjusted[item["pair"]] = running
                for item in posthoc:
                    pair = (str(item.get("group_1")), str(item.get("group_2")))
                    close(item.get("p_value"), next(x["p"] for x in recomputed if x["pair"] == pair),
                          f"posthoc.{pair}.p", errors)
                    close(item.get("holm_adjusted_p"), adjusted[pair], f"posthoc.{pair}.holm", errors)
            if not any("Welch_ANOVA" in e or "eta_squared" in e or "omega_squared" in e or "posthoc" in e for e in errors):
                passed.append("Welch ANOVA, eta/omega squared and Holm posthoc values independently recomputed")
    design = plan.get("design")
    if hypothesis.get("status") == "ok" and design in {"correlation", "simple_linear_regression"}:
        xcol, ycol = plan.get("x_column"), plan.get("y_column")
        pairs = cleaned[[xcol, ycol]].apply(pd.to_numeric, errors="coerce").dropna()
        x, y = pairs[xcol].to_numpy(dtype=float), pairs[ycol].to_numpy(dtype=float)
        if design == "correlation":
            pearson = stats.pearsonr(x, y)
            close(hypothesis.get("r"), pearson.statistic, "Pearson r", errors)
            close(hypothesis.get("p_value"), pearson.pvalue, "Pearson p", errors)
            if abs(pearson.statistic) < 1:
                fisher_interval = pearson.confidence_interval(confidence_level=1-alpha)
                close(hypothesis["confidence_interval"][0], fisher_interval.low, "Pearson CI lower", errors)
                close(hypothesis["confidence_interval"][1], fisher_interval.high, "Pearson CI upper", errors)
            for number in (pearson.statistic, pearson.pvalue):
                if not report_has_number(report, number):
                    errors.append(f"report does not bind recomputed Pearson number {number}")
            passed.append("Pearson r/p and Fisher-z CI independently recomputed")
        else:
            fit = stats.linregress(x, y)
            close(hypothesis.get("slope"), fit.slope, "OLS slope", errors)
            close(hypothesis.get("intercept"), fit.intercept, "OLS intercept", errors)
            close(hypothesis.get("r_squared"), fit.rvalue**2, "OLS R squared", errors)
            residual = y - (fit.intercept + fit.slope*x)
            sxx = np.sum((x-np.mean(x))**2)
            leverage = 1/len(x) + (x-np.mean(x))**2/sxx
            hc3_se = math.sqrt(np.sum((x-np.mean(x))**2 * (residual/(1-leverage))**2)/(sxx*sxx))
            critical = stats.t.ppf(1-alpha/2, len(x)-2)
            close(hypothesis.get("slope_se_hc3"), hc3_se, "HC3 slope SE", errors)
            close(hypothesis["slope_ci_hc3"][0], fit.slope-critical*hc3_se, "HC3 slope CI lower", errors)
            close(hypothesis["slope_ci_hc3"][1], fit.slope+critical*hc3_se, "HC3 slope CI upper", errors)
            for number in (fit.slope, fit.rvalue**2):
                if not report_has_number(report, number):
                    errors.append(f"report does not bind recomputed regression number {number}")
            passed.append("OLS slope/intercept/R2 and HC3 slope interval independently recomputed")
    # A contract placeholder is acceptable only when explicit, structured and degraded.
    placeholder_fields = []
    for field in fields:
        value = result.get(field)
        if value is None or value == "":
            errors.append(f"required field is empty: {field}")
        if isinstance(value, dict) and value.get("status") == "not_applicable":
            placeholder_fields.append(field)
    if placeholder_fields:
        limitations = [str(item) for item in result.get("limitations", [])]
        if result.get("status") == "completed":
            errors.append(f"not_applicable contract fields cannot have completed status: {placeholder_fields}")
        if not any("not_applicable" in item and all(field in item for field in placeholder_fields)
                   for item in limitations):
            errors.append("not_applicable contract fields lack a specific limitation")
    return errors, passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        errors, passed = check(Path(args.case).resolve(), Path(args.output).resolve())
    except Exception as exc:
        print(f"AUDIT ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for message in passed:
        print(f"PASS: {message}")
    for message in errors:
        print(f"FAIL: {message}", file=sys.stderr)
    print(f"AUDIT {'PASS' if not errors else 'FAIL'}: {len(passed)} passed, {len(errors)} failed")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
