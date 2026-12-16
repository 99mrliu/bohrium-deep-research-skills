#!/usr/bin/env python3
"""Synthetic integration tests for the offline evidence renderer."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "evidence_render.py"
EXAMPLES = SKILL_ROOT / "examples"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def basic_case(case_id="SYNTHETIC-BOUNDARY", fields=None, **extra):
    value = {"case_id": case_id, "synthetic": True,
             "output_contract": fields or ["evidence_cards", "coverage", "run_status", "qc_issues"]}
    value.update(extra)
    return value


def raw_snapshot(items=None, query_id="q", query="synthetic query"):
    return {"source_id": "crossref", "query_id": query_id, "query": query,
            "message": {"items": items if items is not None else [{"title": ["Synthetic raw"]}]}}


def candidate_record(title="Synthetic candidate", pointer="/message/items/0", **extra):
    record = {"title": title, "decision": "pending",
              "provenance": [{"source_id": "crossref", "query_id": "q",
                              "raw_locator": {"file": "crossref.json", "json_pointer": pointer}}]}
    record.update(extra)
    return record


class RenderTests(unittest.TestCase):
    def setUp(self):
        # Temporary writes stay inside this skill and are removed by cleanup.
        self.temp = tempfile.TemporaryDirectory(prefix=".test-tmp-", dir=EXAMPLES)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_renderer(self, input_dir, output_name="output", extra_args=None):
        command = [
            sys.executable, "-B", str(SCRIPT),
            "--input", str(input_dir / "case.json"),
            "--work", str(self.root / "work"),
            "--output", str(self.root / output_name),
        ]
        if extra_args:
            command.extend(str(item) for item in extra_args)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(command, env=env, text=True, capture_output=True, check=False)

    def load_output(self, name="result.json"):
        return json.loads((self.root / "output" / name).read_text(encoding="utf-8"))

    def test_packaged_synthetic_complete_and_hashes(self):
        source = EXAMPLES / "synthetic" / "run" / "input"
        target = self.root / "input"
        shutil.copytree(source, target)
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = self.load_output()
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["case_id"], "SYNTHETIC-RENDER-001")
        self.assertEqual(result["coverage"], {"include": 1, "exclude": 1, "pending": 1, "total": 3})
        self.assertEqual(result["evidence_cards"][1]["decision"], "exclude")
        html = (self.root / "output" / "evidence_explorer.html").read_text(encoding="utf-8")
        self.assertIn('id="E001"', html)
        self.assertIn('href="#E001"', html)
        self.assertIn("@media print", html)
        self.assertIn("Decision: PENDING", html)
        self.assertNotIn("https://", html)
        svg = (self.root / "output" / "coverage.svg").read_text(encoding="utf-8")
        self.assertIn("<title", svg)
        self.assertIn("<desc", svg)
        for name, metadata in result["artifacts"].items():
            actual = hashlib.sha256((self.root / "output" / name).read_bytes()).hexdigest()
            self.assertEqual(actual, metadata["sha256"], name)

    def test_packaged_missing_provenance_is_partial(self):
        source = EXAMPLES / "missing-provenance" / "run" / "input"
        target = self.root / "input"
        shutil.copytree(source, target)
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        result = self.load_output()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["output_contract"]["evidence_cards"]["status"], "partial")
        qc = self.load_output("qc_manifest.json")
        self.assertEqual(qc["checks"]["missing_provenance"]["status"], "fail")
        self.assertEqual(qc["checks"]["missing_provenance"]["items"][0]["evidence_id"], "E002")
        self.assertIn("MISSING", (self.root / "output" / "evidence_explorer.html").read_text(encoding="utf-8"))
        self.assertEqual(self.load_output("review_queue.json")["item_count"], 3)

    def test_raw_crossref_occurrences_are_not_deduplicated(self):
        target = self.root / "input"
        write_json(target / "case.json", {
            "case_id": "SYNTHETIC-RAW-NO-DEDUP",
            "output_contract": ["evidence_cards", "coverage", "run_status"],
        })
        item = {"title": ["Synthetic duplicate occurrence"], "DOI": "10.0000/same"}
        write_json(target / "crossref.json", {
            "source_id": "crossref", "query_id": "q", "query": "synthetic duplicate",
            "message": {"items": [item, dict(item)]},
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = self.load_output()
        self.assertEqual(len(result["evidence_cards"]), 2)
        self.assertEqual({card["identity_status"] for card in result["evidence_cards"]}, {"unmerged_input"})
        self.assertEqual({card["dedup_status"] for card in result["evidence_cards"]}, {"not_performed_no_merged_identity"})
        self.assertTrue(any("no deduplication" in text.lower() for text in result["uncertainty"]))

    def test_raw_europepmc_and_publisher_adapters(self):
        target = self.root / "input"
        write_json(target / "case.json", {
            "case_id": "SYNTHETIC-RAW-ADAPTERS",
            "output_contract": ["evidence_cards", "coverage"],
        })
        write_json(target / "europepmc.json", {
            "source_id": "europepmc", "query_id": "q-e", "query": "synthetic raw",
            "resultList": {"result": [{"id": "S1", "title": "Synthetic Europe PMC record",
                                       "authorList": {"author": [{"fullName": "E. Example"}]},
                                       "pubYear": "2025", "journalTitle": "Synthetic Journal"}]},
        })
        write_json(target / "publisher.json", {
            "format": "evidence-publisher-snapshot-v1", "source_id": "publisher",
            "query_id": "q-p", "query": "synthetic raw",
            "records": [{"title": "Synthetic publisher record", "authors": ["P. Example"], "year": "2026"}],
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        cards = self.load_output()["evidence_cards"]
        self.assertEqual({card["title"] for card in cards}, {"Synthetic Europe PMC record", "Synthetic publisher record"})
        self.assertEqual({card["provenance"][0]["source_id"] for card in cards}, {"europepmc", "publisher"})
        self.assertTrue(all(card["provenance"][0]["locator_status"] == "verified" for card in cards))

    def test_unknown_contract_field_is_explicit_partial(self):
        target = self.root / "input"
        write_json(target / "case.json", {
            "case_id": "SYNTHETIC-UNKNOWN-FIELD",
            "output_contract": ["evidence_cards", "unmapped_value"],
        })
        write_json(target / "crossref.json", {
            "source_id": "crossref", "query_id": "q", "query": "synthetic unknown",
            "message": {"items": [{"title": ["Synthetic record"]}]},
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        result = self.load_output()
        resolution = result["output_contract"]["unmapped_value"]
        self.assertEqual(resolution["status"], "unknown")
        self.assertIsNone(resolution["value"])
        self.assertTrue(resolution["reason"])
        self.assertEqual(result["unmapped_value"]["status"], "unknown")
        self.assertTrue(any("unmapped_value" in text for text in result["uncertainty"]))

    def test_dangling_query_source_and_locator_are_explicit(self):
        target = self.root / "input"
        write_json(target / "case.json", {
            "case_id": "SYNTHETIC-DANGLING",
            "output_contract": ["evidence_cards", "qc_issues"],
        })
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1",
            "candidates": [{
                "title": "Synthetic broken provenance", "decision": "include",
                "screening_reason": "synthetic", "relevance_reason": "synthetic",
                "provenance": [{"source_id": "absent-source", "query_id": "absent-query",
                                "raw_locator": {"file": "absent.json", "json_pointer": "/items/0"}}],
            }],
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        checks = self.load_output("qc_manifest.json")["checks"]
        self.assertEqual(checks["dangling_source_references"]["status"], "fail")
        self.assertEqual(checks["dangling_query_references"]["status"], "fail")
        self.assertEqual(checks["dangling_raw_locators"]["status"], "fail")

    def test_automatic_ids_survive_reorder_prepend_and_pointer_changes(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-STABLE-IDS"))
        write_json(target / "crossref.json", raw_snapshot([
            {"title": ["Alpha"]}, {"title": ["Beta"]}, {"title": ["New front"]},
        ]))
        first_records = [candidate_record("Alpha"), candidate_record("Beta")]
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1",
            "sources": [{"source_id": "crossref", "snapshot": "crossref.json"}],
            "queries": [{"source_id": "crossref", "query_id": "q", "text": "synthetic query"}],
            "candidates": first_records,
        })
        first = self.run_renderer(target)
        self.assertEqual(first.returncode, 0, first.stderr)
        first_cards = self.load_output("evidence_cards.json")["cards"]
        original = {card["title"]: (card["evidence_id"], card["record_key"], card["fingerprint"]) for card in first_cards}
        reordered = [
            candidate_record("New front", "/message/items/2"),
            candidate_record("Beta", "/message/items/0"),
            candidate_record("Alpha", "/message/items/1"),
        ]
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1",
            "sources": [{"source_id": "crossref", "snapshot": "crossref.json"}],
            "queries": [{"source_id": "crossref", "query_id": "q", "text": "synthetic query"}],
            "candidates": reordered,
        })
        second = self.run_renderer(target)
        self.assertEqual(second.returncode, 0, second.stderr)
        second_cards = self.load_output("evidence_cards.json")["cards"]
        for card in second_cards:
            if card["title"] in original:
                self.assertEqual((card["evidence_id"], card["record_key"], card["fingerprint"]), original[card["title"]])
        self.assertEqual(len({card["evidence_id"] for card in second_cards}), 3)
        id_map = json.loads((self.root / "work" / "id_map.json").read_text(encoding="utf-8"))
        self.assertEqual(len(id_map["bindings"]), 3)

    def test_automatic_id_annotation_requires_persistent_fingerprint(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-AUTO-ANNOTATION"))
        write_json(target / "crossref.json", raw_snapshot())
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1", "candidates": [candidate_record()],
        })
        write_json(target / "annotations.json", {"annotations": [{
            "evidence_id": "E001", "decision": "include",
            "screening_reason": "specific", "relevance_reason": "specific",
        }]})
        first = self.run_renderer(target)
        self.assertEqual(first.returncode, 2, first.stderr)
        first_result = self.load_output()
        self.assertFalse(first_result["evidence_cards"][0]["annotation_applied"])
        self.assertTrue(any(item["code"] == "annotation_evidence_id_unverified" for item in first_result["qc_issues"]))
        second = self.run_renderer(target)
        self.assertEqual(second.returncode, 0, second.stderr)
        second_card = self.load_output()["evidence_cards"][0]
        self.assertTrue(second_card["annotation_applied"])
        self.assertEqual(second_card["decision"], "include")

    def test_record_key_annotation_is_safe_on_first_run(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-RECORD-KEY-ANNOTATION"))
        write_json(target / "crossref.json", raw_snapshot())
        write_json(target / "candidates.json", {"format": "evidence-candidates-v1", "candidates": [
            candidate_record(record_key="stable-record-key"),
        ]})
        write_json(target / "annotations.json", [{"record_key": "stable-record-key", "decision": "exclude",
                                                   "screening_reason": "specific", "relevance_reason": "specific"}])
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self.load_output()["evidence_cards"][0]["decision"], "exclude")

    def test_unmerged_and_not_merged_names_never_classify_merged(self):
        for filename in ("unmerged.json", "not-merged.json"):
            with self.subTest(filename=filename):
                target = self.root / filename.replace(".json", "")
                write_json(target / "case.json", basic_case("SYNTHETIC-NEGATED-MERGED"))
                write_json(target / "crossref.json", raw_snapshot())
                write_json(target / filename, {"format": "evidence-merged-v1", "records": [candidate_record()]})
                completed = self.run_renderer(target, output_name=filename.replace(".json", "") + "-out")
                self.assertEqual(completed.returncode, 0, completed.stderr)
                result = json.loads((self.root / (filename.replace(".json", "") + "-out") / "result.json").read_text(encoding="utf-8"))
                self.assertEqual(result["input_mode"], "candidates_unmerged")
                self.assertEqual(result["evidence_cards"][0]["identity_status"], "unmerged_input")

    def test_format_and_schema_outrank_merged_filename_fallback(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-FORMAT-PRIORITY"))
        write_json(target / "crossref.json", raw_snapshot())
        write_json(target / "merged.json", {"format": "evidence-candidates-v1", "records": [candidate_record()]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self.load_output()["input_mode"], "candidates_unmerged")

    def test_source_locator_association_is_mandatory(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-SOURCE-LOCATOR-MISMATCH"))
        write_json(target / "crossref.json", raw_snapshot())
        write_json(target / "other.json", {"unrelated": [{"title": "other"}]})
        record = candidate_record(pointer="/unrelated/0")
        record["provenance"][0]["raw_locator"]["file"] = "other.json"
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1",
            "sources": [{"source_id": "crossref", "snapshot": "crossref.json"}],
            "queries": [{"source_id": "crossref", "query_id": "q", "text": "synthetic query"}],
            "candidates": [record],
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        card = self.load_output()["evidence_cards"][0]
        self.assertNotEqual(card["provenance"][0]["locator_status"], "verified")
        self.assertIn("source_locator_mismatch", self.load_output("qc_manifest.json")["checks"]["source_locator_associations"]["items"][0]["code"])

    def test_unassociated_registered_source_cannot_verify_locator(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-NO-SOURCE-ASSOCIATION"))
        write_json(target / "crossref.json", {"message": {"items": [{"title": ["raw"]}]},
                                               "source_id": "other", "query_id": "q"})
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1", "sources": [{"source_id": "crossref"}],
            "queries": [{"source_id": "crossref", "query_id": "q", "text": "q"}],
            "candidates": [candidate_record()],
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        issues = self.load_output()["qc_issues"]
        self.assertTrue(any(item["code"] == "source_locator_mismatch" for item in issues))

    def test_nonexistent_disk_pointer_fails(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-MISSING-POINTER"))
        write_json(target / "crossref.json", raw_snapshot())
        write_json(target / "candidates.json", {"format": "evidence-candidates-v1", "candidates": [
            candidate_record(pointer="/message/items/99"),
        ]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(self.load_output()["evidence_cards"][0]["provenance"][0]["locator_status"], "dangling")

    def test_response_wrappers_preserve_metadata_and_response_pointers(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-RESPONSE-WRAPPERS"))
        write_json(target / "crossref.json", {"response": {
            "source_id": "crossref", "query_id": "q-c", "query": "wrapped crossref",
            "message": {"items": [{"title": ["Wrapped Crossref"]}]},
        }})
        write_json(target / "europepmc.json", {"response": {
            "metadata": {"source_id": "europepmc", "query_id": "q-e", "query": "wrapped epmc"},
            "resultList": {"result": [{"title": "Wrapped Europe PMC", "id": "S1"}]},
        }})
        write_json(target / "publisher.json", {"format": "evidence-publisher-v1", "response": {
            "metadata": {"source_id": "publisher", "query_id": "q-p", "query": "wrapped publisher"},
            "records": [{"title": "Wrapped publisher"}],
        }})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        cards = self.load_output()["evidence_cards"]
        self.assertEqual(len(cards), 3)
        for card in cards:
            self.assertTrue(card["provenance"][0]["raw_locator"]["json_pointer"].startswith("/response/"))
            self.assertEqual(card["provenance"][0]["locator_status"], "verified")
        raw_disk = (target / "crossref.json").read_text(encoding="utf-8")
        self.assertNotIn("_adapter", raw_disk)

    def test_missing_raw_query_is_not_guessed_from_global_registration(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-NO-QUERY-GUESS"))
        write_json(target / "crossref.json", {"source_id": "crossref", "message": {"items": [{"title": ["raw"]}]}})
        write_json(target / "queries.json", {"queries": [{"source_id": "crossref", "query_id": "only", "text": "only"}]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertTrue(any(item["code"] == "missing_query" for item in self.load_output()["qc_issues"]))

    def test_query_registry_is_scoped_by_source_and_detects_real_conflicts(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-QUERY-SCOPE"))
        write_json(target / "crossref.json", {"source_id": "crossref", "query_id": "shared", "query": "one",
                                               "message": {"items": [{"title": ["one"]}]}})
        write_json(target / "publisher.json", {"format": "evidence-publisher-v1", "source_id": "publisher",
                                                "query_id": "shared", "query": "two", "records": [{"title": "two"}]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(sum(len(source["queries"]) for source in self.load_output()["sources"]), 2)
        # A second definition for the same (source, query) with different text is an error.
        write_json(target / "conflict.json", {"queries": [{"source_id": "crossref", "query_id": "shared", "text": "different"}]})
        conflicted = self.run_renderer(target)
        self.assertEqual(conflicted.returncode, 2, conflicted.stderr)
        self.assertTrue(any(item["code"] == "query_registration_conflict" for item in self.load_output()["qc_issues"]))

    def test_process_extensions_ledger_views_and_hash_scope(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-PROCESS-LEDGER", fields=[
            "evidence_cards", "process_ledger", "process_ledger_name",
        ]))
        write_json(target / "crossref.json", raw_snapshot())
        record = candidate_record(references=[{"evidence_id": "E001"}], reference_assertions=[{"kind": "supports"}],
                                  citation_edges=[{"from": "E001", "to": "E001"}], ranking={"rank": 1},
                                  score=0.75, conflicts=[{"kind": "synthetic"}], screening_history=[{"decision": "pending"}],
                                  import_status="imported", iterations=[{"iteration": 1}], change_records=[{"change": "added"}])
        write_json(target / "candidates.json", {
            "format": "evidence-candidates-v1", "candidates": [record],
            "reference_graph": {"nodes": ["E001"], "edges": []},
            "query_ledger": [{"source_id": "crossref", "query_id": "q", "iteration": 1}],
            "iterations": [{"iteration": 1, "action": "incremental"}],
            "quality_state": {"status": "reviewed"}, "import_state": {"status": "complete"},
        })
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = self.load_output()
        ledger = self.load_output("process_ledger.json")
        self.assertEqual(ledger["reference_graph"][0]["value"]["nodes"], ["E001"])
        self.assertEqual(ledger["iterations"][0]["value"][0]["action"], "incremental")
        self.assertEqual(result["evidence_cards"][0]["extensions"]["ranking"], {"rank": 1})
        self.assertTrue(ledger["raw_locators"])
        for name in ("evidence_explorer.html", "evidence_explorer.md"):
            text = (self.root / "output" / name).read_text(encoding="utf-8")
            self.assertIn("Process ledger", text)
            self.assertIn("reference_graph", text)
        self.assertIn("process_ledger.json", self.load_output("render_manifest.json")["output_sha256"])
        self.assertIn("process_ledger.json", self.load_output("qc_manifest.json")["output_sha256"])
        self.assertIn("process_ledger.json", result["artifacts"])
        self.assertEqual(result["process_ledger"], ledger)

    def test_ambiguous_state_files_require_case_or_cli_active_material(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-ACTIVE-MATERIAL"))
        write_json(target / "crossref.json", raw_snapshot())
        for filename, title, eid in (("baseline.json", "Baseline", "E010"), ("current.json", "Current", "E020")):
            write_json(target / filename, {"format": "evidence-merged-v1", "records": [
                candidate_record(title, evidence_id=eid, identity_id=title.lower()),
            ]})
        ambiguous = self.run_renderer(target)
        self.assertEqual(ambiguous.returncode, 2, ambiguous.stderr)
        result = self.load_output()
        self.assertEqual(result["input_mode"], "ambiguous_unselected")
        self.assertEqual(result["evidence_cards"], [])
        self.assertTrue(any(item["code"] == "ambiguous_active_materials" for item in result["qc_issues"]))
        case = basic_case("SYNTHETIC-ACTIVE-MATERIAL", active_materials=["current.json"])
        write_json(target / "case.json", case)
        selected = self.run_renderer(target)
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual([card["title"] for card in self.load_output()["evidence_cards"]], ["Current"])
        cli_selected = self.run_renderer(target, extra_args=["--material", "baseline.json"])
        self.assertEqual(cli_selected.returncode, 0, cli_selected.stderr)
        self.assertEqual([card["title"] for card in self.load_output()["evidence_cards"]], ["Baseline"])

    def test_public_document_and_filename_aliases_resolve(self):
        target = self.root / "input"
        fields = ["evidence_cards_document", "review_queue_document", "render_manifest_name",
                  "qc_manifest_name", "evidence_html_name", "evidence_markdown_name", "process_ledger"]
        write_json(target / "case.json", basic_case("SYNTHETIC-PUBLIC-ALIASES", fields=fields))
        write_json(target / "crossref.json", raw_snapshot())
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        resolutions = self.load_output()["output_contract"]
        self.assertTrue(all(item["status"] == "resolved" for item in resolutions.values()))
        self.assertEqual(resolutions["render_manifest_name"]["value"], "render_manifest.json")
        self.assertIn("cards", resolutions["evidence_cards_document"]["value"])
        self.assertIn("items", resolutions["review_queue_document"]["value"])

    def test_contract_partial_uses_mapping_source_not_field_name(self):
        target = self.root / "input"
        case = basic_case("SYNTHETIC-MAPPING-PARTIAL", fields={
            "renamed_output": {"map": {"source": "evidence_cards_document", "path": "/cards"}},
            "records": {"map": {"literal": "not evidence despite its name"}},
        })
        write_json(target / "case.json", case)
        write_json(target / "candidates.json", {"format": "evidence-candidates-v1", "candidates": [
            {"title": "No provenance", "decision": "include", "screening_reason": "x", "relevance_reason": "x"},
        ]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        resolutions = self.load_output()["output_contract"]
        self.assertEqual(resolutions["renamed_output"]["status"], "partial")
        self.assertEqual(resolutions["records"]["status"], "resolved")

    def test_no_records_makes_custom_evidence_mapping_partial(self):
        target = self.root / "input"
        case = basic_case("SYNTHETIC-NO-RECORDS-MAPPING", fields={"custom": {"map": "evidence_cards_document"}})
        write_json(target / "case.json", case)
        write_json(target / "crossref.json", raw_snapshot(items=[]))
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        result = self.load_output()
        self.assertEqual(result["output_contract"]["custom"]["status"], "partial")
        self.assertTrue(any(item["code"] == "no_evidence_records" for item in self.load_output("qc_manifest.json")["issues"]))

    def test_annotation_priority_warning_path_count_and_card_source(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-ANNOTATION-PRIORITY"))
        write_json(target / "crossref.json", raw_snapshot())
        write_json(target / "candidates.json", {"format": "evidence-candidates-v1", "candidates": [
            candidate_record(evidence_id="E001"),
        ]})
        write_json(target / "annotations.json", [{"evidence_id": "E001", "decision": "exclude",
                                                   "screening_reason": "input", "relevance_reason": "input"}])
        write_json(self.root / "work" / "annotations.json", [{"evidence_id": "E001", "decision": "include",
                                                               "screening_reason": "work", "relevance_reason": "work"}])
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = self.load_output()
        card = result["evidence_cards"][0]
        self.assertEqual(card["decision"], "include")
        self.assertEqual(card["annotation_source"], "work/annotations.json")
        self.assertEqual(card["annotation_index"], 0)
        self.assertEqual(result["annotation_audit"]["selected_count"], 1)
        self.assertTrue(any(item["code"] == "annotation_sources_coexist" for item in result["qc_issues"]))
        write_json(target / "explicit.json", [{"evidence_id": "E001", "decision": "pending"}])
        explicit = self.run_renderer(target, extra_args=["--annotations", target / "explicit.json"])
        self.assertEqual(explicit.returncode, 0, explicit.stderr)
        explicit_result = self.load_output()
        self.assertEqual(explicit_result["evidence_cards"][0]["decision"], "pending")
        self.assertEqual(explicit_result["evidence_cards"][0]["annotation_source"], "explicit.json")
        self.assertEqual(len(explicit_result["annotation_audit"]["available_paths"]), 3)

    def test_invalid_contract_item_is_exit_three_with_result_hash(self):
        target = self.root / "input"
        write_json(target / "case.json", {"case_id": "SYNTHETIC-INVALID-CONTRACT-ITEM",
                                           "output_contract": ["evidence_cards", {"type": "object"}]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 3, completed.stderr)
        state = json.loads((self.root / "work" / "run_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["exit_code"], 3)
        self.assertEqual(state["result_sha256"], hashlib.sha256((self.root / "output" / "result.json").read_bytes()).hexdigest())

    def test_locator_escape_is_exit_three_with_result_hash(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-LOCATOR-ESCAPE"))
        write_json(target / "crossref.json", raw_snapshot())
        record = candidate_record()
        record["provenance"][0]["raw_locator"] = {"file": "../outside.json", "json_pointer": "/x"}
        write_json(target / "candidates.json", {"format": "evidence-candidates-v1", "candidates": [record]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 3, completed.stderr)
        state = json.loads((self.root / "work" / "run_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["result_sha256"], hashlib.sha256((self.root / "output" / "result.json").read_bytes()).hexdigest())

    def test_markdown_dynamic_escaping_and_case_locale(self):
        target = self.root / "input"
        write_json(target / "case.json", basic_case("SYNTHETIC-MD-<LANG>", locale="zh-CN"))
        write_json(target / "crossref.json", raw_snapshot())
        hostile = '<script>alert("x")</script>\n# injected *bold* [link](https://invalid.example)'
        write_json(target / "candidates.json", {"format": "evidence-candidates-v1", "candidates": [
            candidate_record(title=hostile, screening_reason="line1\nline2 <b>raw</b>"),
        ]})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        markdown = (self.root / "output" / "evidence_explorer.md").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", markdown)
        self.assertNotIn('<script>alert("x")</script>', markdown)
        self.assertNotIn("\n# injected", markdown)
        self.assertIn("\\*bold\\*", markdown)
        html = (self.root / "output" / "evidence_explorer.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="zh-CN">', html)
        self.assertNotIn('<script>alert("x")</script>', html)
        self.assertIn("&lt;script&gt;", html)

    def test_missing_contract_fails_with_exit_three(self):
        target = self.root / "input"
        write_json(target / "case.json", {"case_id": "SYNTHETIC-BAD-CONTRACT"})
        completed = self.run_renderer(target)
        self.assertEqual(completed.returncode, 3, completed.stderr)
        result = self.load_output()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["contract_status"], "failed")
        self.assertEqual(self.load_output("qc_manifest.json")["run_status"], "contract_failed")
        state = json.loads((self.root / "work" / "run_state.json").read_text(encoding="utf-8"))
        actual_hash = hashlib.sha256((self.root / "output" / "result.json").read_bytes()).hexdigest()
        self.assertEqual(state["result_sha256"], actual_hash)


if __name__ == "__main__":
    unittest.main(verbosity=2)
