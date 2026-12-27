#!/usr/bin/env python3
"""Regression tests for citation binding, locators, identity and numeric audits."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "synthetic"


class DeepAuditRegression(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.work = self.base / "work"
        self.output = self.base / "output"
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "prepare_case.py"),
                        "--input", str(EXAMPLE), "--work", str(self.work), "--output", str(self.output)],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.graph = json.loads((EXAMPLE / "graph.json").read_text())

    def tearDown(self):
        self.temporary.cleanup()

    def validate(self, graph, overrides=None):
        (self.work / "graph.json").write_text(json.dumps(graph))
        override_path = EXAMPLE / "result_overrides.json"
        if overrides is not None:
            override_path = self.base / "result_overrides.json"
            override_path.write_text(json.dumps(overrides))
        return subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "validate_graph.py"),
                                "--input", str(EXAMPLE), "--work", str(self.work), "--output", str(self.output),
                                "--result-overrides", str(override_path)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def assertRejected(self, graph, check_id):
        completed = self.validate(graph)
        qc = json.loads((self.output / "qc.json").read_text())
        checks = {item["check_id"] for item in qc["checks"] if item["status"] == "fail"}
        self.assertNotEqual(completed.returncode, 0, "invalid graph passed validation")
        self.assertIn(check_id, checks, sorted(checks))

    def test_valid_example_passes(self):
        self.assertEqual(self.validate(self.graph).returncode, 0)

    def test_citation_marker_must_bind_assessment_source(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["citation_markers"] = ["S1"]
        self.assertRejected(graph, "assessment.citation_binding")

    def test_wrong_line_end_rejected(self):
        graph = copy.deepcopy(self.graph)
        graph["evidence"][2]["locator"]["line_end"] = 99
        self.assertRejected(graph, "evidence.line_end")

    def test_wrong_character_end_rejected(self):
        graph = copy.deepcopy(self.graph)
        graph["evidence"][2]["locator"]["end_offset"] = 2
        self.assertRejected(graph, "evidence.end_offset")

    def test_verified_identity_requires_identity_evidence(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][2].pop("identity_evidence", None)
        self.assertRejected(graph, "source.identity_evidence")

    def test_numeric_conflict_must_be_recorded(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][1]["numeric_checks"] = [{
            "check_id": "N1", "claim_value": 20, "source_value": 25,
            "unit": "percent", "comparison": "equal", "status": "consistent", "evidence_id": "E2"
        }]
        self.assertRejected(graph, "claim.numeric_consistency")

    def test_numeric_tolerance_recomputed(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"] = [{
            "check_id": "N-tol", "claim_value": 10.05, "source_value": 10.0,
            "unit": "score", "comparison": "within_tolerance",
            "tolerance": {"abs": 0.1, "rel": 0}, "status": "consistent", "evidence_id": "E3"
        }]
        self.assertEqual(self.validate(graph).returncode, 0)

    def test_percent_and_fraction_equivalence(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"] = [{
            "check_id": "N-percent", "claim_value": "20%", "source_value": 0.2,
            "unit": "fraction", "comparison": "equal", "status": "consistent", "evidence_id": "E3"
        }]
        self.assertEqual(self.validate(graph).returncode, 0)

    def test_numeric_limit_blocks_supported(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"] = [{
            "check_id": "N-bad", "claim_value": 121, "source_value": 120,
            "unit": "adults", "comparison": "equal", "status": "inconsistent", "evidence_id": "E3"
        }]
        self.assertRejected(graph, "verdict.supported_numeric")

    def test_ambiguous_citation_label_rejected(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][1]["citation_label"] = "S3"
        self.assertRejected(graph, "claim.citation_resolution")

    def test_citation_without_assessment_rejected(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["citation_markers"] = ["S2", "S3"]
        self.assertRejected(graph, "claim.citation_coverage")

    def test_start_offset_consistency_rejected(self):
        graph = copy.deepcopy(self.graph)
        graph["evidence"][2]["locator"]["start_offset"] = 1
        self.assertRejected(graph, "evidence.start_offset")

    def test_placeholder_identity_rejected(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][2]["identity_evidence"]["expected_identifier"] = "unknown"
        self.assertRejected(graph, "source.identity_evidence_field")

    def test_duplicate_assessment_rejected(self):
        graph = copy.deepcopy(self.graph)
        duplicate = copy.deepcopy(graph["assessments"][2])
        duplicate["assessment_id"] = "A3-duplicate"
        graph["assessments"].append(duplicate)
        self.assertRejected(graph, "assessment.citation_unique")

    def test_marker_must_occur_at_claim_location(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["citation_markers"] = ["S1"]
        assessment = copy.deepcopy(graph["assessments"][2])
        assessment.update(assessment_id="A3-wrong-marker", source_id="S1", evidence_ids=["E1"])
        graph["assessments"].append(assessment)
        graph["assessments"].pop(2)
        self.assertRejected(graph, "claim.citation_in_context")

    def test_source_snapshot_cannot_be_swapped(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][2]["snapshot"] = copy.deepcopy(graph["sources"][0]["snapshot"])
        self.assertRejected(graph, "source.material_binding")

    def test_retracted_source_cannot_support(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][2]["version_or_retraction_status"] = "retracted"
        graph["sources"][2]["retraction_check"]["status"] = "retracted"
        self.assertRejected(graph, "assessment.source_gate")

    def test_unverified_identity_cannot_support(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][2]["identity_version_status"] = "pending_review"
        graph["sources"][2]["version_or_retraction_status"] = "unknown"
        graph["sources"][2]["retraction_check"]["status"] = "unknown"
        self.assertRejected(graph, "assessment.source_gate")

    def test_percent_unit_equivalence(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"] = [{
            "check_id": "N-percent-unit", "claim_value": "20%", "source_value": 20,
            "unit": "percent", "comparison": "equal", "status": "consistent", "evidence_id": "E3"
        }]
        self.assertEqual(self.validate(graph).returncode, 0)

    def test_identity_mismatch_cannot_claim_verified(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][2]["identity_evidence"]["status"] = "mismatch"
        self.assertRejected(graph, "source.identity_evidence_match")

    def test_declared_source_cannot_be_omitted(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"] = [source for source in graph["sources"] if source["source_id"] != "S3"]
        self.assertRejected(graph, "source.declared_coverage")

    def test_citation_map_target_must_exist(self):
        graph = copy.deepcopy(self.graph)
        graph["citation_map"] = {"S1": "S99"}
        self.assertRejected(graph, "citation_map.target")

    def test_citation_labels_must_be_globally_unambiguous(self):
        graph = copy.deepcopy(self.graph)
        graph["sources"][1]["citation_label"] = "S1"
        self.assertRejected(graph, "citation.label_unique")

    def test_ambiguous_evidence_occurrence_rejected(self):
        graph = copy.deepcopy(self.graph)
        extracted = self.work / "extracted" / "S1.txt"
        text = extracted.read_text()
        quote = graph["evidence"][0]["quote"]
        text = text.replace(quote, quote + " " + quote, 1)
        extracted.write_text(text)
        self.assertRejected(graph, "evidence.locator_unique")

    def test_ambiguous_claim_occurrence_rejected(self):
        graph = copy.deepcopy(self.graph)
        extracted = self.work / "extracted" / "MANUSCRIPT.txt"
        text = extracted.read_text()
        claim = graph["claims"][2]
        text = text.replace(claim["text"], claim["text"] + " " + claim["text"], 1)
        extracted.write_text(text)
        self.assertRejected(graph, "claim.locator_unique")

    def test_numeric_check_requires_evidence_link(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"][0].pop("evidence_id", None)
        self.assertRejected(graph, "claim.numeric_evidence_id")

    def test_numeric_evidence_must_belong_to_claim_source(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"][0]["evidence_id"] = "E1"
        self.assertRejected(graph, "claim.numeric_evidence_source")

    def test_identity_identifier_mismatch_rejected(self):
        graph = copy.deepcopy(self.graph)
        identity = graph["sources"][2]["identity_evidence"]
        identity["observed_identifier"] = "DOI: 10.1234/alpha"
        identity["expected_identifier"] = "DOI: 10.1234/beta"
        self.assertRejected(graph, "source.identity_identifier_match")

    def test_not_comparable_numeric_blocks_supported(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2]["numeric_checks"] = [{
            "check_id": "N-open", "claim_value": "not reported", "source_value": 120,
            "unit": "adults", "comparison": "equal", "status": "not_comparable",
            "evidence_id": "E3"
        }]
        self.assertRejected(graph, "verdict.supported_numeric")

    def test_issue_facet_requires_finding(self):
        overrides = json.loads((EXAMPLE / "result_overrides.json").read_text())
        overrides["findings"] = []
        completed = self.validate(self.graph, overrides)
        qc = json.loads((self.output / "qc.json").read_text())
        checks = {item["check_id"] for item in qc["checks"] if item["status"] == "fail"}
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("facet.finding_consistency", checks)

    def test_no_issue_facet_cannot_have_finding(self):
        graph = copy.deepcopy(self.graph)
        graph["facet_reviews"][0]["status"] = "no_issue_found"
        self.assertRejected(graph, "facet.finding_consistency")

    def test_start_offset_only_claim_keeps_citation_context(self):
        graph = copy.deepcopy(self.graph)
        manuscript = (self.work / "extracted" / "MANUSCRIPT.txt").read_text()
        claim = graph["claims"][2]
        claim["manuscript_locator"] = {
            "material_id": "MANUSCRIPT",
            "start_offset": manuscript.index(claim["text"]),
        }
        self.assertEqual(self.validate(graph).returncode, 0)

    def test_numeric_surface_without_check_emits_warning(self):
        graph = copy.deepcopy(self.graph)
        graph["claims"][2].pop("numeric_checks", None)
        completed = self.validate(graph)
        qc = json.loads((self.output / "qc.json").read_text())
        warnings = {item["check_id"] for item in qc["checks"] if item["status"] == "warning"}
        self.assertEqual(completed.returncode, 0)
        self.assertIn("claim.numeric_review_missing", warnings)

    def test_report_contains_finding_backlinks(self):
        completed = self.validate(self.graph)
        self.assertEqual(completed.returncode, 0)
        report = (self.output / "report.md").read_text()
        self.assertIn("## Findings", report)
        self.assertIn("F1", report)
        self.assertIn(self.graph["evidence"][0]["quote"], report)
        self.assertIn("## Coverage", report)

    def test_result_contains_finding_backlinks(self):
        completed = self.validate(self.graph)
        self.assertEqual(completed.returncode, 0)
        result = json.loads((self.output / "result.json").read_text())
        self.assertIn("finding_backlinks", result)
        first = result["finding_backlinks"][0]
        self.assertEqual(first["finding_id"], "F1")
        self.assertTrue(first["claims"])
        self.assertTrue(first["evidence"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
