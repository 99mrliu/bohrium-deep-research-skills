#!/usr/bin/env python3
"""End-to-end and regression tests using only synthetic records."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import audit_case
import search_engine


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.input = self.root / "input"
        shutil.copytree(SKILL / "examples" / "synthetic", self.input)
        self.work = self.root / "work"
        self.output = self.root / "output"
        self.case = self.input / "case.json"
        self.record = self.work / "audit_record.json"

    def tearDown(self):
        self.temp.cleanup()

    def run_script(self, script, *args):
        return subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / script), *map(str, args)], capture_output=True, text=True)

    def prepare(self):
        result = self.run_script("audit_case.py", "init", "--case", self.case, "--input-root", self.input, "--work", self.work, "--output", self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_script("search_engine.py", "merge", "--spec", self.input / "query_spec.json", "--input-root", self.input, "--work", self.work, "--record", self.record)
        self.assertEqual(result.returncode, 0, result.stderr)
        additions = json.loads((self.input / "record_additions.json").read_text())
        record = json.loads(self.record.read_text())
        for key, value in additions.items():
            if key == "evidence":
                record[key].extend(copy.deepcopy(value))
            else:
                record[key] = copy.deepcopy(value)
        self.record.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")

    def finalize(self):
        return self.run_script("audit_case.py", "finalize", "--case", self.case, "--input-root", self.input, "--work", self.work, "--output", self.output)

    def test_end_to_end_and_backlinks(self):
        self.prepare()
        result = self.finalize()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads((self.output / "result.json").read_text())
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["synthetic_example"])
        self.assertEqual(len(payload["search_queries"]), 7)
        self.assertEqual(len(payload["candidates"]), 4)
        self.assertEqual({c["screening"]["decision"] for c in payload["candidates"]}, {"include", "exclude"})
        p1 = next(c for c in payload["candidates"] if c["document_id"] == "P1")
        self.assertEqual(len(p1["provenance"]), 2)
        self.assertIn("Q3", p1["matched_query_ids"])
        self.assertTrue(all(c["evidence_ids"] for c in payload["candidates"]))
        self.assertTrue(all(q["candidate_ids"] for q in payload["search_queries"] if q["outcome"] == "hits"))
        self.assertEqual(payload["patent_families"][0]["completeness"], "observed_only")
        self.assertTrue(all(s["status"] == "unknown" for s in payload["legal_status"]))
        self.assertEqual(payload["claim_versions"][0]["scope_relation"], "unknown")
        self.assertEqual(len(payload["coverage_matrix"]), 7)
        self.assertEqual(len(payload["dedup_report"]), 2)

    def test_deterministic_search_bytes(self):
        spec = search_engine.read_json(self.input / "query_spec.json")
        first = search_engine.execute(spec, self.input, self.work)
        second = search_engine.execute(spec, self.input, self.work)
        self.assertEqual(first, second)
        self.assertEqual(search_engine.VERSION, "1.1.0")

    def test_failure_reproduction_bad_span(self):
        self.prepare()
        record = json.loads(self.record.read_text())
        record["evidence"][0]["locator"]["char_start"] += 1
        self.record.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        result = self.finalize()
        self.assertEqual(result.returncode, 1)
        payload = json.loads((self.output / "result.json").read_text())
        self.assertEqual(payload["status"], "partial")
        self.assertTrue(any("字符区间不能复现引文" in item for item in payload["uncertainty"]))

    def test_failure_reproduction_query_evidence_backlink_not_bypassed(self):
        self.prepare()
        record = json.loads(self.record.read_text())
        query = next(q for q in record["queries"] if q["query_id"] == "Q1")
        removed = query["evidence_ids"].pop(0)
        self.assertTrue(any(e["evidence_id"] == removed for e in record["evidence"]))
        self.record.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        result = self.finalize()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads((self.output / "result.json").read_text())
        self.assertTrue(any("检索证据" in item and "未回链" in item for item in payload["uncertainty"]))

    def test_failure_reproduction_resolved_omission_needs_successful_followup(self):
        self.prepare()
        record = json.loads(self.record.read_text())
        query = next(q for q in record["queries"] if q["query_id"] == "Q6")
        query.update({"outcome": "not_run", "hit_count": 0, "candidate_ids": [], "evidence_ids": []})
        omission = next(o for o in record["omissions"] if o.get("omission_id") == "O-EMPTY-Q6")
        omission.update({"status": "resolved", "resolution": "声称由 Q6 关闭", "followup_query_ids": ["Q6"]})
        self.record.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        result = self.finalize()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads((self.output / "result.json").read_text())
        self.assertTrue(any("后续查询未成功" in item for item in payload["uncertainty"]))

    def test_merge_remaps_id_collisions_and_unions_coverage(self):
        self.prepare()
        record = json.loads(self.record.read_text())
        generated_eid = next(e["evidence_id"] for e in record["evidence"] if e.get("query_id") == "Q1")
        record["queries"].append({
            "query_id": "QEXT", "database": "SYNTHETIC-EXTERNAL", "exact_query": "external",
            "query_date": "2026-01-15", "outcome": "hits", "hit_count": 1,
            "candidate_ids": ["C001"], "evidence_ids": [generated_eid],
            "coverage_ids": ["COVEXT"], "access_class": "green",
        })
        external_evidence = copy.deepcopy(next(e for e in record["evidence"] if e["evidence_id"] == generated_eid))
        external_evidence.update({"query_id": "QEXT", "candidate_id": "C001", "field": "external"})
        record["candidates"].append({
            "candidate_id": "C001", "document_id": "EXT1", "document_kind": "paper",
            "title": "External synthetic paper", "identifiers": [], "metadata": {},
            "relevance": {"rationale": "外部合成候选"}, "screening": {"decision": "include", "reason": "合成纳入"},
            "evidence_ids": [generated_eid], "matched_query_ids": ["QEXT"], "provenance": [],
        })
        record["evidence"].append(external_evidence)
        record["coverage_requirements"].append({"coverage_id": "COVEXT", "requirement": "外部合成覆盖", "required": True})
        self.record.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        spec = search_engine.read_json(self.input / "query_spec.json")
        search = search_engine.execute(spec, self.input, self.work)
        merged = search_engine.merge_record(search, self.record)
        candidate_ids = [c["candidate_id"] for c in merged["candidates"]]
        evidence_ids = [e["evidence_id"] for e in merged["evidence"]]
        self.assertEqual(len(candidate_ids), len(set(candidate_ids)))
        self.assertEqual(len(evidence_ids), len(set(evidence_ids)))
        self.assertIn("COVEXT", {r["coverage_id"] for r in merged["coverage_requirements"]})
        for query in merged["queries"]:
            self.assertTrue(set(query.get("evidence_ids", [])).issubset(set(evidence_ids)))
            self.assertTrue(set(query.get("candidate_ids", [])).issubset(set(candidate_ids)))
        result = self.finalize()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_dedup_reports_metadata_conflicts(self):
        spec = {
            "records": [
                {"path": "materials/corpus.txt", "document_id": "D1", "document_kind": "paper", "title": "Same synthetic paper", "char_start": 0, "char_end": 20, "metadata": {"doi": "10.0000/same", "publication_year": 2024}},
                {"path": "materials/corpus.txt", "document_id": "D2", "document_kind": "paper", "title": "Same synthetic paper", "char_start": 20, "char_end": 40, "metadata": {"doi": "10.0000/same", "publication_year": 2025}},
            ],
            "queries": [{"query_id": "QD", "terms": ["synthetic"], "fields": ["all"]}],
        }
        search = search_engine.execute(spec, self.input, self.work)
        self.assertEqual(len(search["candidates"]), 1)
        conflicts = search["dedup_report"][0]["conflicts"]
        self.assertIn({"field": "metadata.publication_year", "values": [2024, 2025]}, conflicts)

    def test_red_record_is_rejected_before_search(self):
        spec = {
            "records": [{"path": "materials/corpus.txt", "document_id": "RED1", "document_kind": "paper", "title": "Restricted synthetic text", "char_start": 0, "char_end": 20, "access_class": "red"}],
            "queries": [{"query_id": "QR", "terms": ["synthetic"], "fields": ["all"]}],
        }
        with self.assertRaisesRegex(ValueError, "red"):
            search_engine.execute(spec, self.input, self.work)

    def test_duplicate_query_id_rejected(self):
        spec = json.loads((self.input / "query_spec.json").read_text())
        spec["queries"][1]["query_id"] = spec["queries"][0]["query_id"]
        path = self.root / "bad.json"
        path.write_text(json.dumps(spec))
        result = self.run_script("search_engine.py", "run", "--spec", path, "--input-root", self.input, "--work", self.work, "--output", self.root / "search.json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate query_id", result.stderr)

    def test_source_traversal_rejected(self):
        spec = {"records": [{"path": "../outside.txt", "document_id": "X"}]}
        with self.assertRaises(FileNotFoundError):
            search_engine.execute(spec, self.input, self.work)

    def test_number_regression(self):
        result = self.run_script("patent_number.py", "--self-test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS: 6", result.stdout)

    def test_work_extracted_source_and_pending_candidate(self):
        extracted = self.work / "extracted"
        extracted.mkdir(parents=True)
        (extracted / "page1.txt").write_text("SYNTHETIC PAGE\nPorous ceramic coating for heat transfer.\n", encoding="utf-8")
        spec = {"records": [{"path": "extracted/page1.txt", "document_id": "PAGE1", "document_kind": "patent", "title": "Synthetic page"}],
                "queries": [{"query_id": "QX", "terms": ["porous ceramic"], "fields": ["all"]}]}
        search = search_engine.execute(spec, self.input, self.work)
        self.assertEqual(search["evidence"][0]["source_base"], "work")
        result = self.run_script("audit_case.py", "init", "--case", self.case, "--input-root", self.input, "--work", self.work, "--output", self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        search_engine.merge_record(search, self.record)
        result = self.finalize()
        self.assertEqual(result.returncode, 1)
        payload = json.loads((self.output / "result.json").read_text())
        self.assertTrue(any("待定候选" in item for item in payload["uncertainty"]))
        self.assertFalse(any("来源" in item and ("未登记" in item or "不匹配" in item) for item in payload["uncertainty"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
