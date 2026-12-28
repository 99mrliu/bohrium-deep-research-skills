import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "coverage_report.py"
spec = importlib.util.spec_from_file_location("coverage_report", SCRIPT)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "input"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def run_cli(self, case=None, annotations=None):
        self.put("case.json", case or {"case_id": "synthetic", "required_sources": ["crossref", "europepmc", "publisher"], "output_contract": ["records", "coverage", "qc", "report", "report_html", "provenance", "status"]})
        if annotations is not None:
            path = self.base / "work" / "annotations.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(annotations), encoding="utf-8")
        cp = subprocess.run([sys.executable, "-B", str(SCRIPT), "--input", str(self.root / "case.json"), "--work", str(self.base / "work"), "--output", str(self.base / "output")], capture_output=True, text=True)
        result = json.loads((self.base / "output" / "result.json").read_text())
        return cp, result

    def fixture(self, title="Synthetic Evidence"):
        self.put("crossref.json", {"message": {"items": [{"DOI": "10.5555/report", "title": title}]}})
        self.put("merged.json", {"records": [{"record_id": "R1", "title": title, "doi": "10.5555/report", "sources": ["crossref", "europepmc", "publisher"], "provenance": [{"source": "crossref", "path": "crossref.json", "pointer": "/message/items/0", "sha256": engine.file_hash(self.root / "crossref.json")}]}]})
        self.put("query_ledger.json", {"queries": [{"query_id": "Q1", "database": source, "status": "ok"} for source in ("crossref", "europepmc", "publisher")]})

    def test_complete_report_and_verified_pointer(self):
        self.fixture()
        cp, result = self.run_cli(annotations={"annotations": [{"evidence_id": "R1", "decision": "include", "screening_reason": "Synthetic inclusion reason", "relevance_reason": "Synthetic relevance reason"}]})
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["provenance"][0]["status"], "verified")
        self.assertEqual(result["records"][0]["decision"], "include")
        self.assertIn("Synthetic inclusion reason", result["report"])
        self.assertIn('id="E', result["report_html"])

    def test_hash_mismatch_is_partial(self):
        self.fixture()
        data = json.loads((self.root / "merged.json").read_text())
        data["records"][0]["provenance"][0]["sha256"] = "0" * 64
        self.put("merged.json", data)
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any(e["type"] == "provenance_failure" for e in result["qc"]["errors"]))

    def test_pointer_content_disagreement_is_error(self):
        self.fixture()
        data = json.loads((self.root / "merged.json").read_text())
        data["records"][0]["title"] = "Different Synthetic Title"
        self.put("merged.json", data)
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("title disagrees", result["qc"]["errors"][0]["detail"])

    def test_missing_query_ledger_is_explicit(self):
        self.fixture()
        (self.root / "query_ledger.json").unlink()
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertTrue(any("No query ledger" in x for x in result["uncertainty"]))

    def test_missing_database_in_query_ledger_is_reported(self):
        self.fixture()
        self.put("query_ledger.json", {"queries": [{"query_id": "Q1", "database": "crossref", "status": "ok"}]})
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["coverage"]["missing_query_sources"], ["europepmc", "publisher"])

    def test_scalar_expected_value_is_checked(self):
        self.fixture()
        data = json.loads((self.root / "merged.json").read_text())
        data["records"][0]["provenance"][0]["pointer"] = "/message/items/0/DOI"
        data["records"][0]["provenance"][0]["expected_value"] = "10.5555/wrong"
        self.put("merged.json", data)
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertIn("expected_value", result["qc"]["errors"][0]["detail"])

    def test_expected_value_requires_same_json_type(self):
        self.fixture()
        self.put("crossref.json", {"message": {"items": [{"DOI": "10.5555/report", "title": "Synthetic Evidence", "flag": True}]}})
        data = json.loads((self.root / "merged.json").read_text())
        data["records"][0]["provenance"][0]["pointer"] = "/message/items/0/flag"
        data["records"][0]["provenance"][0]["expected_value"] = 1
        data["records"][0]["provenance"][0]["sha256"] = engine.file_hash(self.root / "crossref.json")
        self.put("merged.json", data)
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["provenance"][0]["status"], "failed")
        self.assertIn("expected_value", result["provenance"][0]["detail"])

    def test_duplicate_record_key_and_evidence_id_are_qc_errors(self):
        self.fixture()
        data = json.loads((self.root / "merged.json").read_text())
        data["records"].append(dict(data["records"][0]))
        self.put("merged.json", data)
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertTrue(any(e["type"] == "duplicate_record_key" for e in result["qc"]["errors"]))
        self.assertTrue(any(e["type"] == "duplicate_evidence_id" for e in result["qc"]["errors"]))

    def test_failed_query_does_not_count_as_coverage(self):
        self.fixture()
        self.put("query_ledger.json", {"queries": [{"query_id": "Q1", "database": "crossref", "status": "ok"}, {"query_id": "Q2", "database": "europepmc", "status": "timeout"}, {"query_id": "Q3", "database": "publisher", "status": "quota_exhausted"}]})
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["coverage"]["query_sources"], ["crossref"])
        self.assertEqual(len([e for e in result["qc"]["errors"] if e["type"] == "query_failure"]), 2)

    def test_unknown_contract_semantics_stay_unknown(self):
        self.fixture()
        cp, result = self.run_cli(case={"case_id": "x", "output_contract": ["records", "invented_metric"]})
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["output_contract"]["invented_metric"]["status"], "unknown")

    def test_missing_screening_reason_blocks_include(self):
        self.fixture()
        cp, result = self.run_cli(annotations={"annotations": [{"record_key": "R1", "decision": "include"}]})
        self.assertEqual(cp.returncode, 2)
        self.assertTrue(any(e["type"] == "missing_screening_reason" for e in result["qc"]["errors"]))

    def test_annotation_must_match_exactly_one_card(self):
        self.fixture()
        cp, result = self.run_cli(annotations={"annotations": [{"record_key": "missing", "decision": "include", "screening_reason": "x"}]})
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["qc"]["errors"][0]["matches"], 0)

    def test_stable_id_survives_reordering(self):
        self.fixture()
        cp, _ = self.run_cli()
        first = json.loads((self.base / "output" / "records.json").read_text())[0]["evidence_id"]
        data = json.loads((self.root / "merged.json").read_text())
        data["records"].insert(0, {"record_id": "R0", "title": "Second", "doi": "10.5555/two", "sources": ["crossref"]})
        self.put("merged.json", data)
        cp, _ = self.run_cli()
        records = json.loads((self.base / "output" / "records.json").read_text())
        self.assertEqual(next(r for r in records if r["record_key"] == "R1")["evidence_id"], first)

    def test_html_escaping_and_empty_title(self):
        self.fixture("<script>alert(1)</script>")
        cp, result = self.run_cli()
        self.assertNotIn("<script>", result["report_html"])
        self.assertIn("&lt;script&gt;", result["report_html"])

    def test_deterministic_repeat(self):
        self.fixture()
        cp, _ = self.run_cli()
        before = {p.name: p.read_bytes() for p in (self.base / "output").iterdir()}
        cp, _ = self.run_cli()
        self.assertEqual(before, {p.name: p.read_bytes() for p in (self.base / "output").iterdir()})

    def test_pointer_and_escape_helpers(self):
        self.assertEqual(engine.pointer({"a/b": {"~": 3}}, "/a~1b/~0"), 3)
        self.assertEqual(engine.pointer({"items": ["first", "second"]}, "/items/1"), "second")
        for path in ("/items/00", "/items/-1"):
            with self.assertRaises(KeyError):
                engine.pointer({"items": ["first", "second"]}, path)
        with self.assertRaises(KeyError):
            engine.pointer({"a~2b": 1}, "/a~2b")
        with self.assertRaises(KeyError):
            engine.safe_relative(self.root, "../outside.json")


if __name__ == "__main__":
    unittest.main()
