#!/usr/bin/env python3
"""Synthetic statistical regressions; these assertions must fail on the 70-point baseline."""
from __future__ import annotations
import importlib.util
import math
from pathlib import Path
import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pipeline", ROOT / "scripts/lineage_pipeline.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def test_group_order_and_alpha():
    a = np.array([1., 2., 3., 4., 5.])
    b = np.array([3., 4., 5., 6., 7.])
    out = p.welch_test(a, b, 0.10)
    expected = stats.ttest_ind(a, b, equal_var=False)
    assert math.isclose(out["p_value"], expected.pvalue, rel_tol=1e-12)
    assert out["mean_difference"] == -2.0
    g, ci, _ = p.hedges_g(a, b, 0.10)
    assert ci is not None and math.isclose(ci[1] - g, stats.norm.ppf(.95) * math.sqrt((len(a)+len(b))/(len(a)*len(b)) + g*g/(2*(len(a)+len(b)-2))), rel_tol=1e-12), "Hedges CI must use requested alpha, not fixed 95%"


def test_correlation_and_regression_functions():
    x = np.array([1., 2., 3., 4., 5., 6.])
    y = 2*x + 1
    corr = p.pearson_correlation(x, y, 0.05)
    assert corr["status"] == "ok"
    assert math.isclose(corr["r"], 1.0, abs_tol=1e-12)
    assert math.isclose(corr["r_squared"], 1.0, abs_tol=1e-12)
    assert math.isclose(corr["slope_per_x_unit"], 2.0, abs_tol=1e-12)
    assert math.isclose(corr["intercept"], 1.0, abs_tol=1e-12)
    assert corr["confidence_interval"][0] <= corr["r"] <= corr["confidence_interval"][1]
    reg = p.simple_linear_regression(x, y, 0.05)
    assert reg["status"] == "ok"
    assert math.isclose(reg["slope"], 2.0, abs_tol=1e-12)
    assert math.isclose(reg["intercept"], 1.0, abs_tol=1e-12)
    assert math.isclose(reg["r_squared"], 1.0, abs_tol=1e-12)
    assert reg["slope_ci"][0] <= 2 <= reg["slope_ci"][1]


def test_diagnostics_are_not_a_gate():
    a = np.array([1., 2., 2., 3., 10.])
    b = np.array([2., 3., 3., 4., 11.])
    out = p.group_diagnostics([a, b], ["a", "b"], .05)
    assert out["selection_policy"] == "prespecified_Welch_not_diagnostic_gated"
    assert out["normality"]["method"] == "Shapiro-Wilk"
    assert out["variance_homogeneity"]["method"] == "Brown-Forsythe (Levene median)"
    assert out["selection_policy"] == "prespecified_Welch_not_diagnostic_gated"


def main():
    tests = [test_group_order_and_alpha, test_correlation_and_regression_functions, test_diagnostics_are_not_a_gate]
    failures = []
    for fn in tests:
        try:
            fn()
            print("PASS", fn.__name__)
        except Exception as exc:
            failures.append((fn.__name__, repr(exc)))
            print("FAIL", fn.__name__, repr(exc))
    if failures:
        raise SystemExit(1)
    print(f"ALL {len(tests)} STATISTICAL REGRESSIONS PASSED")

if __name__ == "__main__":
    main()
