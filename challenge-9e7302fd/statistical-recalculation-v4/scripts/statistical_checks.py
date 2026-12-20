#!/usr/bin/env python3
"""Deterministic recalculation of explicitly supplied published summaries.

No raw observations are invented. A result describes arithmetic consistency only;
it does not by itself establish that a statistical model was appropriate.
"""
import argparse
import json
import math
import sys

try:
    from scipy import stats as _stats
except ImportError:
    _stats = None

VERSION = "1.2"


def _number(value, name, positive=False, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    if positive and value <= 0:
        raise ValueError(f"{name} must be > 0")
    if integer and value != int(value):
        raise ValueError(f"{name} must be an integer")
    return value


def _normal_p(z):
    return math.erfc(abs(z) / math.sqrt(2.0))


def _critical(alpha, df=None):
    if df is None:
        if _stats is not None:
            return float(_stats.norm.ppf(1 - alpha / 2))
        return 1.959963984540054 if abs(alpha - 0.05) < 1e-12 else None
    if _stats is None:
        return None
    return float(_stats.t.ppf(1 - alpha / 2, df))


def _p_from_t(t_value, df):
    if _stats is None:
        return None
    return float(2 * _stats.t.sf(abs(t_value), df))


def _reported_p(computed_p, item):
    reported = item.get("reported_p")
    text = item.get("reported_p_text")
    answer = {"reported_p": reported, "reported_p_text": text}
    if reported is not None:
        observed = _number(reported, "reported_p")
        if not 0 <= observed <= 1 or computed_p is None:
            raise ValueError("reported_p must be in [0,1] and computed_p available")
        tolerance = _number(item.get("p_tolerance", 0.0005), "p_tolerance", positive=True)
        answer.update(difference=computed_p - observed, tolerance=tolerance,
                      status="match" if abs(computed_p - observed) <= tolerance else "mismatch")
    elif isinstance(text, str) and text.strip():
        cleaned = text.strip().replace(" ", "")
        if computed_p is None:
            answer["status"] = "not_evaluable"
        else:
            operator = next((op for op in ("<=", ">=", "≤", "≥", "<", ">", "=") if cleaned.startswith(op)), None)
            if operator is None:
                answer["status"] = "not_evaluable"
                answer["note"] = "reported_p_text must begin with <, >, =, <=, >=, ≤, or ≥"
            else:
                observed = _number(float(cleaned[len(operator):]), "reported p threshold")
                if not 0 <= observed <= 1:
                    raise ValueError("reported p threshold must be in [0,1]")
                if operator in {"<", ">", "<=", ">=", "≤", "≥"}:
                    matches = {"<": computed_p < observed, ">": computed_p > observed,
                               "<=": computed_p <= observed, "≤": computed_p <= observed,
                               ">=": computed_p >= observed, "≥": computed_p >= observed}
                    answer["status"] = "match" if matches[operator] else "mismatch"
                else:
                    tolerance = _number(item.get("p_tolerance", 0.0005), "p_tolerance", positive=True)
                    answer.update(difference=computed_p - observed, tolerance=tolerance,
                                  status="match" if abs(computed_p - observed) <= tolerance else "mismatch")
    else:
        answer["status"] = "not_reported"
    return answer


def _ci_compare(computed, reported, tolerance):
    if reported is None:
        return {"status": "not_reported", "reported_ci": None}
    if not isinstance(reported, list) or len(reported) != 2:
        raise ValueError("reported_ci must be [lower, upper]")
    observed = [_number(x, "reported_ci endpoint") for x in reported]
    differences = [computed[i] - observed[i] for i in range(2)]
    return {"status": "match" if all(abs(x) <= tolerance for x in differences) else "mismatch",
            "reported_ci": observed, "differences": differences, "tolerance": tolerance}


def _value_compare(computed, reported, tolerance):
    if reported is None:
        return {"status": "not_reported", "reported_value": None}
    observed = _number(reported, "reported effect")
    return {"status": "match" if abs(computed - observed) <= tolerance else "mismatch",
            "reported_value": observed, "difference": computed - observed, "tolerance": tolerance}


def _ratio_effect(item, x1, n1, x2, n2, alpha, kind):
    try:
        if kind == "risk_ratio":
            if x1 == 0 or x2 == 0:
                raise ValueError("zero event cell; no automatic continuity correction is applied")
            effect = (x1 / n1) / (x2 / n2)
            log_se = math.sqrt(1 / x1 - 1 / n1 + 1 / x2 - 1 / n2)
            reported = item.get("reported_risk_ratio")
            reported_ci = item.get("reported_risk_ratio_ci")
            label = "Risk ratio with natural-log Wald CI"
        else:
            if min(x1, x2, n1 - x1, n2 - x2) == 0:
                raise ValueError("zero 2x2 cell; no automatic continuity correction is applied")
            effect = (x1 / (n1 - x1)) / (x2 / (n2 - x2))
            log_se = math.sqrt(1 / x1 + 1 / (n1 - x1) + 1 / x2 + 1 / (n2 - x2))
            reported = item.get("reported_odds_ratio")
            reported_ci = item.get("reported_odds_ratio_ci")
            label = "Odds ratio with natural-log Wald CI"
        crit = _critical(alpha)
        if crit is None:
            raise RuntimeError("normal critical value unavailable for this alpha")
        log_effect = math.log(effect)
        ci = [math.exp(log_effect - crit * log_se), math.exp(log_effect + crit * log_se)]
        return {"status": "evaluated", "method": label, "effect": effect,
                "standard_error_log_scale": log_se, "confidence_interval": ci,
                "effect_comparison": _value_compare(effect, reported, _number(item.get("ratio_tolerance", 0.005), "ratio_tolerance", positive=True)),
                "ci_comparison": _ci_compare(ci, reported_ci, _number(item.get("ratio_ci_tolerance", 0.005), "ratio_ci_tolerance", positive=True))}
    except (ValueError, RuntimeError, TypeError, OverflowError, ZeroDivisionError) as exc:
        return {"status": "not_evaluable", "reason": str(exc)}


def _continuous(item, paired=False):
    if paired:
        mean = _number(item.get("mean_difference"), "mean_difference")
        sd = _number(item.get("sd_difference"), "sd_difference", positive=True)
        n = _number(item.get("n"), "n", positive=True, integer=True)
        if n < 2:
            raise ValueError("n must be >= 2")
        se = sd / math.sqrt(n)
        df = n - 1
        label = "paired mean difference"
    else:
        mean1 = _number(item.get("mean1"), "mean1")
        mean2 = _number(item.get("mean2"), "mean2")
        sd1 = _number(item.get("sd1"), "sd1", positive=True)
        sd2 = _number(item.get("sd2"), "sd2", positive=True)
        n1 = _number(item.get("n1"), "n1", positive=True, integer=True)
        n2 = _number(item.get("n2"), "n2", positive=True, integer=True)
        if min(n1, n2) < 2:
            raise ValueError("n1 and n2 must be >= 2")
        mean = mean1 - mean2
        v1, v2 = sd1 * sd1 / n1, sd2 * sd2 / n2
        se = math.sqrt(v1 + v2)
        df = (v1 + v2) ** 2 / (v1 * v1 / (n1 - 1) + v2 * v2 / (n2 - 1))
        label = "Welch mean difference (group 1 minus group 2)"
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    t_value = mean / se
    p_value = _p_from_t(t_value, df)
    crit = _critical(alpha, df)
    ci = [mean - crit * se, mean + crit * se] if crit is not None else None
    tolerance = _number(item.get("ci_tolerance", 0.005), "ci_tolerance", positive=True)
    return {"method": label, "effect": mean, "standard_error": se, "df": df,
            "t": t_value, "p_value": p_value, "confidence_interval": ci,
            "p_comparison": _reported_p(p_value, item),
            "ci_comparison": _ci_compare(ci, item.get("reported_ci"), tolerance) if ci else {"status": "not_evaluable", "reason": "SciPy t quantile unavailable"},
            "assumptions": ["summary statistics identify the stated analysis", "two-sided test and CI", "same effect direction as source"]}


def _two_proportions(item):
    x1 = _number(item.get("x1"), "x1", integer=True)
    x2 = _number(item.get("x2"), "x2", integer=True)
    n1 = _number(item.get("n1"), "n1", positive=True, integer=True)
    n2 = _number(item.get("n2"), "n2", positive=True, integer=True)
    if not (0 <= x1 <= n1 and 0 <= x2 <= n2):
        raise ValueError("event counts must lie between zero and group size")
    p1, p2 = x1 / n1, x2 / n2
    difference = p1 - p2
    se_unpooled = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    pooled = (x1 + x2) / (n1 + n2)
    se_pooled = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    z = difference / se_pooled if se_pooled else None
    p_value = _normal_p(z) if z is not None else None
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    crit = _critical(alpha)
    ci = [difference - crit * se_unpooled, difference + crit * se_unpooled] if crit is not None else None
    tolerance = _number(item.get("ci_tolerance", 0.0005), "ci_tolerance", positive=True)
    result = {"method": "two-proportion z test without continuity correction; Wald risk-difference CI",
              "proportions": [p1, p2], "risk_difference": difference,
              "p_value": p_value, "confidence_interval": ci,
              "p_comparison": _reported_p(p_value, item),
              "ci_comparison": _ci_compare(ci, item.get("reported_ci"), tolerance) if ci else {"status": "not_evaluable"},
              "assumptions": ["independent groups", "two-sided test", "no continuity correction",
                              "top-level CI concerns risk difference; RR and OR use separate natural-log Wald CIs",
                              "zero cells do not receive an automatic continuity correction"]}
    result["risk_ratio"] = _ratio_effect(item, x1, n1, x2, n2, alpha, "risk_ratio")
    result["odds_ratio"] = _ratio_effect(item, x1, n1, x2, n2, alpha, "odds_ratio")
    return result


def _count_percentage(item):
    count = _number(item.get("count"), "count", integer=True)
    denominator = _number(item.get("denominator"), "denominator", positive=True, integer=True)
    reported = _number(item.get("reported_percent"), "reported_percent")
    if not 0 <= count <= denominator:
        raise ValueError("count must lie between zero and denominator")
    computed = 100 * count / denominator
    tolerance = _number(item.get("percentage_point_tolerance", 0.05), "percentage_point_tolerance", positive=True)
    return {"method": "100 * count / denominator", "computed_percent": computed,
            "reported_percent": reported, "difference_percentage_points": computed - reported,
            "tolerance_percentage_points": tolerance,
            "status": "match" if abs(computed - reported) <= tolerance else "mismatch"}


def _ci_p_consistency(item):
    effect = _number(item.get("effect"), "effect")
    ci = item.get("reported_ci")
    if not isinstance(ci, list) or len(ci) != 2:
        raise ValueError("reported_ci must be [lower, upper]")
    lower, upper = [_number(x, "CI endpoint") for x in ci]
    if not lower < upper or not lower <= effect <= upper:
        raise ValueError("CI must be ordered and contain effect")
    if abs((effect - lower) - (upper - effect)) > _number(item.get("symmetry_tolerance", 1e-6), "symmetry_tolerance", positive=True):
        raise ValueError("raw-scale CI is not symmetric around effect; use the correct scale instead")
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    df = item.get("df")
    df = _number(df, "df", positive=True) if df is not None else None
    crit = _critical(alpha, df)
    if crit is None:
        raise RuntimeError("SciPy is required for this critical value")
    se = (upper - lower) / (2 * crit)
    z_or_t = effect / se
    p_value = _p_from_t(z_or_t, df) if df is not None else _normal_p(z_or_t)
    return {"method": "two-sided p implied by symmetric raw-scale Wald CI", "effect": effect,
            "implied_standard_error": se, "p_value": p_value,
            "p_comparison": _reported_p(p_value, item),
            "assumptions": ["same effect and analysis", "raw additive scale", "Wald CI", "matching alpha"]}


def _log_ratio_ci_p_consistency(item):
    ratio = _number(item.get("ratio"), "ratio", positive=True)
    ci = item.get("reported_ci")
    if not isinstance(ci, list) or len(ci) != 2:
        raise ValueError("reported_ci must be [lower, upper]")
    lower, upper = [_number(x, "CI endpoint", positive=True) for x in ci]
    if not lower < upper or not lower <= ratio <= upper:
        raise ValueError("ratio CI must be ordered, positive and contain the ratio")
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    df = item.get("df")
    df = _number(df, "df", positive=True) if df is not None else None
    crit = _critical(alpha, df)
    if crit is None:
        raise RuntimeError("SciPy is required for this critical value")
    log_ratio = math.log(ratio)
    log_lower, log_upper = math.log(lower), math.log(upper)
    se = (log_upper - log_lower) / (2 * crit)
    statistic = log_ratio / se
    p_value = _p_from_t(statistic, df) if df is not None else _normal_p(statistic)
    return {"method": "two-sided p implied by a ratio-scale Wald CI after log transformation",
            "ratio": ratio, "log_ratio": log_ratio, "implied_standard_error": se,
            "z_or_t": statistic, "p_value": p_value,
            "log_scale_center_offset": log_ratio - (log_lower + log_upper) / 2,
            "p_comparison": _reported_p(p_value, item),
            "assumptions": ["same ratio effect and analysis", "positive RR/OR/HR/rate-ratio scale",
                            "two-sided Wald CI on the natural-log scale", "matching alpha",
                            "small center offsets may reflect reported CI rounding"]}


def _sample_size(item):
    effect = _number(item.get("effect"), "effect", positive=True)
    sd = _number(item.get("sd"), "sd", positive=True)
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    power = _number(item.get("power", 0.8), "power", positive=True)
    ratio = _number(item.get("allocation_ratio", 1.0), "allocation_ratio", positive=True)
    if not 0 < alpha < 1 or not 0 < power < 1:
        raise ValueError("alpha and power must be between zero and one")
    if _stats is not None:
        za = float(_stats.norm.ppf(1 - alpha / 2))
        zb = float(_stats.norm.ppf(power))
    elif abs(alpha - 0.05) < 1e-12 and abs(power - 0.8) < 1e-12:
        za, zb = 1.959963984540054, 0.8416212335729143
    else:
        raise RuntimeError("SciPy is required except for alpha=0.05 and power=0.8")
    base = ((za + zb) * sd / effect) ** 2
    n1 = math.ceil(base * (1 + 1 / ratio))
    n2 = math.ceil(base * (1 + ratio))
    result = {"method": "normal approximation for two independent means, two-sided alpha",
              "required_n1": n1, "required_n2": n2, "total_before_attrition": n1 + n2,
              "formula_inputs": {"effect": effect, "sd": sd, "alpha": alpha, "power": power, "allocation_ratio_n2_over_n1": ratio}}
    if item.get("reported_n_per_group") is not None and abs(ratio - 1) < 1e-12:
        reported = _number(item.get("reported_n_per_group"), "reported_n_per_group", positive=True, integer=True)
        result["reported_n_per_group"] = reported
        result["status"] = "match" if reported == n1 else "mismatch"
    else:
        result["status"] = "computed_only"
    attrition = item.get("attrition_fraction")
    if attrition is not None:
        attrition = _number(attrition, "attrition_fraction")
        if not 0 <= attrition < 1:
            raise ValueError("attrition_fraction must be in [0,1)")
        result["total_inflated_for_attrition"] = math.ceil(n1 / (1 - attrition)) + math.ceil(n2 / (1 - attrition))
    return result


def _sample_size_two_proportions(item):
    p1 = _number(item.get("p1"), "p1")
    p2 = _number(item.get("p2"), "p2")
    if not (0 <= p1 <= 1 and 0 <= p2 <= 1) or p1 == p2:
        raise ValueError("p1 and p2 must be in [0,1] and distinct")
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    power = _number(item.get("power", 0.8), "power", positive=True)
    ratio = _number(item.get("allocation_ratio", 1.0), "allocation_ratio", positive=True)
    if not 0 < alpha < 1 or not 0 < power < 1:
        raise ValueError("alpha and power must be between zero and one")
    if _stats is not None:
        za = float(_stats.norm.ppf(1 - alpha / 2))
        zb = float(_stats.norm.ppf(power))
    elif abs(alpha - 0.05) < 1e-12 and abs(power - 0.8) < 1e-12:
        za, zb = 1.959963984540054, 0.8416212335729143
    else:
        raise RuntimeError("SciPy is required except for alpha=0.05 and power=0.8")
    pooled_planning = (p1 + ratio * p2) / (1 + ratio)
    null_component = pooled_planning * (1 - pooled_planning) * (1 + 1 / ratio)
    alternative_component = p1 * (1 - p1) + p2 * (1 - p2) / ratio
    if null_component <= 0 or alternative_component < 0:
        raise ValueError("planning proportions do not define a usable variance")
    raw_n1 = (za * math.sqrt(null_component) + zb * math.sqrt(alternative_component)) ** 2 / (p1 - p2) ** 2
    n1 = math.ceil(raw_n1)
    n2 = math.ceil(ratio * raw_n1)
    result = {"method": "normal approximation for two independent proportions; pooled null and unpooled alternative variance",
              "required_n1": n1, "required_n2": n2, "total_before_attrition": n1 + n2,
              "formula_inputs": {"p1": p1, "p2": p2, "alpha": alpha, "power": power,
                                 "allocation_ratio_n2_over_n1": ratio,
                                 "pooled_planning_proportion": pooled_planning}}
    if item.get("reported_n_per_group") is not None and abs(ratio - 1) < 1e-12:
        reported = _number(item.get("reported_n_per_group"), "reported_n_per_group", positive=True, integer=True)
        result["reported_n_per_group"] = reported
        result["status"] = "match" if reported == n1 else "mismatch"
    else:
        result["status"] = "computed_only"
    attrition = item.get("attrition_fraction")
    if attrition is not None:
        attrition = _number(attrition, "attrition_fraction")
        if not 0 <= attrition < 1:
            raise ValueError("attrition_fraction must be in [0,1)")
        result["total_inflated_for_attrition"] = math.ceil(n1 / (1 - attrition)) + math.ceil(n2 / (1 - attrition))
    return result


def _multiplicity(item):
    values = item.get("p_values")
    if not isinstance(values, list) or not values:
        raise ValueError("p_values must be a nonempty list")
    p_values = [_number(x, "p value") for x in values]
    if any(x < 0 or x > 1 for x in p_values):
        raise ValueError("p values must be in [0,1]")
    method = item.get("method", "holm")
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [None] * m
    if method == "holm":
        running = 0.0
        for rank, index in enumerate(order):
            running = max(running, min(1.0, (m - rank) * p_values[index]))
            adjusted[index] = running
    elif method == "bh":
        running = 1.0
        for rank in range(m - 1, -1, -1):
            index = order[rank]
            running = min(running, p_values[index] * m / (rank + 1))
            adjusted[index] = running
    else:
        raise ValueError("method must be holm or bh")
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    labels = item.get("labels") if isinstance(item.get("labels"), list) else [str(i + 1) for i in range(m)]
    if len(labels) != m:
        raise ValueError("labels length must equal p_values length")
    return {"method": method, "alpha": alpha,
            "tests": [{"label": labels[i], "p_value": p_values[i], "adjusted_p": adjusted[i],
                       "significant_after_adjustment": adjusted[i] <= alpha} for i in range(m)]}


def _correlation(item):
    r = _number(item.get("r"), "r")
    n = _number(item.get("n"), "n", positive=True, integer=True)
    if not -1 < r < 1 or n <= 3:
        raise ValueError("r must be strictly inside [-1,1] and n > 3")
    df = n - 2
    t_value = r * math.sqrt(df / (1 - r * r))
    p_value = _p_from_t(t_value, df)
    z = math.atanh(r)
    se = 1 / math.sqrt(n - 3)
    alpha = _number(item.get("alpha", 0.05), "alpha", positive=True)
    crit = _critical(alpha)
    ci = [math.tanh(z - crit * se), math.tanh(z + crit * se)] if crit is not None else None
    return {"method": "Pearson r t test and Fisher-z CI", "r": r, "df": df, "t": t_value,
            "p_value": p_value, "confidence_interval": ci,
            "p_comparison": _reported_p(p_value, item),
            "ci_comparison": _ci_compare(ci, item.get("reported_ci"), _number(item.get("ci_tolerance", 0.0005), "ci_tolerance", positive=True)) if ci else {"status": "not_evaluable"},
            "assumptions": ["independent pairs", "bivariate normal interpretation for the test and Fisher CI"]}


def evaluate(item):
    check_id = item.get("check_id", "unnamed")
    base = {"check_id": check_id, "type": item.get("type"),
            "location": item.get("location"), "source_quote": item.get("source_quote"),
            "source_file": item.get("source_file"), "parameters": {k: v for k, v in item.items() if k not in {"check_id", "type", "location", "source_quote", "source_file"}}}
    try:
        kind = item.get("type")
        if kind == "welch_two_means":
            computed = _continuous(item, paired=False)
        elif kind == "paired_mean_difference":
            computed = _continuous(item, paired=True)
        elif kind == "two_proportions":
            computed = _two_proportions(item)
        elif kind == "count_percentage":
            computed = _count_percentage(item)
        elif kind == "ci_p_consistency":
            computed = _ci_p_consistency(item)
        elif kind == "log_ratio_ci_p_consistency":
            computed = _log_ratio_ci_p_consistency(item)
        elif kind == "sample_size_two_means":
            computed = _sample_size(item)
        elif kind == "sample_size_two_proportions":
            computed = _sample_size_two_proportions(item)
        elif kind == "multiplicity":
            computed = _multiplicity(item)
        elif kind == "correlation":
            computed = _correlation(item)
        else:
            raise ValueError(f"unsupported check type: {kind}")
        base.update(status="evaluated", calculation=computed)
    except (ValueError, RuntimeError, TypeError, OverflowError, ZeroDivisionError) as exc:
        base.update(status="not_evaluable", reason=str(exc))
    return base


def run_document(document):
    checks = document.get("checks") if isinstance(document, dict) else document
    if not isinstance(checks, list):
        raise ValueError("statistics input must be a list or an object with a checks list")
    results = [evaluate(item) if isinstance(item, dict) else {"check_id": str(i + 1), "status": "not_evaluable", "reason": "check is not an object"} for i, item in enumerate(checks)]
    return {"engine_version": VERSION, "scipy_available": _stats is not None,
            "scope": "Arithmetic consistency of supplied summaries; not proof of model adequacy.",
            "results": results,
            "summary": {"total": len(results), "evaluated": sum(x["status"] == "evaluated" for x in results),
                        "not_evaluable": sum(x["status"] != "evaluated" for x in results)}}


def _self_test():
    doc = {"checks": [
        {"check_id": "paired", "type": "paired_mean_difference", "mean_difference": 2, "sd_difference": 3, "n": 16, "reported_p_text": "=0.018"},
        {"check_id": "prop", "type": "two_proportions", "x1": 20, "n1": 40, "x2": 10, "n2": 40},
        {"check_id": "holm", "type": "multiplicity", "method": "holm", "p_values": [0.01, 0.04, 0.03]},
        {"check_id": "bad", "type": "count_percentage", "count": 8, "denominator": 0, "reported_percent": 10}
    ]}
    out = run_document(doc)
    assert out["summary"] == {"total": 4, "evaluated": 3, "not_evaluable": 1}
    assert out["results"][0]["calculation"]["p_comparison"]["status"] == "match"
    assert abs(out["results"][1]["calculation"]["risk_difference"] - 0.25) < 1e-12
    assert out["results"][2]["calculation"]["tests"][1]["adjusted_p"] == 0.06
    print(json.dumps(out, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", help="JSON list or {checks:[...]}")
    parser.add_argument("--out", help="output JSON; stdout if omitted")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        _self_test()
        return
    if not args.input:
        parser.error("--input is required unless --self-test is used")
    try:
        with open(args.input, encoding="utf-8") as handle:
            output = run_document(json.load(handle))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
    text = json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
