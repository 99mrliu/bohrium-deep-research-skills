#!/usr/bin/env python3
"""Negative and contract tests for synthesis-renderer; no third-party packages."""
from __future__ import annotations

import copy
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent
EXAMPLES = SKILL / "examples"
RENDERER = SKILL / "scripts" / "render_synthesis.py"
EXPECTED_OUTPUTS = {
    "comparison.html",
    "comparison-matrix.md",
    "review-queue.md",
    "evidence-index.json",
    "result.json",
}


class RendererTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.case = json.loads((EXAMPLES / "case.json").read_text(encoding="utf-8"))
        self.workorder = json.loads((EXAMPLES / "comparison-workorder.json").read_text(encoding="utf-8"))
        self.synthesis = json.loads((EXAMPLES / "synthesis.json").read_text(encoding="utf-8"))
        (self.root / "case.json").write_text(json.dumps(self.case, ensure_ascii=False), encoding="utf-8")
        (self.root / "workorder.json").write_text(json.dumps(self.workorder, ensure_ascii=False), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def render(self, synthesis=None, raw_synthesis=None, case=None):
        if case is not None:
            (self.root / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        if raw_synthesis is not None:
            (self.root / "synthesis.json").write_text(raw_synthesis, encoding="utf-8")
        else:
            record = copy.deepcopy(self.synthesis if synthesis is None else synthesis)
            (self.root / "synthesis.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        output = self.root / "output"
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                str(RENDERER),
                "--case",
                str(self.root / "case.json"),
                "--workorder",
                str(self.root / "workorder.json"),
                "--synthesis",
                str(self.root / "synthesis.json"),
                "--output-dir",
                str(output),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(EXPECTED_OUTPUTS, {path.name for path in output.iterdir()}, completed.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        return completed, output, result

    def test_valid_example_preserves_exact_contract(self):
        completed, output, result = self.render()
        self.assertEqual(0, completed.returncode, completed.stderr + completed.stdout)
        self.assertEqual("success", result["status"])
        self.assertEqual("synthetic-renderer-demo-001", result["case_id"])
        self.assertEqual({"case_id", *self.case["output_contract"].keys()}, set(result))
        self.assertEqual(1, len(result["conflicts"]))
        self.assertEqual(3, len(result["comparability"]))
        html = (output / "comparison.html").read_text(encoding="utf-8")
        self.assertIn("全量", html)
        self.assertIn("冲突", html)
        self.assertIn("待复核", html)
        self.assertNotIn("https://", html)
        self.assertIn("noscript", html)
        ids = re.findall(r'\bid="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)), "HTML evidence anchors must be unique")
        self.assertIn('href="#E0001"', html)
        self.assertIn('id="E0001"', html)

    def test_wrong_source_is_partial_and_nonzero(self):
        bad = copy.deepcopy(self.synthesis)
        bad["documents"][0]["fields"]["research_object"][0]["source_document_id"] = "DOC-B"
        completed, output, result = self.render(bad)
        self.assertNotEqual(0, completed.returncode)
        self.assertEqual("partial", result["status"])
        self.assertTrue(any("错来源" in item for item in result["uncertainty"]))
        self.assertIn("错来源", (output / "comparison.html").read_text(encoding="utf-8"))

    def test_illegal_relationship_is_partial_and_nonzero(self):
        bad = copy.deepcopy(self.synthesis)
        bad["relations"][0]["relationship"] = "same_answer"
        completed, output, result = self.render(bad)
        self.assertNotEqual(0, completed.returncode)
        self.assertEqual("partial", result["status"])
        self.assertIn("非法结论关系", (output / "review-queue.md").read_text(encoding="utf-8"))

    def test_html_injection_is_escaped_in_html_and_markdown(self):
        hostile = copy.deepcopy(self.synthesis)
        payload = '<img src=x onerror=alert(1)><script>alert("owned")</script>'
        hostile["documents"][0]["fields"]["conclusions"][0]["value"] = payload
        completed, output, result = self.render(hostile)
        self.assertEqual(0, completed.returncode, completed.stderr)
        rendered = (output / "comparison.html").read_text(encoding="utf-8")
        self.assertNotIn(payload, rendered)
        self.assertNotIn('<img src=x onerror=alert(1)>', rendered)
        self.assertNotIn('<script>alert("owned")</script>', rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertIn("&lt;img", rendered)
        markdown = (output / "comparison-matrix.md").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", markdown)
        self.assertNotIn(payload, markdown)

    def test_all_noncomparable_is_still_success(self):
        valid = copy.deepcopy(self.synthesis)
        for comparison in valid["comparability"]:
            comparison["overall"] = "noncomparable"
        for relation in valid["relations"]:
            relation["relationship"] = "noncomparable"
        completed, output, result = self.render(valid)
        self.assertEqual(0, completed.returncode, completed.stderr + completed.stdout)
        self.assertEqual("success", result["status"])
        self.assertEqual([], result["conflicts"])

    def test_unknown_contract_fields_blank_with_uncertainty_and_partial(self):
        case = copy.deepcopy(self.case)
        case["output_contract"]["future_object"] = {"type": "object"}
        case["output_contract"]["future_count"] = {"type": "number"}
        case["output_contract"]["future_flag"] = {"type": "boolean"}
        completed, output, result = self.render(case=case)
        self.assertEqual(2, completed.returncode)
        self.assertEqual("partial", result["status"])
        self.assertEqual({}, result["future_object"])
        self.assertIsNone(result["future_count"])
        self.assertIs(False, result["future_flag"])
        self.assertTrue(any("future_object" in item for item in result["uncertainty"]))
        self.assertEqual({"case_id", *case["output_contract"].keys()}, set(result))

    def test_missing_declared_paper_is_partial(self):
        bad = copy.deepcopy(self.synthesis)
        bad["documents"] = bad["documents"][:2]
        completed, output, result = self.render(bad)
        self.assertEqual(2, completed.returncode)
        self.assertEqual("partial", result["status"])
        self.assertTrue(any("DOC-C" in item for item in result["uncertainty"]))

    def test_malformed_json_writes_partial_and_nonzero(self):
        completed, output, result = self.render(raw_synthesis='{"case_id": broken')
        self.assertEqual(2, completed.returncode)
        self.assertEqual("partial", result["status"])
        self.assertTrue(result["uncertainty"])
        self.assertIn("部分", (output / "comparison.html").read_text(encoding="utf-8"))

    def test_internal_failure_preserves_actual_contract_and_returns_three(self):
        case = copy.deepcopy(self.case)
        case["output_contract"]["future_object"] = {"type": "object"}
        (self.root / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        (self.root / "synthesis.json").write_text(json.dumps(self.synthesis, ensure_ascii=False), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("renderer_under_test", RENDERER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        args = argparse.Namespace(
            case=str(self.root / "case.json"),
            workorder=str(self.root / "workorder.json"),
            synthesis=str(self.root / "synthesis.json"),
            output_dir=str(self.root / "emergency-output"),
        )
        with mock.patch.object(module, "render_html", side_effect=RuntimeError("injected failure")):
            return_code = module.run(args)
        self.assertEqual(3, return_code)
        result = json.loads((self.root / "emergency-output" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual("partial", result["status"])
        self.assertEqual({}, result["future_object"])
        self.assertEqual({"case_id", *case["output_contract"].keys()}, set(result))
        self.assertTrue(any("injected failure" in item for item in result["uncertainty"]))

    def test_json_schema_contract_and_aliases_are_preserved(self):
        case = copy.deepcopy(self.case)
        case["output_contract"] = {
            "type": "object",
            "required": ["case_id", "Run Status", "answer", "artifacts"],
            "properties": {
                "case_id": {"type": "string"},
                "Run Status": {"type": "string"},
                "answer": {"type": "string"},
                "artifacts": {"type": "array"},
            },
        }
        completed, output, result = self.render(case=case)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual({"case_id", "Run Status", "answer", "artifacts"}, set(result))
        self.assertEqual("success", result["Run Status"])
        self.assertEqual("comparison-matrix.md", result["answer"])
        self.assertEqual(5, len(result["artifacts"]))

    def test_missing_workorder_declarations_are_not_inferred_from_synthesis(self):
        (self.root / "workorder.json").write_text('{"documents": []}', encoding="utf-8")
        completed, output, result = self.render()
        self.assertEqual(2, completed.returncode)
        self.assertEqual("partial", result["status"])
        self.assertEqual([], result["sources"])
        self.assertTrue(any("工单未声明" in item for item in result["uncertainty"]))

    def test_every_example_quote_and_paragraph_exists_in_its_source(self):
        sources = {
            doc["document_id"]: (EXAMPLES / doc["path"]).read_text(encoding="utf-8")
            for doc in self.workorder["documents"]
        }

        def walk(value):
            if isinstance(value, dict):
                if {"quote", "source_document_id", "paragraph_id"}.issubset(value):
                    yield value
                for child in value.values():
                    yield from walk(child)
            elif isinstance(value, list):
                for child in value:
                    yield from walk(child)

        checked = 0
        for citation in walk(self.synthesis):
            source = sources[citation["source_document_id"]]
            self.assertIn(citation["quote"], source)
            self.assertIn(citation["paragraph_id"], source)
            checked += 1
        self.assertGreater(checked, 60)


if __name__ == "__main__":
    unittest.main()
