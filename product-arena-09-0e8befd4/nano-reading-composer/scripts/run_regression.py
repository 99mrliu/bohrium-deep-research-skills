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


class ComposerRegression(unittest.TestCase):
    def validate(self, value, source_root=SOURCE_ROOT):
        return nrc.validate_packet(value, PREDICATES, source_root)

    def test_01_baseline_compound_statement_is_rejected(self):
        value = packet()
        value["assertions"][4]["statement"] = "The synthetic Alpha group has a raw mean score of 4.5, and the synthetic Beta group has a raw mean score of 6.0."
        with self.assertRaises(nrc.PacketError) as caught:
            self.validate(value)
        self.assertIn("compound_statement", codes(caught.exception))

    def test_02_coordinated_entities_are_not_rejected(self):
        value = packet()
        value["assertions"][1]["statement"] = "The synthetic Alpha and Beta groups were compared."
        self.validate(value)

    def test_03_graph_placement_qualifiers_and_publication(self):
        fingerprint, graphs, records = nrc.build_model(packet(), PREDICATES)
        record = next(item for item in records if item["id"] == "a05")
        assertion = graphs[record["graphs"]["assertion"]]
        provenance = graphs[record["graphs"]["provenance"]]
        publication = graphs[record["graphs"]["publication_info"]]
        self.assertTrue(any(p == nrc.NRC + "hasQualifier" for _, p, _ in assertion))
        self.assertTrue(any(s == record["graphs"]["assertion"] and p == nrc.PROV + "wasDerivedFrom" for s, p, _ in provenance))
        self.assertTrue(any(s == record["nanopublication_id"] and p == nrc.PROV + "generatedAtTime" for s, p, _ in publication))
        self.assertTrue(any(p == nrc.PROV + "wasAttributedTo" for _, p, _ in publication))
        self.assertTrue(any(p == nrc.RDFS + "label" for _, p, _ in assertion))
        self.assertEqual(record["subject_key"], "alpha-group")
        self.assertEqual(record["subject_label"], "Synthetic Alpha group")

    def test_04_hostile_contract_override_is_rejected(self):
        value = packet()
        value["contract_values"]["case_id"] = "forged"
        value["contract_values"]["status"] = "success"
        with self.assertRaises(nrc.PacketError) as caught:
            self.validate(value)
        self.assertIn("protected_contract_override", codes(caught.exception))

    def test_05_invalid_locator_and_inference_note_are_rejected(self):
        value = packet()
        value["assertions"][0]["evidence"][0]["location"]["page"] = False
        value["assertions"][0]["inference_note"] = {"not": "a string"}
        with self.assertRaises(nrc.PacketError) as caught:
            self.validate(value)
        self.assertIn("evidence_location_type", codes(caught.exception))
        self.assertIn("inference_note_type", codes(caught.exception))

    def test_06_crlf_quote_matching_is_exact(self):
        value = packet()
        raw = (SOURCE_ROOT / "synthetic_source.md").read_bytes().decode("utf-8").replace("\n", "\r\n")
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "synthetic_source.md"
            source.write_bytes(raw.encode("utf-8"))
            value["sources"][0]["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
            evidence = value["assertions"][0]["evidence"][0]
            evidence["quote"] = "Paragraph 1, sentence 1: This entirely synthetic note contains 24 simulated records created only to demonstrate software.\r\n\r\nParagraph 1, sentence 2: The records are divided into two groups, Alpha and Beta, with 12 records in each group."
            self.validate(value, temporary)
            evidence["quote"] = evidence["quote"].replace("\r\n", "\n")
            with self.assertRaises(nrc.PacketError) as caught:
                self.validate(value, temporary)
            self.assertIn("quote_mismatch", codes(caught.exception))

    def test_07_dynamic_contract_types_blank_and_nested_required(self):
        case = {"case_id": "contract-test", "output_contract": json.dumps({"type": "object", "properties": {"answer": {"type": "string"}, "nested": {"type": "object", "required": ["note"], "properties": {"note": {"type": "string"}}}}, "required": ["answer", "nested"]})}
        value = packet()
        value["contract_values"] = {"answer": [], "nested.note": "   "}
        result = nrc.base_result(case, "task")
        result["status"] = "success"
        nrc.populate_contract(result, case, value, {})
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any(row["path"] == "answer" and not row["schema_valid"] for row in result["output_contract_coverage"]))
        self.assertTrue(any(row["path"] == "nested.note" and not row["filled"] for row in result["output_contract_coverage"]))

    def test_08_invalid_compose_removes_stale_exports(self):
        value = packet()
        value["assertions"][4]["statement"] = "The synthetic Alpha group has a raw mean score of 4.5, and the synthetic Beta group has a raw mean score of 6.0."
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary) / "work"
            output = Path(temporary) / "output"
            output.mkdir()
            bad_packet = Path(temporary) / "packet.json"
            bad_packet.write_text(json.dumps(value), encoding="utf-8")
            for name in nrc.ARTIFACT_NAMES:
                (output / name).write_text("stale", encoding="utf-8")
            completed = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "nano_compose.py"), "compose", "--case", str(CASE_PATH), "--task", str(TASK_PATH), "--source-root", str(SOURCE_ROOT), "--packet", str(bad_packet), "--work-dir", str(work), "--output-dir", str(output)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(completed.returncode, 1)
            self.assertFalse(any((output / name).exists() for name in nrc.ARTIFACT_NAMES))
            self.assertEqual(nrc.read_json(output / "result.json")["status"], "error")

    def test_09_deterministic_readable_exports(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary) / "work"
            output = Path(temporary) / "output"
            command = [sys.executable, "-B", str(ROOT / "scripts" / "nano_compose.py"), "compose", "--case", str(CASE_PATH), "--task", str(TASK_PATH), "--source-root", str(SOURCE_ROOT), "--packet", str(PACKET_PATH), "--work-dir", str(work), "--output-dir", str(output)]
            first = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(first.returncode, 0, first.stderr.decode())
            names = (*nrc.ARTIFACT_NAMES, "result.json", "checks.json")
            before = {name: (output / name).read_bytes() for name in names}
            second = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.assertEqual(second.returncode, 0, second.stderr.decode())
            self.assertEqual(before, {name: (output / name).read_bytes() for name in names})
            trig = (output / "nanopublications.trig.txt").read_text(encoding="utf-8")
            jsonld = (output / "nanopublications.json").read_text(encoding="utf-8")
            html = (output / "reading.html").read_text(encoding="utf-8")
            result = nrc.read_json(output / "result.json")
            self.assertIn("np:hasAssertion", jsonld)
            self.assertIn("rdfs:label", trig)
            self.assertIn("Synthetic Alpha group", html)
            self.assertIn("Evidence excerpts", html)
            self.assertEqual(len(result["assertions"]), 20)
            self.assertTrue(nrc.read_json(output / "checks.json")["passed"])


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
    nrc.write_json(ROOT / "examples" / "regression-report.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
