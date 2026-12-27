#!/usr/bin/env python3
"""Auditable continuous-outcome analysis with sealed, reproducible evidence.

The workflow performs explicit complete-case cleaning, duplicate and IQR
accounting, Pearson/Spearman association, standardized OLS with diagnostics,
lineage-linked figures, machine-backfilled reporting, and independent verify.
It never infers a target, feature set, causal effect, or study-unit independence.
"""
from __future__ import annotations

import argparse
import copy
import csv
import html
import json
import math
import os
from pathlib import Path
import platform
import re
import sys
from typing import Any

import artifact_consistency as ac

VERSION = "1.0.0"
SCHEMA = "continuous-evidence/1.0"
METRIC_RE = re.compile(r'<span data-ac-key="([^"]+)" data-ac-value="([^"]*)">(.*?)</span>', re.DOTALL)
STATS_HASH_RE = re.compile(r"<!-- continuous-evidence statistics-sha256: ([0-9a-f]{64}) -->")


def parse_features(value: Any) -> list[str]:
    if isinstance(value, str):
        values = [item.strip() for item in value.split(",") if item.strip()]
    elif isinstance(value, list):
        values = value
    else:
        raise ac.ConsistencyError("analysis.feature_columns must be a list or comma-separated string")
    if not values or not all(isinstance(item, str) and item.strip() for item in values):
        raise ac.ConsistencyError("analysis.feature_columns must contain nonempty column names")
    values = [item.strip() for item in values]
    if len(values) != len(set(values)):
        raise ac.ConsistencyError("analysis.feature_columns contains duplicates")
    return values


def apply_configuration(case: dict[str, Any], args: argparse.Namespace, case_path: Path) -> tuple[dict[str, Any], Path | None]:
    configured = copy.deepcopy(case)
    config_path = Path(args.config).resolve() if getattr(args, "config", None) else None
    if config_path:
        overlay = ac.read_json(config_path)
        if not isinstance(overlay, dict):
            raise ac.ConsistencyError("--config must contain a JSON object")
        for key in ("case_id", "output_contract"):
            if key in overlay and overlay[key] != case.get(key):
                raise ac.ConsistencyError(f"--config may not replace original {key}")
        for key in ("analysis", "figure"):
            if key in overlay:
                configured[key] = copy.deepcopy(overlay[key])
    analysis = configured.setdefault("analysis", {})
    if not isinstance(analysis, dict):
        raise ac.ConsistencyError("analysis must be an object")
    overrides = {
        "data": getattr(args, "data", None),
        "table": getattr(args, "table", None),
        "target_column": getattr(args, "target_column", None),
        "feature_columns": getattr(args, "feature_columns", None),
    }
    for key, value in overrides.items():
        if value is not None:
            analysis[key] = value
    analysis["mode"] = "continuous"
    return configured, config_path


def validate_analysis(analysis: dict[str, Any], base_dir: Path) -> tuple[str, list[str], Path, float]:
    target = analysis.get("target_column")
    if not isinstance(target, str) or not target.strip():
        raise ac.ConsistencyError("Explicit analysis.target_column is required; no target guessing is performed")
    features = parse_features(analysis.get("feature_columns"))
    if target.strip() in features:
        raise ac.ConsistencyError("target_column cannot also appear in feature_columns")
    if len(features) > 50:
        raise ac.ConsistencyError("At most 50 numeric features are supported in one model")
    data_path = ac.resolve_input_path(analysis.get("data"), base_dir)
    alpha = analysis.get("alpha", 0.05)
    if not ac.finite_number(alpha) or not 0 < float(alpha) < 1:
        raise ac.ConsistencyError("analysis.alpha must be finite and strictly between 0 and 1")
    duplicate_policy = analysis.get("duplicate_policy", "keep")
    if duplicate_policy not in {"keep", "drop"}:
        raise ac.ConsistencyError("analysis.duplicate_policy must be 'keep' or 'drop'")
    outlier_policy = analysis.get("outliers", "flag")
    if outlier_policy not in {"flag", "none"}:
        raise ac.ConsistencyError("analysis.outliers must be 'flag' or 'none'; automatic deletion is not supported")
    return target.strip(), features, data_path, float(alpha)


def _row_reason(values: list[tuple[str, Any]], pd: Any, np: Any) -> tuple[str | None, dict[str, str]]:
    raw_values: dict[str, str] = {}
    for column, value in values:
        missing = pd.isna(value) or str(value).strip() == ""
        raw_values[column] = "" if missing else str(value)
        if missing:
            return f"missing_or_blank_{column}", raw_values
        try:
            number = float(value)
        except (TypeError, ValueError):
            return f"nonnumeric_{column}", raw_values
        if not math.isfinite(number):
            return f"infinite_{column}", raw_values
    return None, raw_values


def prepare_data(frame: Any, target: str, features: list[str], analysis: dict[str, Any], pd: Any, np: Any) -> tuple[Any, list[dict[str, Any]], dict[str, Any]]:
    columns = [target, *features]
    for column in columns:
        if column not in frame.columns:
            raise ac.ConsistencyError(f"Explicit numeric column is absent: {column}")
    if len(frame) == 0:
        raise ac.ConsistencyError("Input table has no rows")
    if frame.columns.duplicated().any():
        raise ac.ConsistencyError("Input table contains duplicate column names")

    duplicate_policy = analysis.get("duplicate_policy", "keep")
    duplicate_mask = frame.duplicated(keep="first")
    first_for_duplicate: dict[int, int] = {}
    if bool(duplicate_mask.any()):
        seen: dict[tuple[Any, ...], int] = {}
        for position, row in enumerate(frame.itertuples(index=False, name=None)):
            key = tuple("" if pd.isna(value) else value for value in row)
            if key in seen:
                first_for_duplicate[position] = seen[key]
            else:
                seen[key] = position

    keep: list[bool] = []
    exclusions: list[dict[str, Any]] = []
    for position in range(len(frame)):
        row = frame.iloc[position]
        if duplicate_policy == "drop" and bool(duplicate_mask.iloc[position]):
            reason = "duplicate_row"
            raw_values = {column: str(row[column]) for column in frame.columns}
        else:
            reason, raw_values = _row_reason([(column, row[column]) for column in columns], pd, np)
        keep.append(reason is None)
        if reason:
            record = {
                "source_row": position + 1,
                "reason": reason,
                "target_raw": raw_values.get(target, ""),
                "raw_values_json": json.dumps(raw_values, ensure_ascii=False, sort_keys=True, default=str),
            }
            if reason == "duplicate_row":
                record["duplicate_of"] = first_for_duplicate[position] + 1
            exclusions.append(record)

    used = frame.loc[keep].copy()
    used.insert(0, "source_row", [int(index) + 1 for index in frame.index[keep]])
    for column in columns:
        used[column] = pd.to_numeric(used[column], errors="raise").astype(float)
    used = used[["source_row", *columns]].copy()
    if used.empty:
        raise ac.ConsistencyError("No complete numeric rows remain; exclusions are recorded but inference is impossible")
    if len(used) <= len(features) + 1:
        raise ac.ConsistencyError("OLS requires more complete rows than features plus one")

    duplicate_of: dict[int, int] = {}
    if duplicate_policy == "keep" and first_for_duplicate:
        for position, first in first_for_duplicate.items():
            if keep[position]:
                duplicate_of[position + 1] = first + 1
    if duplicate_of:
        used["__duplicate_of"] = [duplicate_of.get(int(row), None) for row in used["source_row"]]

    outlier_policy = analysis.get("outliers", "flag")
    outlier_rows: list[dict[str, Any]] = []
    if outlier_policy == "flag":
        flags_by_row: dict[int, list[str]] = {}
        bounds: dict[str, dict[str, float]] = {}
        for column in columns:
            values = used[column].to_numpy(dtype=float)
            q1, q3 = (float(value) for value in np.quantile(values, [0.25, 0.75], method="linear"))
            iqr = q3 - q1
            bounds[column] = {"q1": q1, "q3": q3, "iqr": iqr, "lower": q1 - 1.5 * iqr, "upper": q3 + 1.5 * iqr}
            if iqr == 0.0:
                continue
            for source_row, value in zip(used["source_row"].tolist(), values.tolist()):
                if value < q1 - 1.5 * iqr or value > q3 + 1.5 * iqr:
                    flags_by_row.setdefault(int(source_row), []).append(column)
                    outlier_rows.append({"source_row": int(source_row), "column": column, "value": value, "action": "flag_only"})
        used["__iqr_flag"] = [bool(flags_by_row.get(int(row))) for row in used["source_row"]]
        used["__iqr_columns"] = [";".join(flags_by_row.get(int(row), [])) for row in used["source_row"]]
    else:
        bounds = {}

    counts = {
        "n_total": int(len(frame)),
        "n_used": int(len(used)),
        "n_excluded": int(len(exclusions)),
        "n_duplicate_rows_detected": int(len(first_for_duplicate)),
        "n_duplicate_rows_dropped": int(sum(1 for row in exclusions if row["reason"] == "duplicate_row")),
        "n_outlier_cells_flagged": int(len(outlier_rows)),
    }
    cleaning = {
        "complete_case_columns": columns,
        "duplicate_policy": duplicate_policy,
        "duplicate_definition": "Exact equality across all source columns; first occurrence retained when dropping.",
        "outlier_policy": outlier_policy,
        "outlier_rule": "Values outside Q1-1.5*IQR or Q3+1.5*IQR are flagged only; no automatic deletion.",
        "iqr_bounds": bounds,
        "outlier_rows": outlier_rows,
        "exclusion_reasons": ac.reasons_dict(exclusions),
    }
    return used, exclusions, {"counts": counts, "cleaning": cleaning}


def write_exclusions(path: Path, exclusions: list[dict[str, Any]]) -> None:
    fields = ["source_row", "reason", "target_raw", "duplicate_of", "raw_values_json"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(exclusions)


def write_outlier_flags(path: Path, used: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["source_row", "column", "value", "action"], lineterminator="\n")
        writer.writeheader()
        if used is not None and "__iqr_flag" in used.columns:
            for _, row in used.loc[used["__iqr_flag"].astype(bool)].iterrows():
                for column in str(row["__iqr_columns"]).split(";"):
                    if column:
                        writer.writerow({"source_row": int(row["source_row"]), "column": column, "value": row[column], "action": "flag_only"})


def descriptive(values: Any, np: Any, stats: Any) -> dict[str, Any]:
    array = values.to_numpy(dtype=float)
    n = int(array.size)
    mean = float(np.mean(array))
    sd = float(np.std(array, ddof=1))
    sem = sd / math.sqrt(n)
    critical = float(stats.t.ppf(0.975, n - 1))
    return {
        "n": n, "mean": mean, "sd": sd, "sem": sem,
        "mean_ci95_low": mean - critical * sem, "mean_ci95_high": mean + critical * sem,
        "median": float(np.median(array)), "q1": float(np.quantile(array, 0.25, method="linear")),
        "q3": float(np.quantile(array, 0.75, method="linear")), "min": float(np.min(array)), "max": float(np.max(array)),
    }


def holm(records: list[dict[str, Any]]) -> None:
    valid = sorted([(index, row["p_value"]) for index, row in enumerate(records) if row.get("p_value") is not None], key=lambda item: (item[1], item[0]))
    running = 0.0
    m = len(records)
    for rank, (index, p_value) in enumerate(valid):
        running = max(running, min(1.0, (m - rank) * p_value))
        records[index]["p_holm"] = float(running)
    for row in records:
        row.setdefault("p_holm", None)


def correlations(used: Any, target: str, features: list[str], np: Any, stats: Any) -> dict[str, Any]:
    output: dict[str, Any] = {"target": target, "family_size": len(features), "correction": "Holm-Bonferroni within each correlation family"}
    for method, function in (("pearson", stats.pearsonr), ("spearman", stats.spearmanr)):
        rows: list[dict[str, Any]] = []
        for feature in features:
            x = used[feature].to_numpy(dtype=float)
            y = used[target].to_numpy(dtype=float)
            if np.all(x == x[0]) or np.all(y == y[0]):
                rows.append({"feature": feature, "n": int(len(used)), "statistic": None, "p_value": None, "p_holm": None, "status": "undefined", "reason": "Constant input makes correlation undefined"})
                continue
            result = function(x, y)
            statistic, p_value = float(result.statistic), float(result.pvalue)
            rows.append({
                "feature": feature, "n": int(len(used)), "statistic": statistic if math.isfinite(statistic) else None,
                "p_value": p_value if math.isfinite(p_value) else None, "p_holm": None,
                "status": "computed" if math.isfinite(p_value) else "undefined", "reason": None,
            })
        holm(rows)
        output[method] = rows
    return output


def fit_ols(used: Any, target: str, features: list[str], np: Any, stats: Any) -> dict[str, Any]:
    raw_x = used[features].to_numpy(dtype=float)
    raw_y = used[target].to_numpy(dtype=float)
    x_mean = np.mean(raw_x, axis=0)
    x_sd = np.std(raw_x, axis=0, ddof=0)
    y_mean = float(np.mean(raw_y))
    y_sd = float(np.std(raw_y, ddof=0))
    if np.any(x_sd == 0.0) or y_sd == 0.0:
        raise ac.ConsistencyError("Standardized OLS is undefined when target or any feature has zero variance")
    z = (raw_x - x_mean) / x_sd
    zy = (raw_y - y_mean) / y_sd
    design = np.column_stack([np.ones(len(z)), z])
    coefficients, _, rank, singular_values = np.linalg.lstsq(design, zy, rcond=None)
    rank = int(rank)
    p = len(features)
    n = int(len(used))
    if rank != p + 1:
        raise ac.ConsistencyError(f"OLS design is rank deficient (rank={rank}, expected={p + 1}); coefficients are not uniquely interpretable")
    fitted = design @ coefficients
    residuals = zy - fitted
    df_resid = n - p - 1
    if df_resid <= 0:
        raise ac.ConsistencyError("OLS has no residual degrees of freedom")
    rss = float(np.sum(residuals ** 2))
    tss = float(np.sum((zy - np.mean(zy)) ** 2))
    if tss == 0.0:
        raise ac.ConsistencyError("OLS is undefined for a constant target")
    r2 = 1.0 - rss / tss
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / df_resid
    mse = rss / df_resid
    covariance = mse * np.linalg.pinv(design.T @ design)
    standard_errors = np.sqrt(np.diag(covariance))
    critical = float(stats.t.ppf(0.975, df_resid))
    coefficient_rows: list[dict[str, Any]] = []
    for index, feature in enumerate(features, 1):
        beta = float(coefficients[index])
        se = float(standard_errors[index])
        t_value = beta / se if se > 0 else float("nan")
        p_value = float(2.0 * stats.t.sf(abs(t_value), df_resid)) if math.isfinite(t_value) else float("nan")
        coefficient_rows.append({
            "feature": feature, "beta_standardized": beta, "standard_error": se,
            "t_statistic": t_value if math.isfinite(t_value) else None,
            "p_value": p_value if math.isfinite(p_value) else None,
            "ci95_low": beta - critical * se, "ci95_high": beta + critical * se,
            "raw_scale_slope": float(beta * y_sd / x_sd[index - 1]),
        })
    holm(coefficient_rows)
    f_statistic = ((tss - rss) / p) / mse
    f_p = float(stats.f.sf(f_statistic, p, df_resid))
    inverse_xtx = np.linalg.pinv(design.T @ design)
    vif_rows = []
    for index, feature in enumerate(features, 1):
        # For population-standardized features, VIF is the diagonal of the
        # inverse correlation matrix: n * diag((X_with_intercept'X)^-1).
        vif = float(n * inverse_xtx[index, index])
        vif_rows.append({"feature": feature, "vif": vif if math.isfinite(vif) else None, "status": "computed" if math.isfinite(vif) else "undefined"})
    shapiro = stats.shapiro(residuals)
    squared_residuals = residuals ** 2
    bp_design = np.column_stack([np.ones(n), z])
    bp_beta, _, bp_rank, _ = np.linalg.lstsq(bp_design, squared_residuals, rcond=None)
    bp_fitted = bp_design @ bp_beta
    bp_r2 = 1.0 - float(np.sum((squared_residuals - bp_fitted) ** 2)) / float(np.sum((squared_residuals - np.mean(squared_residuals)) ** 2))
    lm_statistic = n * bp_r2
    lm_p = float(stats.chi2.sf(lm_statistic, p))
    leverages = np.sum((design @ inverse_xtx) * design, axis=1)
    safe_leverages = np.clip(leverages, 0.0, 1.0 - 1e-12)
    cooks = (residuals ** 2 / (p * mse)) * safe_leverages / (1.0 - safe_leverages) ** 2
    top_indices = np.argsort(-cooks)[:min(10, n)]
    influence = [{"source_row": int(used["source_row"].iloc[index]), "cooks_distance": float(cooks[index]), "leverage": float(leverages[index]), "residual_standardized": float(residuals[index] / math.sqrt(mse * (1.0 - safe_leverages[index])))} for index in top_indices]
    predictions = used[["source_row", target, *features]].copy()
    predictions["fitted_standardized"] = fitted
    predictions["fitted_raw"] = y_mean + y_sd * fitted
    predictions["residual_standardized"] = residuals
    predictions["residual_raw"] = raw_y - predictions["fitted_raw"].to_numpy()
    predictions["leverage"] = leverages
    predictions["cooks_distance"] = cooks
    model = {
        "method": "OLS with intercept on population-standardized target and features",
        "n": n, "n_features": p, "rank": rank, "df_resid": df_resid,
        "r_squared": r2, "adjusted_r_squared": adj_r2, "residual_standard_error_standardized": math.sqrt(mse),
        "f_statistic": float(f_statistic), "f_p_value": f_p,
        "condition_number": float(np.linalg.cond(design)),
        "target_mean": y_mean, "target_population_sd": y_sd,
        "feature_means": {feature: float(x_mean[index]) for index, feature in enumerate(features)},
        "feature_population_sds": {feature: float(x_sd[index]) for index, feature in enumerate(features)},
        "coefficients": coefficient_rows, "vif": vif_rows,
        "residual_diagnostics": {
            "shapiro": {"statistic": float(shapiro.statistic), "p_value": float(shapiro.pvalue), "status": "computed"},
            "breusch_pagan": {"lm_statistic": float(lm_statistic), "df": p, "p_value": lm_p, "status": "computed", "implementation": "Auxiliary regression of squared standardized residuals on standardized features with intercept"},
            "durbin_watson": float(np.sum(np.diff(residuals) ** 2) / rss),
            "interpretation": "Diagnostics are screens, not proofs; row order is not assumed to be a time series for Durbin-Watson.",
        },
        "influence": {"rule": "Cook distance > 4/n is a review flag only; no automatic deletion", "threshold_4_over_n": 4.0 / n, "n_above_threshold": int(np.sum(cooks > 4.0 / n)), "top_rows": influence},
        "interpretation": {
            "top_abs_beta_vif_le_10": next((row["feature"] for row in sorted(coefficient_rows, key=lambda item: abs(item["beta_standardized"]), reverse=True) if next(v["vif"] for v in vif_rows if v["feature"] == row["feature"]) is not None and next(v["vif"] for v in vif_rows if v["feature"] == row["feature"]) <= 10.0), None),
            "causal_claim": "not_supported",
            "note": "Standardized beta compares a one-SD feature change with the outcome in this sample; VIF>10 warns that a coefficient is not an independent contribution. Association and model fit do not establish causality.",
        },
    }
    return model, predictions


def build_statistics(case: dict[str, Any], configured: dict[str, Any], used: Any, exclusions: list[dict[str, Any]], cleaning_block: dict[str, Any], target: str, features: list[str], alpha: float, np: Any, stats: Any) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    counts = cleaning_block["counts"]
    descriptives = {"target": descriptive(used[target], np, stats), "features": {feature: descriptive(used[feature], np, stats) for feature in features}}
    association = correlations(used, target, features, np, stats)
    model, predictions = fit_ols(used, target, features, np, stats)
    statistics = {
        "schema_version": SCHEMA,
        "case_id": case["case_id"],
        "analysis": {
            "mode": "continuous", **counts, "target_column": target, "feature_columns": features,
            "alpha": alpha, "complete_case_rule": "Retain rows with finite numeric target and every selected feature; each exclusion is listed.",
        },
        "design": {"structure": "observational_regression", "independence": "unverified", "independence_machine_verified": False},
        "descriptives": descriptives,
        "cleaning": cleaning_block["cleaning"],
        "correlations": association,
        "model": model,
    }
    ac.assert_finite_tree(statistics)
    return statistics, predictions, {"counts": counts, "descriptives": descriptives, "association": association, "model": model}


def generate_figure(used: Any, predictions: Any, statistics: dict[str, Any], figure_config: dict[str, Any], case: dict[str, Any], path: Path, np: Any, plt: Any) -> None:
    model = statistics["model"]
    fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.8), dpi=140)
    observed = predictions[statistics["analysis"]["target_column"]].to_numpy(dtype=float)
    fitted = predictions["fitted_raw"].to_numpy(dtype=float)
    residuals = predictions["residual_raw"].to_numpy(dtype=float)
    axes[0].scatter(fitted, observed, s=28, alpha=0.75, color="#3973ac", edgecolors="white", linewidths=0.3)
    low, high = float(min(observed.min(), fitted.min())), float(max(observed.max(), fitted.max()))
    axes[0].plot([low, high], [low, high], "--", color="#b33b32", linewidth=1.2)
    axes[0].set_xlabel("Fitted outcome")
    axes[0].set_ylabel("Observed outcome")
    axes[0].set_title("Observed vs fitted")
    axes[1].scatter(fitted, residuals, s=28, alpha=0.75, color="#3973ac", edgecolors="white", linewidths=0.3)
    axes[1].axhline(0.0, linestyle="--", color="#b33b32", linewidth=1.2)
    axes[1].set_xlabel("Fitted outcome")
    axes[1].set_ylabel("Residual")
    axes[1].set_title("Residuals vs fitted")
    coefficient_rows = model["coefficients"]
    names = [row["feature"] for row in coefficient_rows]
    betas = [row["beta_standardized"] for row in coefficient_rows]
    lower = [row["beta_standardized"] - row["ci95_low"] for row in coefficient_rows]
    upper = [row["ci95_high"] - row["beta_standardized"] for row in coefficient_rows]
    positions = list(range(len(names)))
    axes[2].errorbar(betas, positions, xerr=[lower, upper], fmt="o", color="#3973ac", ecolor="#3973ac", capsize=3)
    axes[2].axvline(0.0, linestyle="--", color="#b33b32", linewidth=1.2)
    axes[2].set_yticks(positions, names)
    axes[2].set_xlabel("Standardized beta (95% CI)")
    axes[2].set_title("Adjusted feature associations")
    title = str(figure_config.get("title", "Continuous outcome model diagnostics and adjusted associations"))
    if case.get("synthetic"):
        title = "SYNTHETIC EXAMPLE\n" + title
    fig.suptitle(title)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="png", metadata={"Software": f"continuous-evidence {VERSION}"})
    plt.close(fig)


def metric(key: str, value: Any, display: str | None = None) -> str:
    return ac.metric(key, value, display)


def generate_report(case: dict[str, Any], statistics: dict[str, Any], stats_hash: str, paths: dict[str, Path], output: Path) -> str:
    analysis = statistics["analysis"]
    cleaning = statistics["cleaning"]
    model = statistics["model"]
    synthetic = bool(case.get("synthetic", False))
    title = "SYNTHETIC / 合成示例：连续结果建模" if synthetic else "连续结果建模与一致性证据"
    lines = [
        f"# {title}", "",
        "<!-- Generated by continuous_workflow.py; numeric spans are machine-backfilled. -->",
        f"<!-- continuous-evidence statistics-sha256: {stats_hash} -->", "",
        f"- Case ID: `{case['case_id']}`",
        f"- Target: `{analysis['target_column']}`; features: {', '.join('`' + item + '`' for item in analysis['feature_columns'])}.",
        f"- Rows: total {metric('analysis.n_total', analysis['n_total'])}, analyzed {metric('analysis.n_used', analysis['n_used'])}, excluded {metric('analysis.n_excluded', analysis['n_excluded'])}.",
        f"- Exact duplicate rows detected {metric('analysis.n_duplicate_rows_detected', analysis['n_duplicate_rows_detected'])}; dropped {metric('analysis.n_duplicate_rows_dropped', analysis['n_duplicate_rows_dropped'])}.",
        f"- IQR outlier cells flagged {metric('analysis.n_outlier_cells_flagged', analysis['n_outlier_cells_flagged'])}; flags never trigger automatic deletion.",
        "", "## Data cleaning and accountability", "",
        f"Complete-case columns: {', '.join('`' + item + '`' for item in cleaning['complete_case_columns'])}. Duplicate policy: `{cleaning['duplicate_policy']}`. Outlier policy: `{cleaning['outlier_policy']}`.",
        "Every excluded source row and reason is retained in the exclusions artifact. No missing value is imputed and no outlier is silently removed.",
        "", "## Descriptive statistics", "",
        "| Variable | n | Mean | SD | Median | Q1 | Q3 | Min | Max |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    target_desc = statistics["descriptives"]["target"]
    lines.append(f"| {analysis['target_column']} | {metric('descriptives.target.n', target_desc['n'])} | {metric('descriptives.target.mean', target_desc['mean'])} | {metric('descriptives.target.sd', target_desc['sd'])} | {metric('descriptives.target.median', target_desc['median'])} | {metric('descriptives.target.q1', target_desc['q1'])} | {metric('descriptives.target.q3', target_desc['q3'])} | {metric('descriptives.target.min', target_desc['min'])} | {metric('descriptives.target.max', target_desc['max'])} |")
    for index, feature in enumerate(analysis["feature_columns"]):
        row = statistics["descriptives"]["features"][feature]
        prefix = f"descriptives.features.{feature}"
        lines.append(f"| {feature} | {metric(prefix + '.n', row['n'])} | {metric(prefix + '.mean', row['mean'])} | {metric(prefix + '.sd', row['sd'])} | {metric(prefix + '.median', row['median'])} | {metric(prefix + '.q1', row['q1'])} | {metric(prefix + '.q3', row['q3'])} | {metric(prefix + '.min', row['min'])} | {metric(prefix + '.max', row['max'])} |")
    lines.extend(["", "## Association screens", "", "Pearson and Spearman p-values are Holm-adjusted within their own feature family. These are screens, not causal effects.", "", "| Feature | Pearson r | Pearson Holm p | Spearman rho | Spearman Holm p |", "|---|---:|---:|---:|---:|"])
    pearson = {row["feature"]: row for row in statistics["correlations"]["pearson"]}
    spearman = {row["feature"]: row for row in statistics["correlations"]["spearman"]}
    for feature in analysis["feature_columns"]:
        pr, sr = pearson[feature], spearman[feature]
        lines.append(f"| {feature} | {metric('correlations.pearson.' + feature + '.statistic', pr['statistic'])} | {metric('correlations.pearson.' + feature + '.p_holm', pr['p_holm'])} | {metric('correlations.spearman.' + feature + '.statistic', sr['statistic'])} | {metric('correlations.spearman.' + feature + '.p_holm', sr['p_holm'])} |")
    lines.extend([
        "", "## Adjusted regression model", "",
        f"Standardized OLS with intercept: R²={metric('model.r_squared', model['r_squared'])}, adjusted R²={metric('model.adjusted_r_squared', model['adjusted_r_squared'])}, F({model['n_features']}, {model['df_resid']})={metric('model.f_statistic', model['f_statistic'])}, p={metric('model.f_p_value', model['f_p_value'])}.",
        "", "| Feature | Standardized beta | 95% CI low | 95% CI high | p | Holm p | VIF |", "|---|---:|---:|---:|---:|---:|---:|",
    ])
    vif = {row["feature"]: row["vif"] for row in model["vif"]}
    for row in model["coefficients"]:
        feature = row["feature"]
        prefix = "model.coefficients." + feature
        lines.append(f"| {feature} | {metric(prefix + '.beta_standardized', row['beta_standardized'])} | {metric(prefix + '.ci95_low', row['ci95_low'])} | {metric(prefix + '.ci95_high', row['ci95_high'])} | {metric(prefix + '.p_value', row['p_value'])} | {metric(prefix + '.p_holm', row['p_holm'])} | {metric('model.vif.' + feature, vif[feature])} |")
    diagnostics = model["residual_diagnostics"]
    lines.extend([
        "", "## Diagnostics and interpretation", "",
        f"Residual Shapiro p={metric('model.residual_diagnostics.shapiro.p_value', diagnostics['shapiro']['p_value'])}; Breusch–Pagan p={metric('model.residual_diagnostics.breusch_pagan.p_value', diagnostics['breusch_pagan']['p_value'])}; Cook distance review threshold={metric('model.influence.threshold_4_over_n', model['influence']['threshold_4_over_n'])}, flagged rows={metric('model.influence.n_above_threshold', model['influence']['n_above_threshold'])}.",
        f"Largest absolute adjusted beta among features with VIF≤10: `{model['interpretation']['top_abs_beta_vif_le_10']}`. This ranking is descriptive and can change under model or sample changes.",
        "A significant coefficient, correlation, or omnibus model does not establish causality. Independence is not machine-verified. VIF>10 means a coefficient should not be interpreted as an independent contribution. Influential rows are review flags, not automatic exclusions.",
        "", "## Figure lineage and artifacts", "",
        f"The figure uses `{ac.relative_posix(paths['analysis_data'], output)}` and `model_predictions.csv`; row-level fits, residuals, leverage, and Cook distance are retained. `{ac.relative_posix(paths['figure_manifest'], output)}` records source hashes, columns, and plot semantics.",
        "", "## Limits", "",
        "- The model is observational and assumes independent study units; clustering, repeated measures, and causal identification are outside scope.",
        "- Complete-case analysis can be biased if missingness is not random. No imputation is performed.",
        "- IQR flags and Cook distance flags require scientific review; they are not proof of data error.",
        "- Linear/additive structure and correct feature measurement are assumptions, not conclusions of the diagnostics.",
    ])
    if synthetic:
        lines.extend(["", "**SYNTHETIC / 合成示例：玩具数据，不是正式案例、真实实验或基准答案。**"])
    return "\n".join(lines) + "\n"


def save_result(result: dict[str, Any], paths: dict[str, Path], output: Path, case: dict[str, Any], extra_paths: list[Path] | None = None) -> None:
    ac.save_result(result, paths, output, case)
    if any(spec["name"] == "code" for spec in ac.contract_field_specs(case.get("output_contract", {}))):
        result["code"] = "scripts/continuous_workflow.py"
    for path in extra_paths or []:
        if path.is_file():
            result["artifacts"].append({"role": "model_evidence", "path": ac.relative_posix(path, output), "sha256": ac.sha256_file(path), "bytes": path.stat().st_size})
    ac.assert_finite_tree(result)
    ac.write_json(paths["result"], result)


def analyze(args: argparse.Namespace) -> int:
    case_path = Path(args.case).resolve()
    task_path = Path(args.task).resolve()
    output = Path(args.output).resolve()
    work = Path(args.work).resolve()
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case: dict[str, Any] = {"case_id": "UNKNOWN", "output_contract": {}}
    paths = {role: output / name for role, name in ac.DEFAULT_ARTIFACTS.items()}
    result = ac.initial_result(case)
    try:
        case = ac.load_case(case_path)
        if not task_path.is_file():
            raise ac.ConsistencyError(f"Task file does not exist: {task_path}")
        configured, config_path = apply_configuration(case, args, case_path)
        paths = ac.artifact_paths(output, configured)
        result = ac.initial_result(case)
        save_result(result, paths, output, case)
        analysis = configured.get("analysis", {})
        target, features, data_path, alpha = validate_analysis(analysis, case_path.parent)
        modules = ac.import_scientific_stack()
        np, pd, stats, plt = modules["numpy"], modules["pandas"], modules["scipy"].stats, modules["pyplot"]
        frame = ac.read_table(data_path, pd, analysis)
        used, exclusions, cleaning_block = prepare_data(frame, target, features, analysis, pd, np)
        statistics, predictions, _ = build_statistics(case, configured, used, exclusions, cleaning_block, target, features, alpha, np, stats)
        paths["analysis_data"].parent.mkdir(parents=True, exist_ok=True)
        used.to_csv(paths["analysis_data"], index=False, float_format="%.17g", lineterminator="\n")
        write_exclusions(paths["exclusions"], exclusions)
        write_outlier_flags(paths["outlier_flags"], used)
        ac.write_json(paths["cleaning_log"], {"schema_version": SCHEMA, "case_id": case["case_id"], **cleaning_block})
        ac.write_json(paths["exceptions_file"], [])
        prediction_path = output / "model_predictions.csv"
        predictions.to_csv(prediction_path, index=False, float_format="%.17g", lineterminator="\n")
        ac.write_json(paths["statistics"], statistics)
        stats_hash = ac.sha256_file(paths["statistics"])
        figure_config = configured.get("figure", {})
        if not isinstance(figure_config, dict):
            raise ac.ConsistencyError("figure must be an object")
        generate_figure(used, predictions, statistics, figure_config, case, paths["figure"], np, plt)
        manifest = {
            "schema_version": SCHEMA, "case_id": case["case_id"],
            "source_data": {"path": ac.relative_posix(paths["analysis_data"], output), "sha256": ac.sha256_file(paths["analysis_data"]), "target_column": target, "feature_columns": features, "row_identifier": "source_row", "filter": statistics["analysis"]["complete_case_rule"], "upstream_source": {"path": str(data_path), "sha256": ac.sha256_file(data_path)}},
            "model_predictions": {"path": "model_predictions.csv", "sha256": ac.sha256_file(prediction_path), "columns": list(predictions.columns)},
            "rendered_figure": {"path": ac.relative_posix(paths["figure"], output), "format": "PNG"},
            "series": [
                {"panel": "observed_vs_fitted", "x": "fitted_raw", "y": target, "aggregation": "none"},
                {"panel": "residuals_vs_fitted", "x": "fitted_raw", "y": "residual_raw", "aggregation": "none"},
                {"panel": "adjusted_associations", "x": "beta_standardized", "y": "feature", "error_bar": "95% t interval", "source": "model.coefficients"},
            ],
            "visual_scope": "Model fit, residual pattern, and adjusted associations; no causal claim.",
        }
        ac.write_json(paths["figure_manifest"], manifest)
        ac.write_text(paths["report"], generate_report(case, statistics, stats_hash, paths, output))
        limitations = [
            "Observational standardized OLS assumes independent study units and linear additive structure; neither is machine-proven.",
            "Complete-case analysis can be biased under nonrandom missingness; no imputation is performed.",
            "IQR and Cook distance flags are review aids, not automatic evidence of erroneous data.",
            "Correlation, model fit, and adjusted associations do not establish causality.",
        ]
        input_sources = [
            {"role": "case", "path": str(case_path), "sha256": ac.sha256_file(case_path)},
            {"role": "task", "path": str(task_path), "sha256": ac.sha256_file(task_path)},
            {"role": "input_data", "path": str(data_path), "sha256": ac.sha256_file(data_path)},
        ]
        if config_path:
            input_sources.append({"role": "analysis_config", "path": str(config_path), "sha256": ac.sha256_file(config_path)})
        quality = {
            "schema_version": SCHEMA, "case_id": case["case_id"], "status": "success", "input_sources": input_sources,
            "row_accounting": cleaning_block["counts"], "cleaning": cleaning_block["cleaning"],
            "checks": {"all_delivered_numbers_finite_or_null": True, "independence_machine_verified": False, "statistics_sha256": stats_hash, "figure_source_data_hash": manifest["source_data"]["sha256"]},
            "software": ac.software_versions(modules), "limitations": limitations,
        }
        ac.write_json(paths["quality"], quality)
        run_log = {
            "schema_version": SCHEMA, "case_id": case["case_id"], "tool_version": VERSION,
            "stages": [
                {"stage": "partial_checkpoint", "status": "completed"},
                {"stage": "input_cleaning_duplicate_outlier_accounting", "status": "completed"},
                {"stage": "descriptives_correlations_standardized_ols_diagnostics", "status": "completed"},
                {"stage": "analysis_predictions_exclusion_ledger", "status": "completed"},
                {"stage": "figure_manifest_machine_report", "status": "completed"},
                {"stage": "seal_and_verify", "status": "deferred", "command": "Run separate seal and verify subcommands"},
            ], "software": ac.software_versions(modules),
        }
        ac.write_json(paths["run_log"], run_log)
        result.update({
            "status": "success",
            "summary": {"n_used": cleaning_block["counts"]["n_used"], "n_excluded": cleaning_block["counts"]["n_excluded"], "mode": "continuous", "r_squared": statistics["model"]["r_squared"], "adjusted_r_squared": statistics["model"]["adjusted_r_squared"], "top_abs_beta_vif_le_10": statistics["model"]["interpretation"]["top_abs_beta_vif_le_10"], "figure": ac.relative_posix(paths["figure"], output), "report": ac.relative_posix(paths["report"], output)},
            "sources": input_sources, "uncertainty": limitations, "limitations": limitations,
            "change_records": [
                {"stage": "analysis_rows", "change": f"Retained {cleaning_block['counts']['n_used']} of {cleaning_block['counts']['n_total']} rows; exclusions and duplicate/outlier accounting recorded."},
                {"stage": "model", "change": "Fitted standardized OLS with intercept and retained coefficients, diagnostics, predictions, and influence flags."},
                {"stage": "report", "change": "Generated report metrics from statistics.json; no manual numeric backfill."},
            ], "errors": [],
            "cleaning": cleaning_block,
            "descriptive": statistics["descriptives"],
            "hypothesis_test": {"test": "standardized OLS overall F", "f_statistic": statistics["model"]["f_statistic"], "p_value": statistics["model"]["f_p_value"], "df1": statistics["model"]["n_features"], "df2": statistics["model"]["df_resid"]},
            "effect_size": {"r_squared": statistics["model"]["r_squared"], "adjusted_r_squared": statistics["model"]["adjusted_r_squared"], "standardized_coefficients": statistics["model"]["coefficients"]},
            "confidence_interval": [{"feature": row["feature"], "ci95_low": row["ci95_low"], "ci95_high": row["ci95_high"]} for row in statistics["model"]["coefficients"]],
            "interpretation": statistics["model"]["interpretation"],
            "exceptions": [],
        })
        ac.attach_output_contract(result, case)
        save_result(result, paths, output, case, [prediction_path])
        if result.get("unpopulated_contract_fields"):
            raise ac.ConsistencyError("Declared output_contract fields lack actual values: " + ", ".join(result["unpopulated_contract_fields"]))
        missing = [value for value in ac.contract_declared_paths(case["output_contract"]) if ac.safe_output_path(output, value).resolve() != paths["seal"].resolve() and not ac.safe_output_path(output, value).is_file()]
        if missing:
            raise ac.ConsistencyError("Declared output_contract files were not produced: " + ", ".join(missing))
        print(json.dumps({"status": "success", "case_id": case["case_id"], "output": str(output), "mode": "continuous", "r_squared": statistics["model"]["r_squared"]}, ensure_ascii=False))
        return 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            result["status"] = "partial"
            result.setdefault("errors", []).append(message)
            result.setdefault("limitations", []).append("Analysis did not complete; absent artifacts are not negative scientific findings.")
            result["uncertainty"] = result.get("uncertainty", []) + [message]
            ac.attach_output_contract(result, case)
            if not paths["cleaning_log"].exists():
                ac.write_json(paths["cleaning_log"], {"schema_version": SCHEMA, "case_id": case.get("case_id", "UNKNOWN"), "status": "partial", "errors": [message]})
            if not paths["outlier_flags"].exists():
                write_outlier_flags(paths["outlier_flags"], None)
            if not paths["exceptions_file"].exists():
                ac.write_json(paths["exceptions_file"], [{"type": type(exc).__name__, "message": str(exc)}])
            save_result(result, paths, output, case)
            ac.seal_output(case, output, paths)
        except Exception as nested:
            print(json.dumps({"status": "partial", "error": message, "partial_write_error": str(nested)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps({"status": "partial", "case_id": case.get("case_id", "UNKNOWN"), "error": message}, ensure_ascii=False), file=sys.stderr)
        return 1


def _numeric_equal(actual: Any, expected: Any) -> bool:
    if isinstance(actual, dict) and isinstance(expected, dict):
        return set(actual) == set(expected) and all(_numeric_equal(actual[key], expected[key]) for key in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(_numeric_equal(left, right) for left, right in zip(actual, expected))
    return ac.values_match(actual, expected)


def verify_report(path: Path, statistics: dict[str, Any], stats_hash: str, failures: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    match = STATS_HASH_RE.search(text)
    if not match or match.group(1) != stats_hash:
        failures.append("Report does not carry the current statistics.json SHA-256")
    matches = METRIC_RE.findall(text)
    actual = {html.unescape(key): json.loads(html.unescape(value)) for key, value, _ in matches}
    required: dict[str, Any] = {
        "analysis.n_total": statistics["analysis"]["n_total"], "analysis.n_used": statistics["analysis"]["n_used"], "analysis.n_excluded": statistics["analysis"]["n_excluded"],
        "analysis.n_duplicate_rows_detected": statistics["analysis"]["n_duplicate_rows_detected"], "analysis.n_duplicate_rows_dropped": statistics["analysis"]["n_duplicate_rows_dropped"], "analysis.n_outlier_cells_flagged": statistics["analysis"]["n_outlier_cells_flagged"],
        "descriptives.target.n": statistics["descriptives"]["target"]["n"], "descriptives.target.mean": statistics["descriptives"]["target"]["mean"], "descriptives.target.sd": statistics["descriptives"]["target"]["sd"], "descriptives.target.median": statistics["descriptives"]["target"]["median"], "descriptives.target.q1": statistics["descriptives"]["target"]["q1"], "descriptives.target.q3": statistics["descriptives"]["target"]["q3"], "descriptives.target.min": statistics["descriptives"]["target"]["min"], "descriptives.target.max": statistics["descriptives"]["target"]["max"],
        "model.r_squared": statistics["model"]["r_squared"], "model.adjusted_r_squared": statistics["model"]["adjusted_r_squared"], "model.f_statistic": statistics["model"]["f_statistic"], "model.f_p_value": statistics["model"]["f_p_value"], "model.residual_diagnostics.shapiro.p_value": statistics["model"]["residual_diagnostics"]["shapiro"]["p_value"], "model.residual_diagnostics.breusch_pagan.p_value": statistics["model"]["residual_diagnostics"]["breusch_pagan"]["p_value"], "model.influence.threshold_4_over_n": statistics["model"]["influence"]["threshold_4_over_n"], "model.influence.n_above_threshold": statistics["model"]["influence"]["n_above_threshold"],
    }
    for feature in statistics["analysis"]["feature_columns"]:
        desc = statistics["descriptives"]["features"][feature]
        for field in ("n", "mean", "sd", "median", "q1", "q3", "min", "max"):
            required[f"descriptives.features.{feature}.{field}"] = desc[field]
        pr = next(row for row in statistics["correlations"]["pearson"] if row["feature"] == feature)
        sr = next(row for row in statistics["correlations"]["spearman"] if row["feature"] == feature)
        for field in ("statistic", "p_holm"):
            required[f"correlations.pearson.{feature}.{field}"] = pr[field]
            required[f"correlations.spearman.{feature}.{field}"] = sr[field]
        coef = next(row for row in statistics["model"]["coefficients"] if row["feature"] == feature)
        for field in ("beta_standardized", "ci95_low", "ci95_high", "p_value", "p_holm"):
            required[f"model.coefficients.{feature}.{field}"] = coef[field]
        required[f"model.vif.{feature}"] = next(row["vif"] for row in statistics["model"]["vif"] if row["feature"] == feature)
    if set(actual) != set(required) or len(matches) != len(required):
        failures.append(f"Report metric coverage mismatch: missing={sorted(set(required) - set(actual))}, extra={sorted(set(actual) - set(required))}, occurrences={len(matches)}, required={len(required)}")
    for key, expected in required.items():
        if key in actual and not ac.values_match(actual[key], expected):
            failures.append(f"Report metric {key} differs from statistics")


def verify(args: argparse.Namespace) -> int:
    failures: list[str] = []
    checks: list[str] = []
    try:
        case_path = Path(args.case).resolve()
        task_path = Path(args.task).resolve()
        output = Path(args.output).resolve()
        case = ac.load_case(case_path)
        configured, config_path = apply_configuration(case, args, case_path)
        paths = ac.artifact_paths(output, configured)
        result = ac.read_json(paths["result"])
        if result.get("case_id") != case["case_id"]:
            failures.append("case_id mismatch")
        else:
            checks.append("case_id exact match")
        if result.get("output_contract") != case["output_contract"]:
            failures.append("output_contract is not a verbatim copy")
        else:
            checks.append("output_contract verbatim copy")
        for spec in ac.contract_field_specs(case["output_contract"]):
            key = spec["name"]
            if key in ac.RESERVED_RESULT_KEYS:
                continue
            if key not in result:
                failures.append(f"Top-level output_contract field missing: {key}")
            elif result.get("status") == "success" and result[key] is None:
                failures.append(f"Successful result has null output_contract field: {key}")
        for declared in ac.contract_declared_paths(case["output_contract"]):
            path = ac.safe_output_path(output, declared)
            if not path.is_file() or path.is_symlink():
                failures.append(f"Contract-declared path missing or symlink: {declared}")
        seal = ac.read_json(paths["seal"])
        if seal.get("case_id") != case["case_id"] or seal.get("hash_algorithm") != "sha256":
            failures.append("Seal case_id or hash algorithm mismatch")
        if seal.get("status") != result.get("status"):
            failures.append("Seal status differs from result status")
        sealed: dict[str, Any] = {}
        for record in seal.get("files", []):
            relative = record.get("path")
            if relative in sealed:
                failures.append(f"Duplicate seal path: {relative}")
            sealed[relative] = record
            path = ac.safe_output_path(output, relative)
            if not path.is_file() or path.is_symlink():
                failures.append(f"Sealed file missing or symlink: {relative}")
            elif ac.sha256_file(path) != record.get("sha256") or path.stat().st_size != record.get("bytes"):
                failures.append(f"Hash or byte-size mismatch: {relative}")
        if ac.relative_posix(paths["result"], output) not in sealed:
            failures.append("result.json is not sealed")
        for record in result.get("artifacts", []):
            sealed_record = sealed.get(record.get("path"))
            if not sealed_record or record.get("sha256") != sealed_record.get("sha256") or record.get("bytes") != sealed_record.get("bytes"):
                failures.append(f"Result artifact hash/size stale or unsealed: {record.get('path')}")
        checks.append("contract paths and seal hashes examined")
        if result.get("status") == "success":
            for role in ("analysis_data", "exclusions", "statistics", "figure", "figure_manifest", "report", "quality", "run_log", "cleaning_log", "outlier_flags", "exceptions_file"):
                if not paths[role].is_file():
                    failures.append(f"Success result lacks required artifact: {role}")
            analysis = configured["analysis"]
            target, features, data_path, alpha = validate_analysis(analysis, case_path.parent)
            modules = ac.import_scientific_stack()
            np, pd, stats = modules["numpy"], modules["pandas"], modules["scipy"].stats
            frame = ac.read_table(data_path, pd, analysis)
            used, exclusions, cleaning_block = prepare_data(frame, target, features, analysis, pd, np)
            expected, predictions, _ = build_statistics(case, configured, used, exclusions, cleaning_block, target, features, alpha, np, stats)
            actual = ac.read_json(paths["statistics"])
            if not _numeric_equal(actual, expected):
                failures.append("statistics.json differs from independent recomputation from original input")
            else:
                checks.append("cleaning, descriptives, correlations, OLS, diagnostics, and influence recomputed")
            stats_hash = ac.sha256_file(paths["statistics"])
            verify_report(paths["report"], actual, stats_hash, failures)
            delivered = pd.read_csv(paths["analysis_data"])
            if len(delivered) != len(used) or delivered["source_row"].tolist() != used["source_row"].tolist():
                failures.append("Delivered analysis_data row membership differs from recomputation")
            prediction_path = output / "model_predictions.csv"
            if not prediction_path.is_file():
                failures.append("model_predictions.csv missing")
            else:
                delivered_predictions = pd.read_csv(prediction_path)
                if len(delivered_predictions) != len(predictions) or delivered_predictions["source_row"].tolist() != predictions["source_row"].tolist():
                    failures.append("Prediction row membership differs from recomputation")
                else:
                    for column in predictions.columns:
                        if column == "source_row":
                            continue
                        if not np.allclose(delivered_predictions[column].to_numpy(dtype=float), predictions[column].to_numpy(dtype=float), rtol=1e-12, atol=1e-12, equal_nan=True):
                            failures.append(f"Prediction column differs from recomputation: {column}")
            manifest = ac.read_json(paths["figure_manifest"])
            if manifest.get("source_data", {}).get("sha256") != ac.sha256_file(paths["analysis_data"]):
                failures.append("Figure source data hash mismatch")
            if manifest.get("model_predictions", {}).get("sha256") != ac.sha256_file(prediction_path):
                failures.append("Figure prediction data hash mismatch")
            with paths["figure"].open("rb") as handle:
                if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                    failures.append("Declared figure is not PNG")
            quality = ac.read_json(paths["quality"])
            sources = {row.get("role"): row for row in quality.get("input_sources", [])}
            for role, path in (("case", case_path), ("task", task_path), ("input_data", data_path)):
                source = sources.get(role)
                if not source or source.get("sha256") != ac.sha256_file(path):
                    failures.append(f"Quality source hash mismatch: {role}")
            if quality.get("checks", {}).get("independence_machine_verified") is not False:
                failures.append("Quality must explicitly state independence_machine_verified=false")
            if result.get("summary", {}).get("r_squared") != actual.get("model", {}).get("r_squared"):
                failures.append("result summary R-squared differs from statistics")
            checks.append("report, predictions, figure lineage, source hashes, and summary examined")
    except Exception as exc:
        failures.append(f"{type(exc).__name__}: {exc}")
    outcome = {"status": "valid" if not failures else "invalid", "case_id": case.get("case_id") if 'case' in locals() else None, "result_status": result.get("status") if 'result' in locals() else None, "checks": checks, "failures": failures}
    stream = sys.stdout if not failures else sys.stderr
    print(json.dumps(outcome, ensure_ascii=False, indent=2, sort_keys=True), file=stream)
    return 0 if not failures else 1


def seal(args: argparse.Namespace) -> int:
    try:
        case = ac.load_case(Path(args.case).resolve())
        configured, _ = apply_configuration(case, args, Path(args.case).resolve())
        output = Path(args.output).resolve()
        paths = ac.artifact_paths(output, configured)
        record = ac.seal_output(case, output, paths)
        print(json.dumps({"status": "sealed", "case_id": case["case_id"], "files": len(record["files"]), "seal": str(paths["seal"])}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 1


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--version", action="version", version=f"continuous-evidence {VERSION}")
    commands = root.add_subparsers(dest="command", required=True)
    for name, function, help_text in (("analyze", analyze, "Run continuous analysis and write honest result"), ("seal", seal, "Seal result and artifacts"), ("verify", verify, "Independently recompute and verify")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--case", default="/input/case.json")
        command.add_argument("--output", default="/app/output")
        command.add_argument("--config")
        if name != "seal":
            command.add_argument("--task", default="/input/task.md")
            command.add_argument("--work", default="/app/work")
            command.add_argument("--data")
            command.add_argument("--table")
            command.add_argument("--target-column")
            command.add_argument("--feature-columns")
        command.set_defaults(function=function)
    return root


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    sys.dont_write_bytecode = True
    args = parser().parse_args(argv)
    return int(args.function(args))


if __name__ == "__main__":
    raise SystemExit(main())
