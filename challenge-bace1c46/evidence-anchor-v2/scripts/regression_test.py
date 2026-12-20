#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic regression tests for evidence-anchor; no network or official cases."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
INDEX = BUNDLE / "scripts" / "index_sources.py"
FINALIZE = BUNDLE / "scripts" / "finalize_appraisal.py"
EXAMPLES = BUNDLE / "examples"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class EvidenceAnchorRegression(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="evidence-anchor-regression-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self, name):
        case_root = self.root / name
        input_dir = case_root / "input"
        work = case_root / "work"
        output = case_root / "output"
        shutil.copytree(EXAMPLES / "input", input_dir)
        work.mkdir(parents=True)
        output.mkdir()
        appraisal = read_json(EXAMPLES / "appraisal.json")
        return input_dir, work, output, appraisal

    def run_index(self, input_dir, work, output):
        proc = subprocess.run(
            [sys.executable, str(INDEX), "--input-dir", str(input_dir),
             "--case", str(input_dir / "case.json"), "--workdir", str(work),
             "--output-dir", str(output)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return read_json(work / "evidence_index.json")

    def run_finalize(self, input_dir, work, output, appraisal):
        appraisal_path = work / "appraisal.json"
        write_json(appraisal_path, appraisal)
        proc = subprocess.run(
            [sys.executable, str(FINALIZE), "--case", str(input_dir / "case.json"),
             "--index", str(work / "evidence_index.json"),
             "--appraisal", str(appraisal_path), "--workdir", str(work),
             "--output-dir", str(output)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return read_json(output / "result.json")

    def test_offline_search_ledger_deduplicates_and_preserves_provenance(self):
        input_dir, work, output, _ = self.fixture("ledger")
        (input_dir / "search_snapshot.json").unlink()
        snapshot = {
            "query": "synthetic placebo training randomized",
            "message": {"items": [{
                "title": ["Synthetic Study A"], "DOI": "10.5555/A",
                "published": {"date-parts": [[2024]]},
                "container-title": ["Journal One"],
                "author": [{"given": "A.", "family": "Example"}],
            }]},
            "resultList": {"result": [
                {"id": "P1", "pmid": "P1", "title": "Synthetic Study A",
                 "doi": "10.5555/a", "journalTitle": "Journal 1", "pubYear": "2024"},
                {"id": "P2", "pmid": "P2", "title": "Synthetic Study B",
                 "doi": "10.5555/b", "pubYear": "2025", "import_status": "new"},
            ]},
            "referenceGraph": {"edges": [{"source": "P1", "target": "P2"}]},
            "incrementalImport": {"P2": {"import_status": "new"}},
        }
        write_json(input_dir / "actual_responses.json", snapshot)
        index = self.run_index(input_dir, work, output)
        ledger = index["search_ledger"]
        self.assertEqual(len(ledger["candidates"]), 2)
        candidate_a = next(c for c in ledger["candidates"] if c["doi"] == "10.5555/a")
        self.assertEqual(len(candidate_a["source_records"]), 2)
        self.assertTrue(all("json_path" in s for s in candidate_a["source_records"]))
        self.assertIn("journal", candidate_a["metadata_conflicts"])
        self.assertEqual(len(ledger["reference_edges"]), 1)
        self.assertGreaterEqual(len(ledger["import_states"]), 1)
        self.assertEqual(ledger["queries"][0]["query"], snapshot["query"])
        self.assertEqual(ledger["queries"][0]["json_path"], "#/query")

        appraisal = read_json(EXAMPLES / "appraisal.json")
        appraisal["candidates"] = [
            {"candidate_id": c["candidate_id"], "relevance": "合成问题直接匹配",
             "decision": "included" if c["candidate_id"] == "cand01" else "excluded",
             "exclusion_reason": None if c["candidate_id"] == "cand01" else "合成负例：超出范围"}
            for c in ledger["candidates"]
        ]
        result = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["main_results"]["candidates"]), 2)
        self.assertEqual(result["main_results"]["candidates"][0]["relevance"], "合成问题直接匹配")

        appraisal["candidates"] = appraisal["candidates"][:1]
        incomplete = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(incomplete["status"], "partial")
        self.assertTrue(any("not screened" in e for e in incomplete["main_results"]["validation"]["errors"]))

    def test_noncontiguous_passage_splice_is_rejected(self):
        input_dir, work, output, appraisal = self.fixture("splice")
        self.run_index(input_dir, work, output)
        appraisal["appraisals"][0]["items"][0]["evidence"] = [{
            "passage_ids": ["src01:p001:l0004", "src01:p001:l0006"],
            "quote": "We used a randomized, parallel-group design with a waiting-list comparison. "
                     "The primary outcome was a ten-point self-report score measured at four weeks.",
        }]
        result = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("contiguous" in e for e in result["main_results"]["validation"]["errors"]))

    def test_indexed_document_without_appraisal_is_rejected(self):
        input_dir, work, output, appraisal = self.fixture("coverage")
        (input_dir / "paper2.txt").write_text(
            "Methods\nA second wholly synthetic study with no appraisal supplied.\n", encoding="utf-8")
        self.run_index(input_dir, work, output)
        result = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("not appraised" in e for e in result["main_results"]["validation"]["errors"]))
        self.assertIn("src02", result["main_results"]["coverage"])

    def test_candidate_fields_and_search_trace_are_enforced(self):
        input_dir, work, output, appraisal = self.fixture("screening")
        self.run_index(input_dir, work, output)
        del appraisal["candidates"][0]["relevance"]
        appraisal["search_trace"] = {}
        result = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(result["status"], "partial")
        errors = result["main_results"]["validation"]["errors"]
        self.assertTrue(any("relevance" in e for e in errors))
        self.assertTrue(any("search_trace" in e for e in errors))

    def test_report_contains_quotes_screening_queries_and_omissions(self):
        input_dir, work, output, appraisal = self.fixture("report")
        self.run_index(input_dir, work, output)
        result = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(result["status"], "success")
        report = (output / "quality_report.md").read_text(encoding="utf-8")
        self.assertIn("We used a randomized, parallel-group design", report)
        self.assertIn("A Synthetic Parallel-Group Study", report)
        self.assertIn("synthetic placebo training randomized", report)
        self.assertIn("未提供其他数据库或引用图", report)

    def test_repeated_finalization_is_byte_deterministic(self):
        input_dir, work, output, appraisal = self.fixture("determinism")
        self.run_index(input_dir, work, output)
        first = self.run_finalize(input_dir, work, output, appraisal)
        result_before = (output / "result.json").read_bytes()
        report_before = (output / "quality_report.md").read_bytes()
        second = self.run_finalize(input_dir, work, output, appraisal)
        self.assertEqual(first, second)
        self.assertEqual(result_before, (output / "result.json").read_bytes())
        self.assertEqual(report_before, (output / "quality_report.md").read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
