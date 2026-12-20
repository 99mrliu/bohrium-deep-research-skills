#!/usr/bin/env python3
"""Synthetic regression tests for statistical recalculation and evidence links."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SPEC = importlib.util.spec_from_file_location("statistical_checks", ROOT / "scripts" / "statistical_checks.py")
CHECKS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKS)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_command(*args):
    subprocess.run([sys.executable, *map(str, args)], check=True, capture_output=True,
                   text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


class StatisticalEngineTest(unittest.TestCase):
    def test_log_ratio_ci_p_consistency(self):
        result = CHECKS.run_document({"checks": [{
            "check_id": "RR-CI", "type": "log_ratio_ci_p_consistency",
            "ratio": 1.5, "reported_ci": [1.1, 2.05],
            "reported_p": 0.011, "p_tolerance": 0.0005
        }]})["results"][0]
        self.assertEqual(result["status"], "evaluated")
        calculation = result["calculation"]
        self.assertAlmostEqual(calculation["p_value"], 0.010676210970746294, places=14)
        self.assertEqual(calculation["p_comparison"]["status"], "match")
        self.assertGreater(abs(calculation["log_scale_center_offset"]), 0)

    def test_log_ratio_rejects_nonpositive_inputs(self):
        result = CHECKS.evaluate({"check_id": "bad-ratio", "type": "log_ratio_ci_p_consistency",
                                  "ratio": -1, "reported_ci": [0.5, 2], "reported_p": 0.05})
        self.assertEqual(result["status"], "not_evaluable")

    def test_sample_size_two_proportions_and_attrition(self):
        result = CHECKS.evaluate({
            "check_id": "N-PROP", "type": "sample_size_two_proportions",
            "p1": 0.5, "p2": 0.2, "alpha": 0.05, "power": 0.8,
            "allocation_ratio": 1, "reported_n_per_group": 38, "attrition_fraction": 0.1
        })
        self.assertEqual(result["status"], "evaluated")
        calculation = result["calculation"]
        self.assertEqual(calculation["required_n1"], 39)
        self.assertEqual(calculation["required_n2"], 39)
        self.assertEqual(calculation["total_before_attrition"], 78)
        self.assertEqual(calculation["total_inflated_for_attrition"], 88)
        self.assertEqual(calculation["status"], "mismatch")

    def test_sample_size_two_proportions_match(self):
        result = CHECKS.evaluate({"check_id": "N-PROP2", "type": "sample_size_two_proportions",
                                  "p1": 0.4, "p2": 0.2, "reported_n_per_group": 82})
        self.assertEqual(result["calculation"]["required_n1"], 82)
        self.assertEqual(result["calculation"]["status"], "match")

    def test_sample_size_two_proportions_unequal_allocation_and_invalid_input(self):
        unequal = CHECKS.evaluate({"check_id": "N-PROP3", "type": "sample_size_two_proportions",
                                   "p1": 0.5, "p2": 0.2, "allocation_ratio": 2})
        self.assertEqual(unequal["calculation"]["required_n1"], 28)
        self.assertEqual(unequal["calculation"]["required_n2"], 56)
        self.assertEqual(unequal["calculation"]["status"], "computed_only")
        invalid = CHECKS.evaluate({"check_id": "N-EQUAL", "type": "sample_size_two_proportions",
                                   "p1": 0.2, "p2": 0.2})
        self.assertEqual(invalid["status"], "not_evaluable")

    def test_two_proportions_ratio_effects_and_confidence_intervals(self):
        result = CHECKS.evaluate({
            "check_id": "RATIOS", "type": "two_proportions",
            "x1": 20, "n1": 40, "x2": 10, "n2": 40,
            "reported_risk_ratio": 2.0, "reported_risk_ratio_ci": [1.08, 3.72],
            "reported_odds_ratio": 3.0, "reported_odds_ratio_ci": [1.16, 7.73],
            "ratio_tolerance": 0.005, "ratio_ci_tolerance": 0.005
        })
        calculation = result["calculation"]
        self.assertAlmostEqual(calculation["risk_ratio"]["effect"], 2.0)
        self.assertAlmostEqual(calculation["risk_ratio"]["confidence_interval"][0], 1.076109420254179, places=13)
        self.assertAlmostEqual(calculation["risk_ratio"]["confidence_interval"][1], 3.7170941213907343, places=13)
        self.assertAlmostEqual(calculation["odds_ratio"]["effect"], 3.0)
        self.assertAlmostEqual(calculation["odds_ratio"]["confidence_interval"][0], 1.1639969608711025, places=13)
        self.assertAlmostEqual(calculation["odds_ratio"]["confidence_interval"][1], 7.7319789505847645, places=13)
        self.assertEqual(calculation["risk_ratio"]["effect_comparison"]["status"], "match")
        self.assertEqual(calculation["risk_ratio"]["ci_comparison"]["status"], "match")
        self.assertEqual(calculation["odds_ratio"]["ci_comparison"]["status"], "match")

    def test_two_proportions_reported_ratio_mismatch(self):
        result = CHECKS.evaluate({"check_id": "RR-BAD", "type": "two_proportions",
                                  "x1": 20, "n1": 40, "x2": 10, "n2": 40,
                                  "reported_risk_ratio": 1.8})
        self.assertEqual(result["calculation"]["risk_ratio"]["effect_comparison"]["status"], "mismatch")

    def test_two_proportions_zero_cell_does_not_invent_correction(self):
        result = CHECKS.evaluate({"check_id": "ZERO", "type": "two_proportions",
                                  "x1": 0, "n1": 40, "x2": 10, "n2": 40})
        self.assertEqual(result["status"], "evaluated")
        self.assertEqual(result["calculation"]["risk_ratio"]["status"], "not_evaluable")
        self.assertEqual(result["calculation"]["odds_ratio"]["status"], "not_evaluable")
        self.assertIn("correction", result["calculation"]["risk_ratio"]["reason"])

    def test_unicode_p_value_inequalities(self):
        lower = CHECKS.evaluate({"check_id": "P-LE", "type": "paired_mean_difference",
                                 "mean_difference": 2, "sd_difference": 3, "n": 16,
                                 "reported_p_text": "≤0.05"})
        upper = CHECKS.evaluate({"check_id": "P-GE", "type": "paired_mean_difference",
                                 "mean_difference": 2, "sd_difference": 3, "n": 16,
                                 "reported_p_text": "≥0.05"})
        self.assertEqual(lower["calculation"]["p_comparison"]["status"], "match")
        self.assertEqual(upper["calculation"]["p_comparison"]["status"], "mismatch")


class EvidenceGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="statistical-evidence-regression-")
        self.base = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, review, statistics, figure_comparison=None):
        work, output = self.base / "work", self.base / "output"
        run_command(ROOT / "scripts" / "audit_workflow.py", "init",
                    "--input-dir", EXAMPLES / "synthetic-input", "--work-dir", work, "--out-dir", output)
        review_path = self.base / "review.json"
        statistics_path = self.base / "statistics.json"
        review_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
        statistics_path.write_text(json.dumps(statistics, ensure_ascii=False), encoding="utf-8")
        args = [ROOT / "scripts" / "audit_workflow.py", "finalize", "--work-dir", work,
                "--out-dir", output, "--review", review_path, "--statistics", statistics_path]
        if figure_comparison is not None:
            figure_path = self.base / "figure.json"
            figure_path.write_text(json.dumps(figure_comparison, ensure_ascii=False), encoding="utf-8")
            args += ["--figure-comparison", figure_path]
        run_command(*args)
        return load_json(output / "result.json")

    def isolated_review(self):
        review = load_json(EXAMPLES / "review.json")
        review["coverage"]["academic_norms"] = {"status": "checked_clean", "notes": "合成回归隔离统计与图文证据门控。"}
        return review

    def test_figure_renderer_uses_portable_path(self):
        output = self.base / "figure-render"
        spec = load_json(EXAMPLES / "figure_spec.json")
        spec["comparisons"][0]["source_file"] = "manuscript.md"
        spec_path = self.base / "figure-spec.json"
        spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        run_command(ROOT / "scripts" / "figure_audit.py", "--spec", spec_path, "--out-dir", output)
        comparison = load_json(output / "comparison.json")
        self.assertEqual(comparison["reconstruction"], "reconstruction.png")
        self.assertEqual(comparison["comparisons"][0]["source_file"], "manuscript.md")
        self.assertTrue((output / "reconstruction.png").is_file())
        second = self.base / "figure-render-second"
        run_command(ROOT / "scripts" / "figure_audit.py", "--spec", spec_path, "--out-dir", second)
        self.assertEqual((output / "comparison.json").read_bytes(), (second / "comparison.json").read_bytes())
        self.assertEqual((output / "reconstruction.png").read_bytes(), (second / "reconstruction.png").read_bytes())

    def test_unreferenced_statistical_quote_failure_forces_partial(self):
        statistics = load_json(EXAMPLES / "statistics.json")
        statistics["checks"].append({"check_id": "S999", "type": "count_percentage",
                                     "count": 1, "denominator": 2, "reported_percent": 50,
                                     "source_quote": "不存在于合成稿件中的引文"})
        result = self.prepare(self.isolated_review(), statistics)
        self.assertEqual(result["status"], "partial")
        self.assertIn("S999", result["validation"]["statistical_quote_failures"])

    def test_figure_quote_and_finding_reference_are_verified(self):
        review = self.isolated_review()
        review["findings"][3]["figure_comparison_ids"] = ["FIG1-C1"]
        figure = load_json(EXAMPLES / "synthetic-output" / "figure_comparison.json")
        figure["comparisons"][0]["source_quote"] = "不存在的图文引文"
        result = self.prepare(review, load_json(EXAMPLES / "statistics.json"), figure)
        self.assertEqual(result["status"], "partial")
        self.assertIn("FIG1-C1", result["validation"]["figure_quote_failures"])
        self.assertIn("F004->FIG1-C1", result["validation"]["invalid_figure_references"])

    def test_valid_figure_reference_is_preserved(self):
        review = self.isolated_review()
        review["findings"][3]["figure_comparison_ids"] = ["FIG1-C1"]
        figure = load_json(EXAMPLES / "synthetic-output" / "figure_comparison.json")
        result = self.prepare(review, load_json(EXAMPLES / "statistics.json"), figure)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["validation"]["invalid_figure_references"], [])
        self.assertEqual(result["figure_audit"]["comparisons"][0]["evidence_anchor"]["status"], "verified")
        self.assertEqual(result["findings"][3]["status"], "confirmed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
