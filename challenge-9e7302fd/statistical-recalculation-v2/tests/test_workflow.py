#!/usr/bin/env python3
"""Synthetic regression tests; no official case data or expected findings are used."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "scripts" / "audit_workflow.py"
FIGURE = ROOT / "scripts" / "figure_audit.py"
EXAMPLES = ROOT / "examples"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def synthetic_review():
    return load_json(EXAMPLES / "review.json")


def run_command(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, *map(str, args)], check=True,
                          capture_output=True, text=True, env=env)


def initialize(input_dir, work_dir, out_dir):
    run_command(INIT, "init", "--input-dir", input_dir,
                "--work-dir", work_dir, "--out-dir", out_dir)


def finalize(work_dir, out_dir, review, figure_comparison=None):
    args = [INIT, "finalize", "--work-dir", work_dir, "--out-dir", out_dir,
            "--review", review, "--statistics", EXAMPLES / "statistics.json"]
    if figure_comparison is not None:
        args += ["--figure-comparison", figure_comparison]
    run_command(*args)
    return load_json(Path(out_dir) / "result.json")


class WorkflowRegressionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="statistical-review-regression-")
        self.base = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, name, review, with_figure=False):
        run = self.base / name
        work, output = run / "work", run / "output"
        initialize(EXAMPLES / "synthetic-input", work, output)
        review_path = run / "review.json"
        review_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
        comparison = None
        if with_figure:
            run_command(FIGURE, "--spec", EXAMPLES / "figure_spec.json",
                        "--out-dir", work / "figure")
            comparison = work / "figure" / "comparison.json"
        result = finalize(work, output, review_path, comparison)
        return run, result

    def test_pending_finding_forces_partial(self):
        review = synthetic_review()
        review["findings"][1]["status"] = "pending_review"
        review["coverage"]["academic_norms"] = {"status": "checked_clean", "notes": "合成回归隔离 pending 状态门控。"}
        _, result = self.prepare("pending", review)
        self.assertEqual(result["status"], "partial")
        self.assertIn("F002", result["validation"]["pending_findings"])

    def test_missing_task_requirements_force_partial(self):
        review = synthetic_review()
        del review["task_requirements"]
        review["coverage"]["academic_norms"] = {"status": "checked_clean", "notes": "合成回归隔离任务要求门控。"}
        _, result = self.prepare("missing-requirements", review)
        self.assertEqual(result["status"], "partial")
        self.assertIn("task_requirements", result["validation"]["task_requirement_gaps"])

    def test_task_requirement_quote_must_anchor(self):
        review = synthetic_review()
        review["task_requirements"][0]["task_quote"] = "这句不存在于合成任务中"
        review["coverage"]["academic_norms"] = {"status": "checked_clean", "notes": "合成回归隔离任务引文门控。"}
        _, result = self.prepare("bad-requirement-quote", review)
        self.assertEqual(result["status"], "partial")
        self.assertIn("R001:task_quote", result["validation"]["task_requirement_gaps"])
        self.assertEqual(result["task_requirements"][0]["evidence_anchor"]["status"], "not_verified")

    def test_outputs_are_byte_identical_across_run_directories(self):
        review = synthetic_review()
        run_a, _ = self.prepare("repeat-a", review, with_figure=True)
        run_b, _ = self.prepare("repeat-b", review, with_figure=True)
        for relative in ("output/result.json", "output/review_report.md", "work/figure/comparison.json", "work/figure/reconstruction.png"):
            self.assertEqual((run_a / relative).read_bytes(), (run_b / relative).read_bytes(), relative)
        comparison = load_json(run_a / "work" / "figure" / "comparison.json")
        self.assertEqual(comparison["reconstruction"], "reconstruction.png")

    def test_invalid_utf8_is_recorded_as_extract_error(self):
        source = self.base / "invalid-input"
        shutil.copytree(EXAMPLES / "synthetic-input", source)
        (source / "manuscript.md").write_bytes(b"valid prefix\n\xff\xfeinvalid utf8")
        work, output = self.base / "invalid-work", self.base / "invalid-output"
        initialize(source, work, output)
        inventory = load_json(work / "inventory.json")
        manuscript = next(x for x in inventory["files"] if x["file"] == "manuscript.md")
        self.assertEqual(manuscript["extract_status"], "extract_error")
        fallback = load_json(output / "result.json")
        self.assertEqual(fallback["status"], "partial")
        self.assertTrue(any("manuscript.md" in x for x in fallback["uncertainty"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
