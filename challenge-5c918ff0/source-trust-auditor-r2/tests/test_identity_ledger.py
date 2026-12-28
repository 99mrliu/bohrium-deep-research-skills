import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "identity_ledger.py"
spec = importlib.util.spec_from_file_location("identity_ledger", SCRIPT)
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, value):
        path = self.root / "input" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def run_cli(self, case=None, extra=None):
        self.put("case.json", case or {"case_id": "synthetic", "required_sources": ["crossref", "europepmc"], "output_contract": ["records", "coverage", "query_ledger", "status"]})
        for rel, value in (extra or {}).items():
            self.put(rel, value)
        cp = subprocess.run([sys.executable, "-B", str(SCRIPT), "--input", str(self.root / "input"), "--work", str(self.root / "work"), "--output", str(self.root / "output")], capture_output=True, text=True)
        result = json.loads((self.root / "output" / "result.json").read_text())
        return cp, result

    def test_identifiers_and_authors(self):
        self.assertEqual(ledger.doi(" HTTPS://DOI.ORG/10.1234/ABC "), "10.1234/abc")
        self.assertEqual(ledger.pmid("PMID: 123"), "123")
        self.assertEqual(ledger.pmcid("pmc123"), "PMC123")
        self.assertEqual(ledger.authors([{"given": "Ada", "family": "Lovelace"}])[0]["name"], "ada lovelace")
        self.assertIsNone(ledger.author_score([], []))

    def test_complete_exact_merge_and_contract(self):
        cp, result = self.run_cli(extra={
            "crossref.json": {"message": {"items": [{"DOI": "10.5555/a", "title": "Synthetic Study", "author": [{"given": "Ada", "family": "Lovelace"}], "published": {"date-parts": [[2024]]}}]}},
            "europepmc.json": {"resultList": {"result": [{"id": "123", "doi": "10.5555/a", "title": "Synthetic Study", "authorString": "Ada Lovelace", "pubYear": "2024"}]}},
        })
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["fields"]["doi"], "10.5555/a")
        self.assertEqual(set(result["records"][0]["sources"]), {"crossref", "europepmc"})
        self.assertEqual(result["output_contract"]["coverage"]["status"], "resolved")
        self.assertEqual(result["query_ledger"][0]["queries"][0]["query_id"], "")

    def test_conflicting_identifiers_never_merge(self):
        a = ledger.record_fields({"title": "Same", "DOI": "10.5555/a"}, "x")
        b = ledger.record_fields({"title": "Same", "DOI": "10.5555/b"}, "y")
        pair = ledger.compare({"observation_id": "a", "fields": a, "ids": {k: a[k] for k in ledger.IDS}}, {"observation_id": "b", "fields": b, "ids": {k: b[k] for k in ledger.IDS}})
        self.assertEqual(pair["decision"], "conflict")

    def test_unrelated_different_dois_are_not_conflicts(self):
        a = ledger.record_fields({"title": "Synthetic Cells", "DOI": "10.5555/a"}, "x")
        b = ledger.record_fields({"title": "Unrelated Galaxies", "DOI": "10.5555/b"}, "y")
        pair = ledger.compare({"observation_id": "a", "fields": a, "ids": {k: a[k] for k in ledger.IDS}}, {"observation_id": "b", "fields": b, "ids": {k: b[k] for k in ledger.IDS}})
        self.assertEqual(pair["decision"], "separate")
        self.assertEqual(pair["conflicting_identifiers"], [])

    def test_fuzzy_requires_author_and_year(self):
        def obs(title, author, yr):
            f = ledger.record_fields({"title": title, "author": author, "published": {"date-parts": [[yr]]}}, "x")
            return {"observation_id": title, "fields": f, "ids": {k: f[k] for k in ledger.IDS}}
        self.assertEqual(ledger.compare(obs("Synthetic study of cells", [{"given": "Ada", "family": "Lovelace"}], 2024), obs("Synthetic study of cell", [{"given": "A", "family": "Lovelace"}], 2024))["decision"], "merge")
        self.assertNotEqual(ledger.compare(obs("Synthetic study of cells", [{"given": "Ada", "family": "Lovelace"}], 2024), obs("Synthetic study of cell", [{"given": "Ada", "family": "Lovelace"}], 2020))["decision"], "merge")

    def test_repeated_outputs_are_byte_identical(self):
        cp, _ = self.run_cli(extra={"crossref.json": {"message": {"items": [{"DOI": "10.5555/a", "title": "Synthetic Study"}]}}, "europepmc.json": {}})
        self.assertEqual(cp.returncode, 0)
        before = {p.name: p.read_bytes() for p in (self.root / "output").glob("*")}
        cp, _ = self.run_cli(extra={"crossref.json": {"message": {"items": [{"DOI": "10.5555/a", "title": "Synthetic Study"}]}}, "europepmc.json": {}})
        self.assertEqual(before, {p.name: p.read_bytes() for p in (self.root / "output").glob("*")})

    def test_malformed_source_is_honest_partial(self):
        cp, result = self.run_cli(extra={"crossref.json": {}, "europepmc.json": {}})
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(result["status"], "complete")  # valid empty responses are not malformed
        (self.root / "input" / "europepmc.json").write_text("{bad", encoding="utf-8")
        cp, result = self.run_cli()
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["sources"]), 2)
        self.assertTrue(any(s["status"] == "error" for s in result["sources"]))

    def test_unmapped_contract_field_is_unknown(self):
        cp, result = self.run_cli(case={"case_id": "x", "output_contract": ["records", "invented_semantic_field"]})
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["output_contract"]["invented_semantic_field"]["status"], "unknown")
        self.assertIsNone(result["invented_semantic_field"])

    def test_missing_required_source_is_reported(self):
        cp, result = self.run_cli(case={"case_id": "x", "required_sources": ["crossref", "publisher"], "output_contract": ["coverage"]}, extra={"crossref.json": {}})
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(result["coverage"]["missing_sources"], ["publisher"])

    def test_relevance_never_invents_verdict(self):
        decision, reason = ledger.relevance({"title_norm": "synthetic cells", "abstract": ""}, {})
        self.assertEqual(decision, "pending")
        self.assertIn("no relevance claim", reason)


if __name__ == "__main__":
    unittest.main()
