#!/usr/bin/env python3
"""Synthetic regression tests; no real literature result or score is claimed.

Run: python3 scripts/test_evidence_library.py
"""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("evidence_library.py")
SPEC = importlib.util.spec_from_file_location("evidence_library", SCRIPT)
LIB = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LIB)


def term(tid, zh="甲", en="alpha", aliases=None):
    return {
        "term_id": tid,
        "zh": zh,
        "en": en,
        "subfield": "synthetic",
        "definition": "Synthetic definition.",
        "usage_boundary": "Synthetic test only.",
        "aliases": aliases or [],
        "evidence_ids": ["E-1"],
        "status": "collected",
    }


def evidence():
    return {
        "evidence_id": "E-1",
        "term_ids": ["T-A", "T-B"],
        "source_id": "S-1",
        "quote": "Alpha is defined only in this synthetic sentence.",
        "locator": "Synthetic section A",
        "quote_span": {"start_line": 3, "end_line": 3},
        "reading_scope": "Entire synthetic card",
    }


def relation(source="T-A", target="T-B", kind="broader", eids=None):
    return {
        "relation_id": "R-1",
        "source_term_id": source,
        "target_term_id": target,
        "relation_type": kind,
        "rationale": "Synthetic relation test.",
        "evidence_ids": eids or [],
    }


class EvidenceClosureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "source.md").write_text(
            "# Synthetic source\n\nAlpha is defined only in this synthetic sentence.\n",
            encoding="utf-8",
        )
        self.sources = [{
            "source_id": "S-1",
            "title": "Synthetic source",
            "card": "source.md",
            "reading_status": "read",
        }]
        self.case = {
            "case_id": "SYNTH-REGRESSION",
            "output_contract": {"terms": "terms.json", "pending": "pending.json", "custom": []},
        }
        self.curation = {
            "schema_version": "term-evidence-curation/1.1",
            "case_id": "SYNTH-REGRESSION",
            "terms": [term("T-A"), term("T-B", zh="乙", en="beta")],
            "pending": [],
            "evidence": [evidence()],
            "relations": [],
            "changes": [],
            "contract": {},
            "incomplete": False,
            "partial_notes": "",
        }
        self.write_json("existing-library.json", {"terms": []})
        self.write_json("change-requests.json", {"requests": []})
        self.case["old_table_path"] = "existing-library.json"
        self.case["change_requests_path"] = "change-requests.json"

    def tearDown(self):
        self.temp.cleanup()

    def write_json(self, name, value):
        (self.root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def validate(self):
        return LIB.validate(self.case, self.sources, self.curation, self.root)

    def codes(self, report):
        return {item["code"] for item in report["errors"]}

    def test_declared_quote_span_is_verified(self):
        report = self.validate()
        self.assertNotIn("quote_not_at_declared_span", self.codes(report))

    def test_false_declared_quote_span_fails(self):
        self.curation["evidence"][0]["quote_span"] = {"start_line": 1, "end_line": 1}
        self.assertIn("quote_not_at_declared_span", self.codes(self.validate()))

    def test_unknown_relation_target_fails(self):
        self.curation["relations"] = [relation(target="T-MISSING")]
        self.assertIn("unknown_relation_target", self.codes(self.validate()))

    def test_synonym_between_collected_terms_must_be_merged(self):
        self.curation["relations"] = [relation(kind="synonym")]
        self.assertIn("synonym_terms_not_merged", self.codes(self.validate()))

    def test_broader_cycle_fails(self):
        self.curation["relations"] = [relation(), relation(source="T-B", target="T-A", kind="broader")]
        self.curation["relations"][1]["relation_id"] = "R-2"
        self.assertIn("relation_cycle", self.codes(self.validate()))

    def test_relation_requires_passed_evidence(self):
        self.curation["relations"] = [relation(eids=["E-MISSING"])]
        self.assertIn("unknown_relation_evidence", self.codes(self.validate()))

    def test_change_before_must_match_baseline(self):
        self.write_json("existing-library.json", {"terms": [term("T-A", zh="旧甲", en="old-alpha")]})
        self.curation["changes"] = [{
            "change_id": "C-1", "request_id": "REQ-1", "subject_ids": ["T-A"],
            "term_id": "T-A", "action": "update",
            "before": {"zh": "不存在的旧值"}, "after": {"zh": "甲"},
            "reason": "Synthetic correction.", "evidence_ids": ["E-1"],
        }]
        self.write_json("change-requests.json", {"requests": [{"request_id": "REQ-1", "action": "update", "target_id": "T-A"}]})
        self.assertIn("change_before_not_at_baseline", self.codes(self.validate()))

    def test_request_target_must_be_covered(self):
        self.write_json("existing-library.json", {"terms": [term("T-A")]})
        self.curation["changes"] = [{
            "change_id": "C-1", "request_id": "REQ-1", "subject_ids": ["T-A"],
            "term_id": "T-A", "action": "verified_no_change", "before": {"zh": "甲"},
            "after": {"zh": "甲"}, "reason": "Synthetic no-change review.", "evidence_ids": [],
        }]
        self.write_json("change-requests.json", {"requests": [{"request_id": "REQ-1", "action": "update", "target_id": ["T-A", "T-B"]}]})
        self.assertIn("change_request_target_uncovered", self.codes(self.validate()))

    def test_merge_preserves_old_surface_and_lineage(self):
        old = term("T-B", zh="乙", en="beta", aliases=["乙效应"])
        self.write_json("existing-library.json", {"terms": [term("T-A"), old]})
        self.curation["changes"] = [{
            "change_id": "C-1", "request_id": "REQ-1", "subject_ids": ["T-A", "T-B"],
            "term_id": "T-A", "action": "merged",
            "before": {"term_ids": ["T-A", "T-B"]},
            "lineage": {"merged_from": ["T-B"], "target": "T-A"},
            "after": {"term_id": "T-A", "aliases": []},
            "reason": "Synthetic merge.", "evidence_ids": [],
        }]
        self.write_json("change-requests.json", {"requests": [{"request_id": "REQ-1", "action": "merge", "target_id": ["T-A", "T-B"]}]})
        self.assertIn("merged_surface_not_preserved", self.codes(self.validate()))

    def test_finalize_is_deterministic_and_contract_complete(self):
        work = self.root / "work"
        work.mkdir()
        self.write_json("input.json", self.case)
        (work / "curation.json").write_text(json.dumps(self.curation, ensure_ascii=False), encoding="utf-8")
        first = self.root / "first"
        second = self.root / "second"
        LIB.finalize(self.root, work, first)
        LIB.finalize(self.root, work, second)
        for path in sorted(first.glob("*")):
            self.assertEqual(path.read_bytes(), (second / path.name).read_bytes(), path.name)
        result = json.loads((first / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "SYNTH-REGRESSION")
        self.assertTrue(set(self.case["output_contract"]).issubset(result))

    def test_legacy_evidence_is_verified_and_preserved(self):
        legacy = evidence()
        legacy["evidence_id"] = "LEGACY-1"
        legacy["quote_span"] = {"start_line": 1, "end_line": 1}
        self.write_json("existing-library.json", {"terms": [], "old_evidence": [legacy]})
        self.curation["sources"] = copy.deepcopy(self.sources)
        report = self.validate()
        self.assertIn("legacy_evidence_verification_failed", self.codes(report))
        work = self.root / "work"
        work.mkdir()
        self.write_json("input.json", self.case)
        (work / "curation.json").write_text(json.dumps(self.curation, ensure_ascii=False), encoding="utf-8")
        output = self.root / "output"
        LIB.finalize(self.root, work, output)
        payload = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["baseline_evidence"][0]["evidence_id"], "LEGACY-1")
        self.assertEqual(payload["baseline_evidence"][0]["verification_status"], "failed_legacy_evidence_gate")

    def test_request_action_must_be_closed(self):
        self.write_json("existing-library.json", {"terms": [term("T-A")]})
        self.curation["changes"] = [{
            "change_id": "C-1", "request_id": "REQ-1", "subject_ids": ["T-A"],
            "term_id": "T-A", "action": "verified_no_change", "before": {"zh": "甲"},
            "after": {"zh": "甲"}, "reason": "Synthetic no-change review.", "evidence_ids": [],
        }]
        self.write_json("change-requests.json", {"requests": [{"request_id": "REQ-1", "action": "merge", "target_id": "T-A"}]})
        self.assertIn("change_request_action_unclosed", self.codes(self.validate()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
