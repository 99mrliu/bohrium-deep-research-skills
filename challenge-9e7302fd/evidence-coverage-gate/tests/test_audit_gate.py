#!/usr/bin/env python3
"""Standard-library regression tests for audit_gate.py."""

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "audit_gate.py"
EXAMPLE = SKILL_DIR / "examples" / "synthetic_minimal"
SPEC = importlib.util.spec_from_file_location("evidence_coverage_audit_gate", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def cli(*arguments):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *[str(item) for item in arguments]],
        text=True, encoding="utf-8", capture_output=True, env=env, check=False,
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class AuditGateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.work = self.root / "work"
        self.output = self.root / "output"

    def tearDown(self):
        self.temporary.cleanup()

    def init_example(self):
        completed = cli("init", "--input-dir", EXAMPLE / "input", "--work-dir", self.work,
                        "--output-dir", self.output)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def copy_valid_review(self):
        self.init_example()
        (self.work / "plan.json").write_text((EXAMPLE / "agent" / "plan.json").read_text(encoding="utf-8"), encoding="utf-8")
        (self.work / "review.json").write_text((EXAMPLE / "agent" / "review.json").read_text(encoding="utf-8"), encoding="utf-8")

    def test_output_contract_list_and_dict_forms(self):
        listed = MODULE.normalize_contract(["summary", {"name": "custom", "type": "array"}, "case_id"])
        self.assertEqual([item["name"] for item in listed], ["summary", "custom"])
        self.assertEqual(listed[1]["fallback"], [])
        direct = MODULE.normalize_contract({"status": "string", "findings": "array"})
        self.assertEqual([item["name"] for item in direct], ["status", "findings"])
        schema = MODULE.normalize_contract({
            "type": "object",
            "properties": {"summary": {"type": "string"}, "requirements": {"type": "array"}},
            "required": ["summary", "requirements"],
        })
        self.assertEqual([item["name"] for item in schema], ["summary", "requirements"])
        wrapped = MODULE.normalize_contract({"fields": ["summary", "findings"]})
        self.assertEqual([item["name"] for item in wrapped], ["summary", "findings"])
        required_only = MODULE.normalize_contract({"type": "object", "required": ["summary", "findings"]})
        self.assertEqual([item["name"] for item in required_only], ["summary", "findings"])
        aliases = MODULE.normalize_contract([{"field": "summary", "type": "string"}, {"key": "extra", "type": "object"}])
        self.assertEqual([item["name"] for item in aliases], ["summary", "extra"])

    def test_synthetic_end_to_end_is_honest_partial(self):
        self.copy_valid_review()
        rendered = cli("render-report", "--work-dir", self.work)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        finalized = cli("finalize", "--work-dir", self.work, "--output-dir", self.output)
        self.assertEqual(finalized.returncode, 0, finalized.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "SYNTH-ECG-001")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["severity_gate"], "major_revision")
        self.assertEqual(len(result["requirements"]), 7)
        self.assertEqual(len(result["findings"]), 6)
        self.assertEqual(result["requirements"][0]["check_status"], "checked_clean")
        self.assertEqual(result["requirements"][1]["check_status"], "partial")
        self.assertFalse(result["audit_metadata"]["statistics_recalculated"])
        report = (self.output / "review_report.md").read_text(encoding="utf-8")
        self.assertNotIn(MODULE.FALLBACK_MARKER, report)
        for requirement in result["requirements"]:
            self.assertIn(requirement["requirement_id"], report)
        for finding in result["findings"]:
            self.assertIn(finding["finding_id"], report)
        resumed = cli("resume", "--work-dir", self.work)
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertEqual(json.loads(resumed.stdout)["next_action"], "done")

    def test_missing_review_preserves_exact_fallback(self):
        self.init_example()
        result_before = digest(self.output / "result.json")
        report_before = digest(self.output / "review_report.md")
        finalized = cli("finalize", "--work-dir", self.work, "--output-dir", self.output)
        self.assertNotEqual(finalized.returncode, 0)
        self.assertEqual(digest(self.output / "result.json"), result_before)
        self.assertEqual(digest(self.output / "review_report.md"), report_before)
        self.assertIn(MODULE.FALLBACK_MARKER, (self.output / "review_report.md").read_text(encoding="utf-8"))
        self.assertTrue((self.work / "finalize_errors.json").exists())
        checkpoint = json.loads((self.work / "checkpoint.json").read_text(encoding="utf-8"))
        self.assertEqual(checkpoint["stage"], "finalize")
        self.assertEqual(checkpoint["status"], "failed")

    def test_duplicate_dangling_and_unsupported_clean_are_rejected(self):
        self.copy_valid_review()
        plan, review, errors = MODULE.validate_work(self.work)
        self.assertEqual(errors, [])

        duplicate = copy.deepcopy(review)
        duplicate["findings"].append(copy.deepcopy(duplicate["findings"][0]))
        duplicate["requirements"][1]["finding_ids"].append("F-001")
        # Replace the on-disk review so validate_work checks the intended object.
        (self.work / "review.json").write_text(json.dumps(duplicate, ensure_ascii=False), encoding="utf-8")
        _, _, duplicate_errors = MODULE.validate_work(self.work)
        self.assertTrue(any("重复 finding_id: F-001" in item for item in duplicate_errors))

        dangling = copy.deepcopy(review)
        dangling["requirements"][0]["finding_ids"] = ["F-NOT-FOUND"]
        (self.work / "review.json").write_text(json.dumps(dangling, ensure_ascii=False), encoding="utf-8")
        _, _, dangling_errors = MODULE.validate_work(self.work)
        self.assertTrue(any("F-NOT-FOUND" in item and "悬挂" in item for item in dangling_errors))

        unsupported = copy.deepcopy(review)
        unsupported["requirements"][0]["evidence"] = []
        (self.work / "review.json").write_text(json.dumps(unsupported, ensure_ascii=False), encoding="utf-8")
        _, _, clean_errors = MODULE.validate_work(self.work)
        self.assertTrue(any("R-001 必须是非空 evidence" in item for item in clean_errors))

    def test_unknown_custom_contract_field_must_be_explicit(self):
        self.copy_valid_review()
        case = json.loads((EXAMPLE / "input" / "case.json").read_text(encoding="utf-8"))
        case["output_contract"]["custom_recommendation"] = "string"
        custom_input = self.root / "custom_input"
        custom_input.mkdir()
        (custom_input / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        for name in ("task.md", "manuscript.md"):
            (custom_input / name).write_text((EXAMPLE / "input" / name).read_text(encoding="utf-8"), encoding="utf-8")
        completed = cli("init", "--input-dir", custom_input, "--work-dir", self.work, "--output-dir", self.output)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        plan = json.loads((EXAMPLE / "agent" / "plan.json").read_text(encoding="utf-8"))
        plan["output_contract"] = case["output_contract"]
        (self.work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        (self.work / "review.json").write_text((EXAMPLE / "agent" / "review.json").read_text(encoding="utf-8"), encoding="utf-8")
        _, _, errors = MODULE.validate_work(self.work)
        self.assertTrue(any("custom_recommendation" in item for item in errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
