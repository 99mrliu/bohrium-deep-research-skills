#!/usr/bin/env python3
"""End-to-end regression tests; all temporary work stays inside this example dir."""
import hashlib
import importlib.util
import json
import math
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
CLI = SKILL / "scripts" / "estimand_report.py"
INPUT = HERE / "example_input"
OUTPUT = HERE / "example_output"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = load_module("synthetic_generator", HERE / "generate_examples.py")
estimand = load_module("estimand_report_under_test", CLI)


def close(actual, expected, tolerance=1e-9, label="value"):
    assert actual is not None and math.isclose(actual, expected, rel_tol=tolerance, abs_tol=tolerance), (
        f"{label}: got {actual}, expected {expected}")


def invoke(root, name, case, data, output=None, fixture_config=False):
    case_dir = INPUT if fixture_config else root / name / "input"
    case_dir.mkdir(parents=True, exist_ok=True)
    if not fixture_config:
        generator.write_json(case_dir / "case.json", case)
        (case_dir / "task.md").write_text("合成测试；字段以 case.json 为准。\n", encoding="utf-8")
    contract = INPUT / "output_contract.json"
    out = Path(output) if output else root / name / "output"
    command = [sys.executable, "-B", str(CLI), "--case", str(case_dir / "case.json"),
               "--task", str(case_dir / "task.md"), "--data", str(data),
               "--output-contract", str(contract), "--work-dir", str(root / name / "work"),
               "--output-dir", str(out)]
    completed = subprocess.run(command, text=True, capture_output=True)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return completed, result, out, command


def assert_contract(result, case_id):
    required = json.loads((INPUT / "output_contract.json").read_text())["required_fields"]
    for field in required:
        assert field in result, f"missing output_contract field: {field}"
        assert result[field] is not None, f"null contract field: {field}"
    assert result["case_id"] == case_id
    assert result["status"] in {"complete", "partial", "failed"}
    assert (OUTPUT.parent / "example_output").exists()


def test_distribution_values():
    # Reference values: R qt/cdf conventions, independently tabulated.
    close(estimand.t_quantile(0.975, 10), 2.2281388519649385, 1e-9, "t quantile df=10")
    close(estimand.t_quantile(0.975, 8), 2.3060041350333704, 1e-9, "t quantile df=8")
    close(estimand.t_two_sided_p(1.0, 8), 0.34659350708733416, 1e-11, "t p df=8")
    close(estimand.t_two_sided_p(2.2281388519649385, 10), 0.05, 1e-10, "t critical p")
    close(estimand.normal_quantile(0.975), 1.959963984540054, 1e-11, "normal quantile")
    close(estimand.t_cdf(0.0, 7), 0.5, 1e-13, "t symmetry")
    print("PASS distribution reference values")


def test_independent(root):
    completed, result, out, command = invoke(root, "independent", json.loads((INPUT / "case.json").read_text()),
                                            INPUT / "independent.csv", OUTPUT, fixture_config=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr + json.dumps(result, ensure_ascii=False)
    assert_contract(result, "c0e1e220-synthetic-independent")
    assert result["status"] == "complete"
    test = result["hypothesis_test"][0]
    close(test["estimate"], 1.0, label="Welch difference")
    close(test["se"], 1.0, label="Welch SE")
    close(test["df"], 8.0, label="Welch df")
    close(test["statistic"], 1.0, label="Welch t")
    close(test["p_value"], 0.34659350708733416, 1e-10, "Welch p")
    ci = result["confidence_interval"][0]
    close(ci["lower"], 1 - 2.3060041350333704, 1e-9, "Welch CI lower")
    close(ci["upper"], 1 + 2.3060041350333704, 1e-9, "Welch CI upper")
    close(result["effect_size"][0]["estimate"], (1 / math.sqrt(2.5)) * (1 - 3 / 31), label="Hedges g")
    assert result["cleaning"]["exact_duplicates"]["count"] == 1
    assert result["cleaning"]["exact_duplicates"]["removed"] == 1
    assert (out / "deduplicated.csv").is_file()
    assert result["artifacts"]["deduplicated_csv_sha256"] == hashlib.sha256((out / "deduplicated.csv").read_bytes()).hexdigest()
    assert result["reproducibility"]["deterministic"] is True
    analysis_cleaning = result["cleaning"]["analyses"][0]
    assert analysis_cleaning["control"]["rows_excluded"] == 1
    assert analysis_cleaning["treatment"]["rows_used"] == 5
    assert result["multiplicity"]["applied"] is False
    report = (out / "report.md").read_text(encoding="utf-8")
    svg = (out / "analysis.svg").read_text(encoding="utf-8")
    # Every displayed key estimate is bound to the exact same result objects.
    for value in (test["estimate"], test["df"], test["p_value"], ci["lower"], ci["upper"],
                  result["effect_size"][0]["estimate"]):
        assert estimand.fmt(value) in report, f"report not bound to {value}"
    assert estimand.fmt(ci["estimate"]) in svg and estimand.fmt(ci["lower"]) in svg
    assert svg.lstrip().startswith("<svg") and "Raw observations" in svg and "Effect and confidence interval" in svg
    assert svg.count("<circle") >= 11  # ten retained raw observations plus effect estimate
    for source in result["sources"]:
        digest = hashlib.sha256(Path(source["path"]).read_bytes()).hexdigest()
        assert digest == source["sha256"]
    assert (root / "independent" / "work" / "result.snapshot.json").exists()
    print("PASS independent CLI, known numbers, cleaning, SHA256, JSON/report/SVG bindings")
    return command


def regression_case(case_id="c0e1e220-synthetic-regression"):
    return {"case_id": case_id, "design": "simple_linear_regression", "x": "dose", "y": "response",
            "alpha": 0.05, "unit": "response units", "synthetic": True}


def assert_regression(result, out):
    assert result["status"] == "complete", json.dumps(result, ensure_ascii=False)
    slope = next(x for x in result["confidence_interval"] if x.get("parameter") == "slope")
    intercept = next(x for x in result["confidence_interval"] if x.get("parameter") == "intercept")
    close(slope["estimate"], 2.0, label="OLS slope")
    close(intercept["estimate"], 1.0, label="OLS intercept")
    close(slope["se"], 1 / math.sqrt(17.5), label="slope SE")
    close(slope["lower"], 2 - 2.7764451051977987 / math.sqrt(17.5), 1e-10, "slope CI lower")
    close(slope["upper"], 2 + 2.7764451051977987 / math.sqrt(17.5), 1e-10, "slope CI upper")
    close(result["effect_size"][0]["estimate"], 70 / 74, label="R2")
    close(result["diagnostics"]["simple_linear_regression"]["sse"], 4.0, label="SSE")
    svg = (out / "analysis.svg").read_text(encoding="utf-8")
    assert "<polyline" in svg and "Residual diagnostics" in svg and "Fitted y =" in svg
    report = (out / "report.md").read_text(encoding="utf-8")
    assert estimand.fmt(slope["estimate"]) in report and estimand.fmt(slope["lower"]) in report


def test_regression(root):
    completed, result, out, _ = invoke(root, "regression", regression_case(), INPUT / "regression.csv")
    assert completed.returncode == 0, completed.stdout + completed.stderr + json.dumps(result, ensure_ascii=False)
    assert_contract(result, "c0e1e220-synthetic-regression")
    assert_regression(result, out)
    print("PASS regression CLI, slope/intercept/CI/R2, fitted and residual SVG")


def test_sqlite(root):
    db = root / "readonly_fixture.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE observations (id INTEGER, dose REAL, response REAL)")
    con.executemany("INSERT INTO observations VALUES (?,?,?)",
                    [(i + 1, x, y) for i, (x, y) in enumerate(zip([1, 2, 3, 4, 5, 6], [2, 6, 7, 9, 12, 12]))])
    con.commit()
    con.close()
    completed, result, out, _ = invoke(root, "sqlite", regression_case("c0e1e220-synthetic-sqlite"), db)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert_regression(result, out)
    print("PASS read-only SQLite loading")


def test_paired_and_correlation(root):
    paired_csv = root / "paired.csv"
    generator.write_csv(paired_csv, ["id", "pre", "post"],
                        [{"id": i + 1, "pre": i + 1, "post": y} for i, y in enumerate([2, 4, 6, 8])])
    case = {"case_id": "paired", "design": "paired", "pair": ["pre", "post"], "alpha": .05}
    completed, result, out, _ = invoke(root, "paired", case, paired_csv)
    assert completed.returncode == 0, json.dumps(result, ensure_ascii=False)
    close(result["hypothesis_test"][0]["estimate"], 2.5, label="paired mean")
    close(result["effect_size"][0]["estimate"], 2.5 / math.sqrt(5 / 3), label="Cohen dz")
    assert "Raw observations" in (out / "analysis.svg").read_text()
    completed, result, out, _ = invoke(root, "correlation",
        {"case_id": "correlation", "design": "correlation", "x": "dose", "y": "response"}, INPUT / "regression.csv")
    assert completed.returncode == 0, json.dumps(result, ensure_ascii=False)
    close(result["effect_size"][0]["estimate"], math.sqrt(70 / 74), label="Pearson r")
    ci = result["confidence_interval"][0]
    assert ci["lower"] < ci["estimate"] < ci["upper"] and ci["method"].startswith("Fisher")
    assert "Fisher-z CI" in (out / "analysis.svg").read_text()
    print("PASS paired mean/dz and correlation/Fisher-z paths")


def test_multiplicity(root):
    path = root / "two_outcomes.csv"
    rows = []
    for group, offset in (("a", 0), ("b", 1)):
        for i, value in enumerate([1, 2, 3, 4, 5]):
            rows.append({"group": group, "y1": value + offset, "y2": 2 * value + offset})
    generator.write_csv(path, ["group", "y1", "y2"], rows)
    case = {"case_id": "multiple", "design": "independent", "group": "group", "outcomes": ["y1", "y2"]}
    completed, result, _, _ = invoke(root, "multiple", case, path)
    assert completed.returncode == 0, json.dumps(result, ensure_ascii=False)
    assert result["multiplicity"]["applied"] is True and result["multiplicity"]["m"] == 2
    assert result["multiplicity"]["method"] == "Benjamini-Hochberg FDR"
    assert all("p_adjusted_BH" in test for test in result["hypothesis_test"])
    print("PASS multiplicity only for actually tested multiple outcomes")


def test_zero_variance_json_boundary(root):
    path = root / "constant_differences.csv"
    generator.write_csv(path, ["id", "pre", "post"],
                        [{"id": i + 1, "pre": i + 1, "post": i + 3} for i in range(4)])
    case = {"case_id": "zero-difference-variance", "design": "paired", "pair": ["pre", "post"]}
    completed, result, out, _ = invoke(root, "zero_variance", case, path)
    assert completed.returncode == 0, completed.stdout + completed.stderr + json.dumps(result, ensure_ascii=False)
    assert result["hypothesis_test"][0]["statistic"] == "Infinity"
    assert result["effect_size"][0]["estimate"] is None
    # The on-disk file remains strict JSON even when a mathematical t statistic diverges.
    assert "Infinity" in (out / "result.json").read_text() and "NaN" not in (out / "result.json").read_text()
    print("PASS strict JSON and explicit dz boundary at zero paired-difference variance")


def test_partial_and_failed(root):
    path = root / "three_groups.csv"
    generator.write_csv(path, ["group", "score"],
                        [{"group": g, "score": value} for g in ("a", "b", "c") for value in (1, 2, 3)])
    case = {"case_id": "honest-k-group-partial", "design": "independent", "group": "group", "outcome": "score"}
    completed, result, out, _ = invoke(root, "k_group_partial", case, path)
    assert completed.returncode == 2 and result["status"] == "partial"
    assert_contract(result, "honest-k-group-partial")
    assert len(result["descriptive"][0]["groups"]) == 3 and result["hypothesis_test"] == []
    assert "仅实现两独立组" in json.dumps(result["exceptions"], ensure_ascii=False)
    assert (out / "analysis.svg").exists()
    missing_case = {"case_id": "honest-missing-data-failed", "design": "independent", "group": "g", "outcome": "y"}
    completed, result, out, _ = invoke(root, "missing_failed", missing_case, root / "does-not-exist.csv")
    assert completed.returncode == 1 and result["status"] == "failed"
    assert_contract(result, "honest-missing-data-failed")
    assert result["exceptions"] and (out / "report.md").exists()
    print("PASS honest k-group partial and missing-data failed outputs with all contract fields")


def test_unknown_contract(root):
    contract = root / "unknown_contract.json"
    required = json.loads((INPUT / "output_contract.json").read_text())["required_fields"]
    generator.write_json(contract, {"required_fields": required + ["future_unmapped_field"]})
    out = root / "unknown_contract_output"
    command = [sys.executable, "-B", str(CLI), "--case", str(INPUT / "case.json"),
               "--task", str(INPUT / "task.md"), "--data", str(INPUT / "independent.csv"),
               "--output-contract", str(contract), "--work-dir", str(root / "unknown_contract_work"),
               "--output-dir", str(out)]
    completed = subprocess.run(command, text=True, capture_output=True)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert completed.returncode == 2 and result["status"] == "partial"
    assert result["future_unmapped_field"] is None
    assert any("future_unmapped_field" in item.get("fields", [])
               for item in result["exceptions"] if item.get("stage") == "output_contract")
    print("PASS unknown contract field remains null and forces honest partial")


def normalize_example_paths():
    """Keep real generated values/hashes but remove machine-specific display paths."""
    for name in ("result.json", "report.md"):
        path = OUTPUT / name
        text = path.read_text(encoding="utf-8").replace(str(INPUT), "examples/example_input")
        path.write_text(text, encoding="utf-8")


def main():
    generator.write_fixtures(INPUT)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    test_distribution_values()
    with tempfile.TemporaryDirectory(prefix=".validation-", dir=HERE) as temp:
        root = Path(temp)
        command = test_independent(root)
        test_regression(root)
        test_sqlite(root)
        test_paired_and_correlation(root)
        test_multiplicity(root)
        test_zero_variance_json_boundary(root)
        test_partial_and_failed(root)
        test_unknown_contract(root)
    normalize_example_paths()
    print("ALL TESTS PASSED")
    print("Representative independent command:")
    print(" ".join(command))
    print(f"Representative outputs: {OUTPUT}")


if __name__ == "__main__":
    main()
