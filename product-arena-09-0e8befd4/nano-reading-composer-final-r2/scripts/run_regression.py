#!/usr/bin/env python3
"""Executable local regression suite for the explicitly synthetic composer fixture."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("nano_compose", ROOT / "scripts" / "nano_compose.py")
nrc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nrc)
PREDICATES = nrc.read_json(ROOT / "references" / "predicate_map.json")
SOURCE_ROOT = ROOT / "examples" / "materials"
CASE_PATH = ROOT / "examples" / "synthetic_case.json"
TASK_PATH = ROOT / "examples" / "synthetic_task.md"
PACKET_PATH = ROOT / "examples" / "synthetic_packet.json"


def packet():
    return nrc.read_json(PACKET_PATH)


def codes(exc):
    return {item["code"] for item in exc.issues}


def strip_optional_review_fields(value):
    value = copy.deepcopy(value)
    value.pop("publication", None)
    value.pop("nodes", None)
    for assertion in value["assertions"]:
        assertion.pop("kind", None)
        assertion.pop("atomicity_note", None)
        for evidence in assertion["evidence"]:
            evidence.pop("minimality_note", None)
    return value


def compose_command(packet_path, work_dir, output_dir):
    return [
        sys.executable, "-B", str(ROOT / "scripts" / "nano_compose.py"), "compose",
        "--case", str(CASE_PATH), "--task", str(TASK_PATH), "--source-root", str(SOURCE_ROOT),
        "--packet", str(packet_path), "--work-dir", str(work_dir), "--output-dir", str(output_dir),
    ]


class ComposerRegression(unittest.TestCase):
    def validate(self, value, source_root=SOURCE_ROOT):
        return nrc.validate_packet(value, PREDICATES, source_root)

    def test_01_enriched_synthetic_packet_validates(self):
        value = packet()
        self.validate(value)
        self.assertEqual(value["publication"]["created_at"], "2026-01-01T00:00:00Z")
        self.assertTrue(all(item.get("kind") and item.get("atomicity_note") for item in value["assertions"]))
        self.assertTrue(all(evidence.get("minimality_note") for item in value["assertions"] for evidence in item["evidence"]))

    def test_02_legacy_packet_without_new_optional_fields_still_composes(self):
        value = strip_optional_review_fields(packet())
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            packet_path = root / "legacy-packet.json"
            packet_path.write_text(json.dumps(value), encoding="utf-8")
            completed = subprocess.run(compose_command(packet_path, root / "work", root / "output"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr.decode())
            result = nrc.read_json(root / "output" / "result.json")
            self.assertEqual(result["status"], "success")
            self.assertEqual(result["publication"]["metadata_status"]["status"], "partial")
            self.assertEqual(result["publication"]["metadata_status"]["missing_fields"], ["created_at", "agent_label"])
            self.assertTrue(nrc.read_json(root / "output" / "checks.json")["passed"])

    def test_03_compound_statement_is_surfaced_not_hard_rejected(self):
        value = packet()
        value["assertions"][4]["statement"] = "The synthetic Alpha group has a raw mean score of 4.5, and the synthetic Beta group has a raw mean score of 6.0."
        self.validate(value)
        review = nrc.quality_review(value)
        self.assertTrue(any(item["assertion_id"] == "a05" and item["code"] == "compound_coordinated_clause" for item in review["findings"]))

    def test_04_coordinated_entities_are_not_flagged_as_compound(self):
        value = packet()
        value["assertions"][1]["statement"] = "The synthetic Alpha and Beta groups were compared."
        self.assertEqual(nrc.compound_statement_findings(value["assertions"][1]["statement"]), [])

    def test_04b_coordinated_clauses_without_comma_are_review_candidates(self):
        value = packet()
        value["assertions"][1]["statement"] = "The synthetic Alpha group has 12 records and the synthetic Beta group has 12 records."
        self.validate(value)
        findings = nrc.quality_review(value)["findings"]
        self.assertTrue(any(item["assertion_id"] == "a02" and item["code"] == "compound_coordinated_clause_no_comma" for item in findings))

    def test_04c_numeric_statement_mismatch_is_nonblocking_review(self):
        value = packet()
        value["assertions"][0]["statement"] = "The synthetic note contains a reported record count."
        self.validate(value)
        findings = nrc.quality_review(value)["findings"]
        self.assertTrue(any(item["assertion_id"] == "a01" and item["code"] == "statement_numeric_value_review" for item in findings))
        value["assertions"][0]["statement"] = "The synthetic note contains 24.00 records."
        findings = nrc.quality_review(value)["findings"]
        self.assertFalse(any(item["assertion_id"] == "a01" and item["code"] == "statement_numeric_value_review" for item in findings))

    def test_05_graph_placement_qualifiers_provenance_and_publication(self):
        fingerprint, graphs, records = nrc.build_model(packet(), PREDICATES)
        record = next(item for item in records if item["id"] == "a05")
        assertion = graphs[record["graphs"]["assertion"]]
        provenance = graphs[record["graphs"]["provenance"]]
        publication = graphs[record["graphs"]["publication_info"]]
        self.assertTrue(any(p == nrc.NRC + "hasQualifier" for _, p, _ in assertion))
        self.assertTrue(any(s == record["graphs"]["assertion"] and p == nrc.PROV + "wasDerivedFrom" for s, p, _ in provenance))
        self.assertTrue(any(s == record["nanopublication_id"] and p == nrc.PROV + "generatedAtTime" for s, p, _ in publication))
        self.assertTrue(any(p == nrc.PROV + "wasAttributedTo" for _, p, _ in publication))
        self.assertTrue(any(p == nrc.PROV + "wasAssociatedWith" for _, p, _ in publication))
        self.assertTrue(any(p == nrc.NRC + "publicationMetadataStatus" for _, p, _ in publication))
        self.assertTrue(any(p == nrc.RDFS + "label" for _, p, _ in assertion))
        self.assertEqual(record["subject_label"], "Synthetic Alpha group")
        self.assertEqual(record["kind"], "measurement")
        review_literals = [obj for _, pred, obj in assertion if pred == nrc.NRC + "qualityReview"]
        self.assertEqual(len(review_literals), 1)
        self.assertLess(len(review_literals[0]["lexical"]), 1000)

    def test_06_missing_publication_metadata_is_explicit_not_fabricated(self):
        value = strip_optional_review_fields(packet())
        _, graphs, records = nrc.build_model(value, PREDICATES)
        record = records[0]
        publication = graphs[record["graphs"]["publication_info"]]
        self.assertFalse(any(p == nrc.PROV + "generatedAtTime" for _, p, _ in publication))
        self.assertTrue(any(p == nrc.NRC + "publicationTimeStatus" for _, p, _ in publication))
        self.assertTrue(any(p == nrc.NRC + "publicationAgentStatus" for _, p, _ in publication))
        status = [obj for _, pred, obj in publication if pred == nrc.NRC + "publicationMetadataStatus"]
        self.assertEqual(json.loads(status[0]["lexical"])["status"], "partial")
        self.assertEqual(record["subject_label_status"], "derived-from-local-key")

    def test_07_hostile_contract_override_is_rejected(self):
        value = packet()
        value["contract_values"]["case_id"] = "forged"
        value["contract_values"]["status"] = "success"
        with self.assertRaises(nrc.PacketError) as caught:
            self.validate(value)
        self.assertIn("protected_contract_override", codes(caught.exception))

    def test_08_invalid_locator_and_inference_note_are_rejected(self):
        value = packet()
        value["assertions"][0]["evidence"][0]["location"]["page"] = False
        value["assertions"][0]["inference_note"] = {"not": "a string"}
        with self.assertRaises(nrc.PacketError) as caught:
            self.validate(value)
        self.assertIn("evidence_location_type", codes(caught.exception))
        self.assertIn("inference_note_type", codes(caught.exception))

    def test_09_crlf_quote_matching_is_exact(self):
        value = packet()
        raw = (SOURCE_ROOT / "synthetic_source.md").read_bytes().decode("utf-8").replace("\n", "\r\n")
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "synthetic_source.md"
            source.write_bytes(raw.encode("utf-8"))
            value["sources"][0]["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
            evidence = value["assertions"][0]["evidence"][0]
            evidence["quote"] = "This entirely synthetic note contains 24 simulated records created only to demonstrate software."
            self.validate(value, temporary)
            evidence["quote"] = evidence["quote"] + " NOT_IN_SOURCE"
            with self.assertRaises(nrc.PacketError) as caught:
                self.validate(value, temporary)
            self.assertIn("quote_mismatch", codes(caught.exception))

    def test_10_dynamic_contract_types_blank_and_nested_required(self):
        case = {"case_id": "contract-test", "output_contract": json.dumps({"type": "object", "properties": {"answer": {"type": "string"}, "nested": {"type": "object", "required": ["note"], "properties": {"note": {"type": "string"}}}}, "required": ["answer", "nested"]})}
        value = packet()
        value["contract_values"] = {"answer": [], "nested.note": "   "}
        result = nrc.base_result(case, "task")
        result["status"] = "success"
        nrc.populate_contract(result, case, value, {})
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any(row["path"] == "answer" and not row["schema_valid"] for row in result["output_contract_coverage"]))
        self.assertTrue(any(row["path"] == "nested.note" and not row["filled"] for row in result["output_contract_coverage"]))

    def test_11_nested_output_contract_is_resolved_for_checks(self):
        case = {"case_id": "nested-contract", "output": {"output_contract": {"fields": ["answer"]}}}
        self.assertEqual(nrc.contract_field_specs(nrc.resolve_contract(case)), [{"path": "answer", "required": True}])

    def test_12_invalid_compose_removes_stale_exports(self):
        value = packet()
        value["assertions"][0]["evidence"][0]["quote"] = "This is not an exact source quote."
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "output"
            output.mkdir()
            bad_packet = root / "packet.json"
            bad_packet.write_text(json.dumps(value), encoding="utf-8")
            for name in nrc.ARTIFACT_NAMES:
                (output / name).write_text("stale", encoding="utf-8")
            completed = subprocess.run(compose_command(bad_packet, root / "work", output), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(completed.returncode, 1)
            self.assertFalse(any((output / name).exists() for name in nrc.ARTIFACT_NAMES))
            self.assertEqual(nrc.read_json(output / "result.json")["status"], "error")

    def test_13_deterministic_readable_exports(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "output"
            command = compose_command(PACKET_PATH, root / "work", output)
            first = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(first.returncode, 0, first.stderr.decode())
            names = (*nrc.ARTIFACT_NAMES, "result.json", "checks.json")
            before = {name: (output / name).read_bytes() for name in names}
            second = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(second.returncode, 0, second.stderr.decode())
            self.assertEqual(before, {name: (output / name).read_bytes() for name in names})
            trig = (output / "nanopublications.trig.txt").read_text(encoding="utf-8")
            jsonld = nrc.read_json(output / "nanopublications.json")
            html = (output / "reading.html").read_text(encoding="utf-8")
            result = nrc.read_json(output / "result.json")
            self.assertIn("np:hasAssertion", json.dumps(jsonld))
            self.assertIn("rdfs:label", trig)
            self.assertIn("Synthetic Alpha group", html)
            self.assertIn("Evidence excerpts", html)
            self.assertIn("Automated quality review", html)
            self.assertEqual(len(result["assertions"]), 20)
            self.assertEqual(len(result["nanopublications"]), 20)
            self.assertTrue(nrc.read_json(output / "checks.json")["passed"])

    def test_14_review_command_writes_actionable_findings(self):
        value = packet()
        value["assertions"][4]["statement"] = "The synthetic Alpha group has a raw mean score of 4.5, and the synthetic Beta group has a raw mean score of 6.0."
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            packet_path = root / "compound.json"
            packet_path.write_text(json.dumps(value), encoding="utf-8")
            command = [sys.executable, "-B", str(ROOT / "scripts" / "nano_compose.py"), "review", "--case", str(CASE_PATH), "--task", str(TASK_PATH), "--source-root", str(SOURCE_ROOT), "--packet", str(packet_path), "--work-dir", str(root / "work"), "--output-dir", str(root / "output")]
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr.decode())
            report = nrc.read_json(root / "output" / "quality-review.json")
            self.assertTrue(any(item["code"] == "compound_coordinated_clause" and item["suggestion"] for item in report["findings"]))

    def test_15_duplicate_semantic_triples_are_review_candidates(self):
        value = packet()
        duplicate = copy.deepcopy(value["assertions"][0])
        duplicate["id"] = "a21"
        value["assertions"].append(duplicate)
        review = nrc.quality_review(value)
        self.assertTrue(any(item["assertion_id"] == "a21" and item["code"] == "possible_duplicate_triple" for item in review["findings"]))

    def test_16_source_metadata_and_html_escaping(self):
        value = packet()
        value["title"] = "<script>alert(1)</script>"
        value["nodes"]["alpha-group"]["label"] = "<img src=x onerror=alert(1)>"
        value["sources"][0].update({"doi": "10.0000/synthetic", "url": "https://example.invalid/synthetic", "year": 2026, "version": "fixture-v1", "authors": ["Synthetic Author"]})
        self.validate(value)
        _, graphs, records = nrc.build_model(value, PREDICATES)
        record = next(item for item in records if item["id"] == "a05")
        provenance = graphs[record["graphs"]["provenance"]]
        self.assertTrue(any(p == nrc.DCTERMS + "identifier" for _, p, _ in provenance))
        self.assertTrue(any(p == nrc.DCTERMS + "creator" for _, p, _ in provenance))
        self.assertTrue(any(p == nrc.NRC + "sourceMetadataStatus" for _, p, _ in provenance))
        rendered = nrc.render_html(value, records, "0" * 64, "escape-test")
        self.assertNotIn("<script>alert(1)</script>", rendered)
        self.assertNotIn("<img src=x", rendered)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", rendered)

    def test_17_source_and_publication_status_are_explicit(self):
        value = packet()
        value["sources"][0].pop("authors", None)
        self.assertEqual(nrc.source_metadata_status(value["sources"][0])["status"], "required fields supplied")
        self.assertIn("authors", nrc.source_metadata_status(value["sources"][0])["not_supplied_fields"])
        value["publication"].pop("model_identity", None)
        self.assertEqual(nrc.publication_metadata_status(value["publication"])["status"], "complete")
        value["publication"].pop("created_at")
        self.assertEqual(nrc.publication_metadata_status(value["publication"])["missing_fields"], ["created_at"])


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ComposerRegression)
    result = unittest.TestResult()
    suite.run(result)
    report = {
        "synthetic": True,
        "scope": "Local software regression only; no official case, benchmark score, external RDF processor, or scientific semantic certification.",
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "passed": not result.failures and not result.errors,
        "failed_tests": [test.id() for test, _ in result.failures + result.errors],
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
