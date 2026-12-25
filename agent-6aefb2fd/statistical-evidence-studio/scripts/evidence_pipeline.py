#!/usr/bin/env python3
"""Deterministic, evidence-preserving grouped and continuous statistics pipeline."""

import argparse
import itertools
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import sys
import traceback
import warnings

from evidence_common import (
    ARTIFACT_FILES,
    clean_json,
    contract_fields,
    resolve_output_field,
    sha256_file,
    write_json,
)
from evidence_report import render_report


SCHEMA_VERSION = "statistical-evidence-studio/1.0"


class PipelineError(Exception):
    pass


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json", help="Actual case.json; case_id/output_contract are preserved")
    parser.add_argument("--data", required=True, help="CSV, TSV, or SQLite database selected from the actual case materials")
    parser.add_argument("--table", help="SQLite table; mandatory for .sqlite/.db input")
    parser.add_argument("--mode", required=True, choices=("grouped", "continuous"), help="Scientific design, never inferred from filename")
    parser.add_argument("--group", help="Grouping column for grouped mode")
    parser.add_argument("--target", help="Continuous target column for continuous mode")
    parser.add_argument("--features", required=True, nargs="+", help="Explicit feature columns; comma-separated values also accepted")
    parser.add_argument("--missing", choices=("complete", "median"), default="complete", help="Complete-case (default) or numeric median imputation")
    parser.add_argument("--output", default="/app/output", help="Artifact directory; use /app/output in the harness")
    parser.add_argument("--seed", type=int, default=20261225, help="Seed for deterministic raw-point jitter only")
    return parser.parse_args(argv)


def load_case(path):
    p = Path(path)
    if not p.exists():
        return {}, [f"case file not found: {p}"]
    try:
        value = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            return {}, ["case.json root must be an object"]
        return value, []
    except Exception as exc:
        return {}, [f"cannot read case.json: {type(exc).__name__}: {exc}"]


def base_result(case, args):
    result = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "status": "partial",
        "mode": getattr(args, "mode", None),
        "sources": [],
        "uncertainty": ["Run has not completed; artifacts may be absent or incomplete."],
        "change_records": [],
        "exceptions": [],
        "outputs": {},
    }
    for field in contract_fields(case):
        if field not in result:
            result[field] = None
    return result


def persist_result(path, result):
    write_json(path, result)


def clear_previous_artifacts(output):
    """Prevent a failed rerun from presenting stale success artifacts as current."""
    for filename in list(ARTIFACT_FILES.values()) + ["verification_summary.json"]:
        path = output / filename
        if path.is_file():
            path.unlink()
    for directory, suffix in (
        (output / "figures", ".png"),
        (output / "figure_data", ".csv"),
        (output / "code", ".py"),
    ):
        if directory.is_dir():
            for path in directory.glob(f"*{suffix}"):
                if path.is_file():
                    path.unlink()


def resolve_data_path(value, case_path):
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(case_path).resolve().parent / path
    return path.resolve()


def read_source(path, table, pd):
    if not path.exists() or not path.is_file():
        raise PipelineError(f"input data file not found: {path}")
    suffix = path.suffix.lower()
    try:
        if suffix in (".sqlite", ".sqlite3", ".db"):
            source_format = "sqlite"
            if not table:
                raise PipelineError("--table is required for SQLite input")
            # Read-only URI prevents accidental journal/write operations.
            connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            try:
                quoted = str(table).replace('"', '""')
                frame = pd.read_sql_query(f'SELECT * FROM "{quoted}"', connection)
            finally:
                connection.close()
        elif suffix in (".tsv", ".tab"):
            source_format = "tsv"
            frame = pd.read_csv(path, sep="\t")
        elif suffix == ".csv":
            source_format = "csv"
            frame = pd.read_csv(path)
        else:
            raise PipelineError("unsupported data extension; use .csv, .tsv/.tab, .sqlite/.sqlite3/.db")
    except PipelineError:
        raise
    except Exception as exc:
        raise PipelineError(f"failed to read {source_format if 'source_format' in locals() else 'input'}: {type(exc).__name__}: {exc}") from exc
    if frame.shape[1] == 0:
        raise PipelineError("input has no columns")
    return frame, {"path": str(path), "sha256": sha256_file(path), "format": source_format, "table": table if source_format == "sqlite" else None}


def field_profile(frame):
    profiles = []
    for column in frame.columns:
        series = frame[column]
        profile = {
            "column": str(column),
            "dtype": str(series.dtype),
            "rows": int(len(series)),
            "non_missing": int(series.notna().sum()),
            "missing": int(series.isna().sum()),
            "unique": int(series.nunique(dropna=True)),
        }
        if pd_api_is_numeric(series):
            numeric = series.dropna()
            profile.update({
                "min": float(numeric.min()) if len(numeric) else None,
                "max": float(numeric.max()) if len(numeric) else None,
                "mean": float(numeric.mean()) if len(numeric) else None,
            })
        profiles.append(profile)
    return profiles


def pd_api_is_numeric(series):
    # Kept as a helper so field_profile remains independent of imported module globals.
    return str(series.dtype) != "object" and str(series.dtype) != "string" and (
        "int" in str(series.dtype).lower() or "float" in str(series.dtype).lower() or "bool" in str(series.dtype).lower()
    )


def add_step(steps, name, rows_in, rows_out, affected, rule):
    steps.append({
        "step": name,
        "rows_in": int(rows_in),
        "rows_out": int(rows_out),
        "affected_rows": int(affected),
        "rule": rule,
    })


def clean_frame(raw, args, features, np, pd):
    if len(raw) == 0:
        raise PipelineError("input table is empty")
    analysis_columns = list(dict.fromkeys(([args.group] if args.mode == "grouped" else [args.target]) + features))
    missing_columns = [column for column in analysis_columns if column not in raw.columns]
    if missing_columns:
        raise PipelineError("required column(s) missing: " + ", ".join(missing_columns))
    if len(set(raw.columns)) != len(raw.columns):
        raise PipelineError("duplicate column names are not supported")

    steps = []
    change_records = []
    rows_in = len(raw)
    duplicate_mask = raw.duplicated(keep="first")
    duplicate_count = int(duplicate_mask.sum())
    frame = raw.loc[~duplicate_mask].copy()
    frame.insert(0, "__source_row", np.flatnonzero(~duplicate_mask.to_numpy()) + 1)
    add_step(steps, "exact_duplicates", rows_in, len(frame), duplicate_count, "Remove fully duplicated rows across all source columns; keep first occurrence.")
    if duplicate_count:
        change_records.append({"type": "exact_duplicates_removed", "affected_rows": duplicate_count, "rule": "keep_first"})

    numeric_columns = list(features) + ([args.target] if args.mode == "continuous" else [])
    numeric_columns = list(dict.fromkeys(numeric_columns))
    before = len(frame)
    for column in numeric_columns:
        try:
            frame[column] = pd.to_numeric(frame[column], errors="raise")
        except Exception as exc:
            raise PipelineError(f"column {column!r} is not numeric: {type(exc).__name__}: {exc}") from exc
    add_step(steps, "numeric_type_validation", before, len(frame), 0, "Validate target/features with pandas.to_numeric(errors='raise'); no silent coercion.")

    imputations = []
    if args.missing == "complete":
        before = len(frame)
        missing_mask = frame[analysis_columns].isna().any(axis=1)
        affected = int(missing_mask.sum())
        frame = frame.loc[~missing_mask].copy()
        add_step(steps, "missing_complete_case", before, len(frame), affected, "Drop rows with missing values in explicitly selected analysis columns only.")
        if affected:
            change_records.append({"type": "missing_rows_removed", "policy": "complete", "affected_rows": affected, "columns": analysis_columns})
    else:
        categorical = [args.group] if args.mode == "grouped" else []
        before = len(frame)
        categorical_missing = frame[categorical].isna().any(axis=1) if categorical else np.zeros(len(frame), dtype=bool)
        affected_categorical = int(np.asarray(categorical_missing).sum())
        frame = frame.loc[~np.asarray(categorical_missing)].copy()
        add_step(steps, "missing_categorical", before, len(frame), affected_categorical, "Median mode cannot impute grouping labels; drop missing group labels.")
        if affected_categorical:
            change_records.append({"type": "missing_group_rows_removed", "affected_rows": affected_categorical})
        for column in numeric_columns:
            missing = frame[column].isna()
            count = int(missing.sum())
            if not count:
                continue
            nonmissing = frame[column].dropna()
            if nonmissing.empty:
                raise PipelineError(f"cannot median-impute all-missing column: {column}")
            median = float(nonmissing.median())
            indicator = f"{column}__missing_indicator"
            if indicator in frame.columns:
                raise PipelineError(f"missing-indicator name collides with source column: {indicator}")
            frame[indicator] = missing.astype(int)
            frame.loc[missing, column] = median
            imputations.append({"column": column, "median": median, "affected_rows": count, "indicator": indicator})
            change_records.append({"type": "median_imputation", "column": column, "median": median, "affected_rows": count, "indicator": indicator})
        add_step(steps, "missing_numeric_median", len(frame), len(frame), sum(item["affected_rows"] for item in imputations), "Fill numeric analysis columns with their observed median; retain per-column 0/1 indicators. affected_rows counts cell imputations.")

    if len(frame) == 0:
        raise PipelineError("no rows remain after cleaning")
    if args.mode == "grouped" and frame[args.group].nunique(dropna=True) < 2:
        # Preserve output for inspection; statistical stage will return null omnibus rather than fail.
        pass
    cleaning = {
        "rows_in": int(rows_in),
        "rows_out": int(len(frame)),
        "rows_removed": int(rows_in - len(frame)),
        "missing_policy": args.missing,
        "analysis_columns": analysis_columns,
        "numeric_columns": numeric_columns,
        "steps": steps,
        "imputations": imputations,
        "iqr_policy": "flag_only_no_rows_removed",
        "source_row_column": "__source_row",
    }
    return frame.reset_index(drop=True), cleaning, change_records


def make_outlier_flags(frame, args, features, np, pd):
    variables = list(features) + ([args.target] if args.mode == "continuous" else [])
    variables = list(dict.fromkeys(variables))
    records = []
    if args.mode == "grouped":
        scopes = [(str(label), indices) for label, indices in frame.groupby(args.group, dropna=False, sort=False).groups.items()]
    else:
        scopes = [("overall", frame.index)]
    for variable in variables:
        for scope, indices in scopes:
            subset = frame.loc[indices]
            values = subset[variable].astype(float)
            q1 = float(values.quantile(0.25))
            q3 = float(values.quantile(0.75))
            iqr = q3 - q1
            lower = q1 - 1.5 * iqr
            upper = q3 + 1.5 * iqr
            for idx, value in values.items():
                records.append({
                    "__source_row": int(frame.at[idx, "__source_row"]),
                    "variable": variable,
                    "scope": scope,
                    "value": float(value),
                    "q1": q1,
                    "q3": q3,
                    "iqr": iqr,
                    "lower_fence": lower,
                    "upper_fence": upper,
                    "is_outlier": int(value < lower or value > upper),
                    "action": "flag_only",
                })
    return pd.DataFrame.from_records(records)


def shapiro_result(values, stats):
    n = len(values)
    if n < 3:
        return {"statistic": None, "p_value": None, "normal": False, "reason": "requires_n_at_least_3"}
    if np_unique_count(values) < 2:
        return {"statistic": None, "p_value": None, "normal": False, "reason": "constant_group"}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            test = stats.shapiro(values)
        normal = bool(test.pvalue > 0.05)
        return {"statistic": float(test.statistic), "p_value": float(test.pvalue), "normal": normal, "reason": None}
    except Exception as exc:
        return {"statistic": None, "p_value": None, "normal": False, "reason": f"shapiro_failed:{type(exc).__name__}"}


def np_unique_count(values):
    return len(set(float(value) for value in values))


def eta_squared(groups):
    all_values = [float(value) for group in groups for value in group]
    if not all_values:
        return None
    grand = sum(all_values) / len(all_values)
    ss_between = sum(len(group) * (float(group.mean()) - grand) ** 2 for group in groups)
    ss_total = sum((value - grand) ** 2 for value in all_values)
    return float(ss_between / ss_total) if ss_total > 0 else None


def welch_anova(groups, stats):
    k = len(groups)
    ns = [len(group) for group in groups]
    variances = [float(group.var(ddof=1)) for group in groups]
    if k < 2 or any(n < 2 for n in ns):
        return {"statistic": None, "p_value": None, "df1": k - 1, "df2": None, "reason_null": "welch_requires_each_group_n_at_least_2"}
    if any(variance <= 0 for variance in variances):
        return {"statistic": None, "p_value": None, "df1": k - 1, "df2": None, "reason_null": "welch_undefined_for_zero_within_group_variance"}
    means = [float(group.mean()) for group in groups]
    weights = [n / variance for n, variance in zip(ns, variances)]
    weight_sum = sum(weights)
    weighted_mean = sum(w * mean for w, mean in zip(weights, means)) / weight_sum
    numerator = sum(w * (mean - weighted_mean) ** 2 for w, mean in zip(weights, means)) / (k - 1)
    correction_sum = sum((1 - w / weight_sum) ** 2 / (n - 1) for w, n in zip(weights, ns))
    denominator = 1 + 2 * (k - 2) / (k ** 2 - 1) * correction_sum
    statistic = numerator / denominator
    df2 = (k ** 2 - 1) / (3 * correction_sum)
    p_value = float(stats.f.sf(statistic, k - 1, df2))
    return {"statistic": float(statistic), "p_value": p_value, "df1": k - 1, "df2": float(df2), "reason_null": None}


def omnibus_test(method, groups, stats):
    if len(groups) < 2:
        return {"statistic": None, "p_value": None, "reason_null": "requires_at_least_two_groups"}
    all_values = [float(value) for group in groups for value in group]
    if not all_values or np_unique_count(all_values) < 2:
        return {"statistic": None, "p_value": None, "reason_null": "all_analysis_values_are_constant"}
    if method == "classic_anova":
        if any(len(group) < 2 for group in groups):
            return {"statistic": None, "p_value": None, "reason_null": "anova_requires_each_group_n_at_least_2"}
        try:
            test = stats.f_oneway(*groups)
            return {"statistic": float(test.statistic), "p_value": float(test.pvalue), "df1": len(groups) - 1, "df2": int(sum(len(g) for g in groups) - len(groups)), "reason_null": None}
        except Exception as exc:
            return {"statistic": None, "p_value": None, "reason_null": f"anova_failed:{type(exc).__name__}"}
    if method == "welch_anova":
        return welch_anova(groups, stats)
    if any(len(group) < 1 for group in groups) or len(all_values) < 3:
        return {"statistic": None, "p_value": None, "reason_null": "kruskal_requires_observations_in_two_groups_and_total_n_at_least_3"}
    try:
        test = stats.kruskal(*groups)
        n = len(all_values)
        k = len(groups)
        epsilon = (float(test.statistic) - k + 1) / (n - k) if n > k else None
        return {"statistic": float(test.statistic), "p_value": float(test.pvalue), "df": k - 1, "epsilon_squared": epsilon, "reason_null": None}
    except Exception as exc:
        return {"statistic": None, "p_value": None, "reason_null": f"kruskal_failed:{type(exc).__name__}"}


def holm_adjust(tests, p_key="p_value"):
    valid = [(index, float(test[p_key])) for index, test in enumerate(tests) if test.get(p_key) is not None]
    valid.sort(key=lambda item: (item[1], item[0]))
    m = len(valid)
    running = 0.0
    for rank, (index, p_value) in enumerate(valid):
        adjusted = min(1.0, (m - rank) * p_value)
        running = max(running, adjusted)
        tests[index]["p_adjusted_holm"] = float(min(1.0, running))
        tests[index]["holm_rank"] = rank + 1
    for test in tests:
        if test.get(p_key) is None:
            test["p_adjusted_holm"] = None
            test["holm_rank"] = None
    return m


def pooled_effect(x, y, name):
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return {"name": name, "value": None, "reason": "requires_n_at_least_2_per_group"}
    vx, vy = float(x.var(ddof=1)), float(y.var(ddof=1))
    pooled = ((nx - 1) * vx + (ny - 1) * vy) / (nx + ny - 2)
    value = (float(x.mean()) - float(y.mean())) / pooled ** 0.5 if pooled > 0 else None
    return {"name": name, "value": value, "reason": None if pooled > 0 else "zero_pooled_variance"}


def pairwise_test(method, label1, label2, x, y, stats):
    test = {"group1": label1, "group2": label2, "n1": len(x), "n2": len(y), "method": None, "statistic": None, "p_value": None, "reason_null": None, "effect_size": None}
    if method in ("classic_anova", "welch_anova"):
        equal = method == "classic_anova"
        test["method"] = "student_t" if equal else "welch_t"
        effect_name = "cohens_d_pooled" if equal else "cohens_d_pooled_descriptive_not_welch_adjusted"
        test["effect_size"] = pooled_effect(x, y, effect_name)
        if len(x) < 2 or len(y) < 2:
            test["reason_null"] = "t_test_requires_n_at_least_2_per_group"
            return test
        if np_unique_count(x) == 1 and np_unique_count(y) == 1:
            test["reason_null"] = "constant_pair_t_test_undefined"
            return test
        try:
            result = stats.ttest_ind(x, y, equal_var=equal)
            test["statistic"], test["p_value"] = float(result.statistic), float(result.pvalue)
        except Exception as exc:
            test["reason_null"] = f"t_test_failed:{type(exc).__name__}"
        return test
    test["method"] = "mann_whitney_u_two_sided"
    test["effect_size"] = {"name": "rank_biserial_from_u_group1", "value": None, "reason": None}
    if len(x) < 1 or len(y) < 1:
        test["reason_null"] = "requires_at_least_one_observation_per_group"
        return test
    if np_unique_count(x) == 1 and np_unique_count(y) == 1:
        test["reason_null"] = "constant_pair_rank_test_not_estimated"
        return test
    try:
        result = stats.mannwhitneyu(x, y, alternative="two-sided", method="auto")
        test["statistic"], test["p_value"] = float(result.statistic), float(result.pvalue)
        test["effect_size"]["value"] = float(2 * result.statistic / (len(x) * len(y)) - 1)
    except Exception as exc:
        test["reason_null"] = f"mann_whitney_failed:{type(exc).__name__}"
    return test


def grouped_statistics(frame, group_column, features, stats):
    results = []
    for feature in features:
        grouped = [(str(label), part[feature].astype(float)) for label, part in frame.groupby(group_column, sort=True, dropna=False)]
        labels = [item[0] for item in grouped]
        arrays = [item[1] for item in grouped]
        descriptions = []
        for label, values in grouped:
            descriptions.append({
                "label": label,
                "n": int(len(values)),
                "mean": float(values.mean()),
                "sd": float(values.std(ddof=1)) if len(values) >= 2 else None,
                "median": float(values.median()),
                "shapiro": shapiro_result(values, stats),
            })
        levene = {"statistic": None, "p_value": None, "equal_variance": False, "center": "median", "reason": None}
        if len(arrays) < 2 or any(len(array) < 2 for array in arrays):
            levene["reason"] = "requires_two_groups_each_with_n_at_least_2"
        elif np_unique_count([v for array in arrays for v in array]) < 2:
            levene["reason"] = "all_values_constant"
        else:
            try:
                test = stats.levene(*arrays, center="median")
                levene.update({"statistic": float(test.statistic), "p_value": float(test.pvalue), "equal_variance": bool(test.pvalue > 0.05)})
            except Exception as exc:
                levene["reason"] = f"levene_failed:{type(exc).__name__}"
        all_normal = all(item["shapiro"]["normal"] is True for item in descriptions)
        if all_normal and levene.get("p_value") is not None and levene["equal_variance"]:
            method = "classic_anova"
            reason = "all_groups_shapiro_p_gt_0.05_and_levene_p_gt_0.05"
        elif all_normal and levene.get("p_value") is not None:
            method = "welch_anova"
            reason = "all_groups_shapiro_p_gt_0.05_and_levene_p_le_0.05"
        else:
            method = "kruskal_wallis"
            reason = "normality_not_established_or_variance_test_unavailable"
        omni = {"method": method, "reason": reason}
        omni.update(omnibus_test(method, arrays, stats))
        if method == "kruskal_wallis":
            effect = {"name": "epsilon_squared", "value": omni.pop("epsilon_squared", None), "definition": "(H-k+1)/(N-k); unclamped, may be negative under the null."}
        elif method == "welch_anova":
            effect = {"name": "eta_squared_descriptive_not_welch_adjusted", "value": eta_squared(arrays), "definition": "Classical descriptive SS_between/SS_total on observed groups; not a Welch-adjusted inferential effect size."}
        else:
            effect = {"name": "eta_squared", "value": eta_squared(arrays), "definition": "SS_between/SS_total for classical one-way ANOVA."}
        omni["effect_size"] = effect
        pairwise = [pairwise_test(method, labels[i], labels[j], arrays[i], arrays[j], stats) for i, j in itertools.combinations(range(len(arrays)), 2)]
        m = holm_adjust(pairwise)
        results.append({
            "feature": feature,
            "groups": descriptions,
            "assumptions": {"levene": levene, "alpha": 0.05, "normality_rule": "all group Shapiro p > 0.05"},
            "omnibus": omni,
            "pairwise_tests": pairwise,
            "pairwise_family": {"name": f"all_group_pairs_within_feature:{feature}", "m": m},
        })
    m = holm_adjust([item["omnibus"] for item in results])
    return results, {"name": "all_feature_omnibus_tests", "m": m}


def continuous_statistics(frame, target, features, np, pd, stats):
    feature_results = []
    for feature in features:
        x = frame[feature].astype(float)
        y = frame[target].astype(float)
        spear = {"n": int(len(frame)), "rho": None, "p_value": None, "reason_null": None}
        if len(frame) < 3:
            spear["reason_null"] = "spearman_requires_n_at_least_3"
        elif np_unique_count(x) < 2 or np_unique_count(y) < 2:
            spear["reason_null"] = "constant_target_or_feature"
        else:
            try:
                result = stats.spearmanr(x, y)
                spear["rho"], spear["p_value"] = float(result.statistic), float(result.pvalue)
            except Exception as exc:
                spear["reason_null"] = f"spearman_failed:{type(exc).__name__}"
        feature_results.append({"feature": feature, "spearman": spear})
    m = holm_adjust([item["spearman"] for item in feature_results])

    y_raw = frame[target].astype(float).to_numpy()
    varying = [feature for feature in features if np_unique_count(frame[feature]) >= 2 and float(frame[feature].std(ddof=1)) > 0]
    excluded = [{"feature": feature, "reason": "zero_sample_variance"} for feature in features if feature not in varying]
    ols = {"status": "not_estimated", "reason_null": None, "standardization": "sample mean and sd ddof=1 for target and predictors", "excluded_features": excluded}
    internal = {"varying": varying}
    if len(varying) == 0:
        ols["reason_null"] = "no_nonconstant_predictors"
    elif len(frame) < 3:
        ols["reason_null"] = "ols_requires_n_at_least_3"
    else:
        y_sd = float(frame[target].std(ddof=1))
        if y_sd == 0:
            ols["reason_null"] = "constant_target"
        else:
            z_columns = []
            for feature in varying:
                series = frame[feature].astype(float)
                z_columns.append(((series - float(series.mean())) / float(series.std(ddof=1))).to_numpy())
            z = np.column_stack(z_columns)
            y = (y_raw - float(y_raw.mean())) / y_sd
            xmat = np.column_stack([np.ones(len(frame)), z])
            rank = int(np.linalg.matrix_rank(xmat))
            parameter_count = xmat.shape[1]
            df_resid = len(frame) - parameter_count
            if rank < parameter_count:
                ols["reason_null"] = "design_matrix_rank_deficient"
            elif df_resid <= 0:
                ols["reason_null"] = "residual_degrees_of_freedom_must_be_positive"
            else:
                beta, _, _, _ = np.linalg.lstsq(xmat, y, rcond=None)
                fitted = xmat @ beta
                residual = y - fitted
                sse = float(residual @ residual)
                centered = y - float(y.mean())
                sst = float(centered @ centered)
                mse = sse / df_resid
                xtx_inv = np.linalg.pinv(xmat.T @ xmat)
                covariance = mse * xtx_inv
                se = np.sqrt(np.maximum(np.diag(covariance), 0))
                t_values = np.divide(beta, se, out=np.full_like(beta, np.nan), where=se > 0)
                p_values = 2 * stats.t.sf(np.abs(t_values), df_resid)
                critical = float(stats.t.ppf(0.975, df_resid))
                r2 = 1 - sse / sst if sst > 0 else None
                adjusted = 1 - (1 - r2) * (len(frame) - 1) / df_resid if r2 is not None else None
                vifs = []
                for j, feature in enumerate(varying):
                    if len(varying) == 1:
                        vifs.append({"vif": 1.0, "vif_reason": None})
                        continue
                    response = z[:, j]
                    others = np.column_stack([np.ones(len(frame)), np.delete(z, j, axis=1)])
                    other_beta, _, _, _ = np.linalg.lstsq(others, response, rcond=None)
                    other_resid = response - others @ other_beta
                    other_sse = float(other_resid @ other_resid)
                    other_sst = float(((response - response.mean()) @ (response - response.mean())))
                    other_r2 = 1 - other_sse / other_sst if other_sst > 0 else 1.0
                    if 1 - other_r2 <= 1e-12:
                        vifs.append({"vif": None, "vif_reason": "perfect_or_numerically_perfect_collinearity"})
                    else:
                        vifs.append({"vif": float(1 / (1 - other_r2)), "vif_reason": None})
                coefficients = []
                terms = ["intercept_standardized"] + varying
                for index, term in enumerate(terms):
                    coefficients.append({
                        "term": term,
                        "beta": float(beta[index]),
                        "se": float(se[index]),
                        "t": float(t_values[index]),
                        "p_value": float(p_values[index]),
                        "ci95": [float(beta[index] - critical * se[index]), float(beta[index] + critical * se[index])],
                        "vif": None if index == 0 else vifs[index - 1]["vif"],
                        "vif_reason": None if index == 0 else vifs[index - 1]["vif_reason"],
                    })
                ols.update({
                    "status": "estimated", "reason_null": None, "n": int(len(frame)), "parameter_count": int(parameter_count),
                    "df_resid": int(df_resid), "r2": r2, "adjusted_r2": adjusted, "coefficients": coefficients,
                })
                internal.update({"xmat": xmat, "xtx_inv": xtx_inv, "fitted": fitted, "residual": residual, "mse": mse, "parameter_count": parameter_count})
    residual_diagnostics = {"shapiro": {"statistic": None, "p_value": None, "reason": "ols_not_estimated"}, "cook_distance": {}}
    if ols["status"] == "estimated":
        residual = internal["residual"]
        residual_diagnostics["shapiro"] = shapiro_result(residual, stats)
        xmat, xtx_inv = internal["xmat"], internal["xtx_inv"]
        leverage = np.einsum("ij,jk,ik->i", xmat, xtx_inv, xmat)
        denominator = internal["parameter_count"] * internal["mse"]
        if denominator <= 0:
            cook = np.full(len(frame), np.nan)
            reason = "zero_residual_mean_square"
        else:
            cook = residual ** 2 / denominator * leverage / np.maximum(1 - leverage, 1e-15) ** 2
            reason = None
        finite = cook[np.isfinite(cook)]
        cook_summary = {
            "n": int(len(cook)), "max": float(np.max(finite)) if finite.size else None,
            "mean": float(np.mean(finite)) if finite.size else None, "median": float(np.median(finite)) if finite.size else None,
            "p95": float(np.percentile(finite, 95)) if finite.size else None,
            "count_gt_4_over_n": int(np.sum(cook > 4 / len(cook))), "reason_null": reason,
            "max_source_row": int(frame.iloc[int(np.nanargmax(cook))]["__source_row"]) if finite.size else None,
        }
        residual_diagnostics["cook_distance"] = cook_summary
        internal["cook"] = cook
    return {"features": feature_results, "spearman_family": {"name": "all_feature_spearman_tests", "m": m}, "ols": ols, "residual_diagnostics": residual_diagnostics}, internal


def safe_stem(value):
    import hashlib
    readable = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value)).strip("._")[:60] or "feature"
    return readable + "-" + hashlib.sha1(str(value).encode("utf-8")).hexdigest()[:8]


def save_figure(fig, png_path):
    fig.savefig(png_path, dpi=150, bbox_inches="tight", metadata={"Software": "statistical-evidence-studio"})
    fig.clf()


def make_figures(frame, args, features, statistics, internal, output, np, plt, pd):
    figures_dir = output / "figures"
    data_dir = output / "figure_data"
    figures_dir.mkdir(exist_ok=True)
    data_dir.mkdir(exist_ok=True)
    entries = []
    source_hash = statistics["source"]["sha256"]

    def register(entry, png_path, data_path, figure_data):
        figure_data.to_csv(data_path, index=False)
        save_figure(entry.pop("fig"), png_path)
        entry.update({
            "path": str(png_path.relative_to(output)), "sha256": sha256_file(png_path),
            "figure_data": str(data_path.relative_to(output)), "figure_data_sha256": sha256_file(data_path),
            "dpi": 150, "source_sha256": source_hash,
        })
        entries.append(entry)

    if args.mode == "grouped":
        for result in statistics["grouped_results"]:
            feature = result["feature"]
            stem = safe_stem(feature)
            labels = [group["label"] for group in result["groups"]]
            label_positions = {label: index + 1 for index, label in enumerate(labels)}
            rng = np.random.default_rng(args.seed + len(entries))
            data = frame[[args.group, feature, "__source_row"]].copy()
            data["group_label"] = data[args.group].astype(str)
            data["x_position"] = data["group_label"].map(label_positions)
            data["x_jitter"] = data["x_position"] + rng.uniform(-0.16, 0.16, len(data))
            data = data.rename(columns={feature: "value"})
            fig, ax = plt.subplots(figsize=(7.2, 4.8))
            arrays = [frame.loc[frame[args.group].astype(str) == label, feature].astype(float).to_numpy() for label in labels]
            ax.boxplot(arrays, positions=range(1, len(labels) + 1), widths=0.5, showfliers=True)
            ax.scatter(data["x_jitter"], data["value"], s=18, alpha=0.65, color="#165a72", edgecolors="none")
            ax.set_xticks(range(1, len(labels) + 1), labels)
            ax.set_xlabel(str(args.group))
            ax.set_ylabel(str(feature))
            omni = result["omnibus"]
            ax.set_title(f"{feature}: {omni['method']}; raw n={len(frame)}")
            ax.grid(axis="y", alpha=0.2)
            register({"fig": fig, "kind": "boxplot_with_raw_scatter", "feature": feature, "n": len(frame), "n_by_group": {label: int((data["group_label"] == label).sum()) for label in labels}, "aggregation": "box=median/IQR; all raw observations overlaid; jitter=x only", "x_axis": str(args.group), "y_axis": str(feature), "seed": args.seed + len(entries)}, figures_dir / f"{stem}.png", data_dir / f"{stem}.csv", data)
        ranking = statistics.get("effect_size_ranking", [])
        estimated = [item for item in ranking if item.get("effect_value") is not None]
        if estimated:
            data = pd.DataFrame(estimated)
            ordered = list(reversed(estimated))
            labels = [item["feature"] for item in ordered]
            values = [item["effect_value"] for item in ordered]
            fig, ax = plt.subplots(figsize=(7.2, max(3.2, 0.55 * len(ordered) + 1.8)))
            ax.barh(range(len(ordered)), values, color="#165a72")
            ax.set_yticks(range(len(ordered)), labels)
            ax.axvline(0, color="#555555", linewidth=0.8)
            ax.set_xlabel(estimated[0]["effect_name"] if len({item["effect_name"] for item in estimated}) == 1 else "method-specific effect size")
            ax.set_ylabel("feature")
            ax.set_title("Feature discrimination ranking (descriptive effect sizes)")
            ax.grid(axis="x", alpha=0.2)
            register({"fig": fig, "kind": "effect_size_ranking", "feature": None, "n": len(frame), "aggregation": "one omnibus effect size per feature; bars sorted descending; methods recorded in figure_data", "x_axis": "effect size", "y_axis": "feature", "seed": args.seed}, figures_dir / "effect_size_ranking.png", data_dir / "effect_size_ranking.csv", data)
    else:
        target = args.target
        continuous = statistics["continuous_results"]
        for feature_result in continuous["features"]:
            feature = feature_result["feature"]
            stem = safe_stem(feature + "__scatter")
            x = frame[feature].astype(float).to_numpy()
            y = frame[target].astype(float).to_numpy()
            fit = np.full(len(frame), np.nan)
            if len(frame) >= 2 and np_unique_count(x) >= 2:
                design = np.column_stack([np.ones(len(frame)), x])
                coef, _, _, _ = np.linalg.lstsq(design, y, rcond=None)
                fit = design @ coef
            data = frame[["__source_row"]].copy()
            data[feature], data[target], data["univariate_visual_fit"] = x, y, fit
            fig, ax = plt.subplots(figsize=(6.4, 4.8))
            ax.scatter(x, y, s=24, alpha=0.7, color="#165a72", edgecolors="none")
            if np.isfinite(fit).all():
                order = np.argsort(x)
                ax.plot(x[order], fit[order], color="#b33b32", linewidth=1.8, label="univariate OLS visual fit")
                ax.legend()
            ax.set_xlabel(str(feature))
            ax.set_ylabel(str(target))
            ax.set_title(f"{feature} vs {target}; n={len(frame)}")
            ax.grid(alpha=0.2)
            register({"fig": fig, "kind": "scatter_with_univariate_visual_fit", "feature": feature, "n": len(frame), "aggregation": "none; red line is univariate OLS visualization, not the multivariable standardized coefficient", "x_axis": str(feature), "y_axis": str(target), "seed": args.seed}, figures_dir / f"{stem}.png", data_dir / f"{stem}.csv", data)
        ols = continuous["ols"]
        if ols["status"] == "estimated":
            stem = "residual_diagnostics"
            fitted, residual, cook = internal["fitted"], internal["residual"], internal["cook"]
            data = frame[["__source_row"]].copy()
            data["fitted_standardized_target"] = fitted
            data["residual_standardized_target"] = residual
            data["cook_distance"] = cook
            fig, ax = plt.subplots(figsize=(6.4, 4.8))
            scatter = ax.scatter(fitted, residual, c=cook, s=26, alpha=0.75, cmap="viridis", edgecolors="none")
            ax.axhline(0, color="#b33b32", linewidth=1.2)
            fig.colorbar(scatter, ax=ax, label="Cook distance")
            ax.set_xlabel("Fitted standardized target")
            ax.set_ylabel("Residual (standardized target)")
            ax.set_title(f"Multivariable OLS residuals; n={len(frame)}")
            ax.grid(alpha=0.2)
            register({"fig": fig, "kind": "residual_vs_fitted_with_cook_distance", "feature": None, "n": len(frame), "aggregation": "none; residual and fitted values from standardized multivariable OLS", "x_axis": "Fitted standardized target", "y_axis": "Residual (standardized target)", "seed": args.seed}, figures_dir / f"{stem}.png", data_dir / f"{stem}.csv", data)
    return {"source_sha256": source_hash, "dpi": 150, "figures": entries}


def update_artifacts(result, output, case):
    artifacts = {}
    for key, filename in ARTIFACT_FILES.items():
        if (output / filename).is_file():
            artifacts[key] = filename
    if (output / "figures").is_dir():
        artifacts["figures"] = "figures/"
    if (output / "figure_data").is_dir():
        artifacts["figure_data"] = "figure_data/"
    if (output / "code").is_dir():
        artifacts["code"] = "code/"
    result["outputs"] = artifacts
    for field in contract_fields(case):
        if field in {"schema_version", "case_id", "status", "mode", "sources", "uncertainty", "change_records", "exceptions", "outputs"}:
            continue
        value = resolve_output_field(field)
        if isinstance(value, str):
            target = output / value.rstrip("/")
            result[field] = value if target.exists() else None
        elif isinstance(value, list):
            present = [item for item in value if (output / item.rstrip("/")).exists()]
            result[field] = present or None
        else:
            result[field] = value


def write_run_manifest(output, args, source, versions):
    """Copy the exact running code and record runtime versions for replay."""

    code_dir = output / "code"
    code_dir.mkdir(exist_ok=True)
    code_files = []
    for name in ("evidence_pipeline.py", "evidence_common.py", "evidence_report.py", "verify_evidence.py"):
        origin = Path(__file__).resolve().with_name(name)
        destination = code_dir / name
        shutil.copyfile(origin, destination)
        code_files.append({"path": str(destination.relative_to(output)), "sha256": sha256_file(destination)})
    manifest = {
        "schema_version": "statistical-evidence-run/1.0",
        "arguments": vars(args),
        "source": source,
        "runtime": {"python": platform.python_version(), **versions},
        "code_files": code_files,
        "notes": [
            "Code copies are the exact files used by this run; no formal-case answers are embedded.",
            "Statistics and figures must be regenerated from the recorded input rather than copied between cases.",
        ],
    }
    write_json(output / "run_manifest.json", manifest)


def run(args, case, result, output):
    try:
        import numpy as np
        import pandas as pd
        from scipy import stats
        import matplotlib
        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
    except Exception as exc:
        raise PipelineError(f"missing or unusable dependency: {type(exc).__name__}: {exc}") from exc

    features = []
    for item in args.features:
        features.extend(part.strip() for part in item.split(",") if part.strip())
    features = list(dict.fromkeys(features))
    if not features:
        raise PipelineError("at least one non-empty --features column is required")
    if args.mode == "grouped":
        if not args.group:
            raise PipelineError("--group is required in grouped mode")
        if args.target:
            raise PipelineError("--target is not used in grouped mode; omit it")
    else:
        if not args.target:
            raise PipelineError("--target is required in continuous mode")
        if args.group:
            raise PipelineError("--group is not used in continuous mode; omit it")
        if args.target in features:
            raise PipelineError("continuous target must not also be a predictor")
    if args.mode == "grouped" and args.group in features:
        raise PipelineError("group column must not also be a feature")

    data_path = resolve_data_path(args.data, args.case)
    raw, source = read_source(data_path, args.table, pd)
    result["sources"] = [source]
    result["change_records"] = []
    persist_result(output / "result.json", result)
    profiles = field_profile(raw)
    frame, cleaning, changes = clean_frame(raw, args, features, np, pd)
    result["change_records"] = changes
    frame.to_csv(output / "cleaned_data.csv", index=False)
    outliers = make_outlier_flags(frame, args, features, np, pd)
    outliers.to_csv(output / "outlier_flags.csv", index=False)
    write_json(output / "cleaning_log.json", cleaning)
    update_artifacts(result, output, case)
    persist_result(output / "result.json", result)

    uncertainty = [
        "Observational associations and between-group differences do not establish causation.",
        "Shapiro and Levene use alpha=0.05 as routing rules, not proof that assumptions are true; independence is not tested by this pipeline.",
        "IQR and Cook-distance flags are diagnostics only and never cause automatic row deletion.",
        "Holm families are feature-level omnibus tests and within-feature group pairs; Spearman uses a separate feature family.",
    ]
    statistics = {
        "schema_version": SCHEMA_VERSION,
        "status": "success",
        "mode": args.mode,
        "group": args.group if args.mode == "grouped" else None,
        "target": args.target if args.mode == "continuous" else None,
        "features": features,
        "seed": args.seed,
        "source": source,
        "field_profile": profiles,
        "cleaning": cleaning,
        "uncertainty": uncertainty,
    }
    internal = {}
    if args.mode == "grouped":
        grouped, family = grouped_statistics(frame, args.group, features, stats)
        statistics["grouped_results"] = grouped
        statistics["omnibus_family"] = family
        ranking = []
        for item in grouped:
            omnibus = item["omnibus"]
            effect = omnibus.get("effect_size", {})
            ranking.append({
                "feature": item["feature"],
                "method": omnibus.get("method"),
                "effect_name": effect.get("name"),
                "effect_value": effect.get("value"),
                "p_value": omnibus.get("p_value"),
                "p_adjusted_holm": omnibus.get("p_adjusted_holm"),
            })
        ranking.sort(key=lambda item: (
            item["effect_value"] is None,
            -item["effect_value"] if item["effect_value"] is not None else 0.0,
            item["feature"],
        ))
        for rank, item in enumerate(ranking, start=1):
            item["rank"] = rank
        statistics["effect_size_ranking"] = ranking
    else:
        continuous, internal = continuous_statistics(frame, args.target, features, np, pd, stats)
        statistics["continuous_results"] = continuous
    manifest = make_figures(frame, args, features, statistics, internal, output, np, plt, pd)
    statistics["figures"] = manifest["figures"]
    write_json(output / "figures_manifest.json", manifest)
    write_json(output / "statistics.json", statistics)
    # The exact same renderer is imported by verify_evidence.py.
    (output / "report.md").write_text(render_report(clean_json(statistics)), encoding="utf-8")
    write_run_manifest(output, args, source, {
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": __import__("scipy").__version__,
        "matplotlib": matplotlib.__version__,
    })
    result["uncertainty"] = uncertainty
    result["status"] = "success"
    result["exceptions"] = []
    update_artifacts(result, output, case)
    reserved = {"schema_version", "case_id", "status", "mode", "sources", "uncertainty", "change_records", "exceptions", "outputs"}
    unrecognized = [field for field in contract_fields(case) if isinstance(result.get(field), dict) and not result[field].get("available", True)]
    missing = [field for field in contract_fields(case) if field not in reserved and result.get(field) in (None, "", [], {})]
    if unrecognized:
        result["exceptions"].append({"type": "unrecognized_output_contract_fields", "fields": unrecognized})
    if missing:
        result["exceptions"].append({"type": "missing_output_contract_values", "fields": missing})
    if unrecognized or missing:
        result["status"] = "partial"
        result["uncertainty"].append("Analysis completed, but one or more contract fields were unavailable or empty and were not fabricated.")
    persist_result(output / "result.json", result)
    return 2 if unrecognized or missing else 0


def main(argv=None):
    args = parse_args(argv)
    output = Path(args.output).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    case, case_errors = load_case(args.case)
    result = base_result(case, args)
    result["exceptions"] = [{"type": "case_input", "message": message} for message in case_errors]
    persist_result(output / "result.json", result)  # Honest partial exists before imports or data access.
    try:
        clear_previous_artifacts(output)
        if case_errors:
            raise PipelineError("; ".join(case_errors))
        code = run(args, case, result, output)
        return code
    except Exception as exc:
        result["status"] = "partial"
        result["exceptions"].append({"type": type(exc).__name__, "message": str(exc)})
        result["uncertainty"] = list(dict.fromkeys(result.get("uncertainty", []) + ["Partial run: downstream statistics/figures/report may be absent; inspect exceptions and existing artifacts."]))
        try:
            update_artifacts(result, output, case)
        except Exception as artifact_exc:
            result["exceptions"].append({"type": "artifact_index_failure", "message": str(artifact_exc)})
        persist_result(output / "result.json", result)
        print(f"evidence_pipeline failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        if os.environ.get("EVIDENCE_PIPELINE_TRACEBACK") == "1":
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
