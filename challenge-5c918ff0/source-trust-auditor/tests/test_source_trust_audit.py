#!/usr/bin/env python3
"""Regression tests for source-trust-auditor; all fixtures are synthetic."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "source_trust_audit.py"
SPEC = importlib.util.spec_from_file_location("source_trust_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def json_pointer(document, pointer):
    if pointer == "":
        return document
    assert pointer.startswith("/"), pointer
    value = document
    for token in pointer[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


class SourceTrustAuditTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="synthetic-source-trust-test-")
        self.base = Path(self._tmp.name)
        self.input = self.base / "input"
        self.input.mkdir()
        self.work = self.base / "work"
        self.output = self.base / "output"
        (self.input / "snapshots").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def put_json(self, relative, value):
        path = self.input / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def configure(self, sources, documents, contract=None, contract_map=None):
        self.put_json("sources.json", {"sources": sources})
        for relative, document in documents.items():
            self.put_json(relative, document)
        case = {"case_id": "SYNTHETIC-REGRESSION", "synthetic_example": True}
        if contract is not None:
            case["output_contract"] = contract
        if contract_map is not None:
            case["contract_map"] = contract_map
        self.put_json("case.json", case)

    def run_audit(self, extra=(), expected=(0, 2)):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        command = [os.fsdecode(Path(os.sys.executable)), str(SCRIPT), "--input", str(self.input),
                   "--work", str(self.work), "--output", str(self.output), *map(str, extra)]
        completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
        self.assertIn(completed.returncode, expected, completed.stdout + completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        return completed.returncode, result

    def observations(self):
        return [json.loads(line) for line in (self.output / "evidence_observations.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_reference_graph_all_adapters_and_contract_builtins(self):
        crossref = {"message": {"items": [
            {"DOI": "10.9999/synthetic.target", "pmid": "123456", "title": ["Synthetic Target"],
             "author": [{"given": "Tara", "family": "Target"}], "issued": {"date-parts": [[2020]]}},
            {"DOI": "10.9999/synthetic.source", "title": ["Completely Different Delta 271"],
             "issued": {"date-parts": [[2021]]}, "reference": [
                 {"DOI": "10.9999/synthetic.target"},
                 {"DOI": "10.9999/synthetic.absent"}]},
        ]}}
        europe = {"resultList": {"result": [{
            "pmid": "223456", "doi": "10.9999/synthetic.epmc", "title": "Unique Omega Bibliography 773",
            "pubYear": "2022", "referenceList": {"references": [{"source": "MED", "id": "123456"}]}
        }]}}
        publisher = (ROOT / "examples/input/snapshots/publisher.html").read_text(encoding="utf-8")
        publisher = publisher.replace("10.9999/synthetic.alpha", "10.9999/synthetic.pub")
        publisher = publisher.replace("doi:10.9999/synthetic.beta", "doi:10.9999/synthetic.target")
        (self.input / "snapshots/publisher.html").write_text(publisher, encoding="utf-8")
        sources = [
            {"source_id": "crossref", "adapter": "crossref", "path": "snapshots/crossref.json"},
            {"source_id": "europe", "adapter": "europepmc", "path": "snapshots/europe.json"},
            {"source_id": "publisher", "adapter": "publisher", "path": "snapshots/publisher.html"},
        ]
        contract = {"properties": {"reference_total": {"type": "integer"}, "graph_file": {"type": "string"}}}
        mapping = {"reference_total": "reference_count", "graph_file": "artifacts.reference_graph"}
        self.configure(sources, {"snapshots/crossref.json": crossref, "snapshots/europe.json": europe}, contract, mapping)
        code, result = self.run_audit()
        self.assertEqual(code, 0, result.get("uncertainty"))
        graph = json.loads((self.output / "reference_graph.json").read_text(encoding="utf-8"))
        self.assertEqual(graph["summary"], {"record_nodes": 4, "unresolved_nodes": 1,
                                            "assertion_edges": 4, "resolved_edges": 3, "unresolved_edges": 1})
        self.assertEqual({edge["origin"]["adapter"] for edge in graph["edges"]}, {"crossref", "europepmc", "publisher"})
        unresolved = [node for node in graph["nodes"] if node["kind"] == "unresolved_reference"]
        self.assertEqual(unresolved[0]["target_identifiers"]["doi"], ["10.9999/synthetic.absent"])
        self.assertTrue(all(edge["citation_status"] == "unverified_source_assertion" for edge in graph["edges"]))
        records = json.loads((self.output / "records.json").read_text(encoding="utf-8"))["records"]
        for node in (node for node in graph["nodes"] if node["kind"] == "record"):
            record = next(row for row in records if row["record_id"] == node["record_id"])
            self.assertEqual(node["content_hash"], record["content_hash"])
            self.assertEqual(graph["record_content_hashes"][record["record_id"]], record["content_hash"])
        self.assertEqual(result["reference_total"], 4)
        self.assertEqual(result["graph_file"], "reference_graph.json")
        self.assertEqual(result["artifacts"]["reference_graph"], "reference_graph.json")
        self.assertIn("reference_graph.json", (self.output / "report.md").read_text(encoding="utf-8"))

    def test_string_wrapper_and_root_pointers_resolve_per_origin(self):
        work = {"DOI": "10.9999/synthetic.wrapper", "title": ["Synthetic Wrapper"],
                "author": [{"given": "Wendy", "family": "Wrapper"}], "issued": {"date-parts": [[2024]]}}
        wrapped = {"response": json.dumps({"message": {"items": [work]}})}
        self.configure([{"source_id": "wrapped", "adapter": "crossref", "path": "snapshots/wrapped.json"}],
                       {"snapshots/wrapped.json": wrapped})
        self.run_audit()
        obs = self.observations()[0]
        self.assertEqual(obs["record_pointer"], "/message/items/0")
        self.assertEqual(obs["wrapper_pointer"], "/response")
        parsed_response = json.loads(wrapped["response"])
        for evidence_list in obs["fields"].values():
            for evidence in evidence_list:
                origin = evidence["origin"]
                self.assertEqual(origin["wrapper_pointer"], "/response")
                self.assertEqual(json_pointer(parsed_response, origin["field_pointer"]), evidence["raw_value"])
        self.assertEqual(json_pointer(wrapped, obs["wrapper_pointer"]), wrapped["response"])

        self.put_json("snapshots/root.json", work)
        self.put_json("sources.json", {"sources": [{"source_id": "root", "adapter": "crossref", "path": "snapshots/root.json"}]})
        self.run_audit()
        root_obs = self.observations()[0]
        self.assertEqual(root_obs["record_pointer"], "")
        self.assertIs(json_pointer(work, root_obs["record_pointer"]), work)
        for evidence_list in root_obs["fields"].values():
            for evidence in evidence_list:
                self.assertEqual(json_pointer(work, evidence["origin"]["field_pointer"]), evidence["raw_value"])

    def test_europepmc_venue_fallback_and_publisher_property_locators(self):
        europe = {"resultList": {"result": [
            {"pmid": "333333", "title": "Synthetic Abbreviation", "journalInfo": {"journal": {"medlineAbbreviation": "Synth Abbrev"}}},
            {"pmid": "444444", "title": "Synthetic Venue Fallback", "journalInfo": {}, "journalTitle": "Synthetic Full Venue"},
        ]}}
        self.configure([{"source_id": "europe", "adapter": "europepmc", "path": "snapshots/europe.json"}],
                       {"snapshots/europe.json": europe})
        self.run_audit()
        for obs, work in zip(self.observations(), europe["resultList"]["result"]):
            evidence = obs["fields"]["journal"][0]
            self.assertEqual(json_pointer(europe, evidence["origin"]["field_pointer"]), evidence["raw_value"])
        html = """<html><head><meta property='citation_title' content='Synthetic Property Title'>
        <meta property='citation_doi' content='10.9999/synthetic.property'></head></html>"""
        (self.input / "snapshots/property.html").write_text(html, encoding="utf-8")
        self.put_json("sources.json", {"sources": [{"source_id": "property", "adapter": "publisher", "path": "snapshots/property.html"}]})
        self.run_audit()
        obs = self.observations()[0]
        origins = [row["origin"] for rows in obs["fields"].values() for row in rows]
        self.assertTrue(origins)
        parser = MODULE.MetaParser()
        parser.feed(html)
        for origin in origins:
            locator = origin["field_pointer"]
            self.assertIn("@property=", locator)
            match = re.search(r"\[([\d,]+)\]", locator)
            indexes = [int(value) for value in match.group(1).split(",")] if match else []
            for index in indexes:
                self.assertEqual(parser.meta[index].get("property"), re.search(r"@property='([^']+)'", locator).group(1))

    def test_contract_missing_field_or_select_key_is_unresolved(self):
        document = {"observations": [{"identifiers": {"doi": "10.9999/synthetic.map"},
                                      "fields": {"title": "Synthetic Mapping"}, "dates": {"year": "2024"}}]}
        for mode, expression in (("field", {"from": "records", "field": "absent"}),
                                 ("select", {"from": "records", "select": ["record_id", "absent"]})):
            with self.subTest(mode=mode):
                self.configure([{"source_id": "valid", "adapter": "observations", "path": "snapshots/valid.json"}],
                               {"snapshots/valid.json": document},
                               {"properties": {"mapped": {"type": "array"}}}, {"mapped": expression})
                code, result = self.run_audit()
                self.assertEqual(code, 2)
                self.assertEqual(result["mapped"]["status"], "unresolved")
                self.assertIn("mapped", result["output_contract"]["unresolved_fields"])
                self.assertTrue(result["partial_reasons"])

    def test_simple_schema_preserves_title_and_type_field_names(self):
        self.configure([], {}, {"title": {"type": "string"}, "type": {"type": "string"}})
        # An explicit manifest prevents auto-discovery; no-source recovery is intentional.
        code, result = self.run_audit()
        self.assertEqual(code, 2)
        self.assertIn("title", result["output_contract"]["required_fields"])
        self.assertIn("type", result["output_contract"]["required_fields"])

    def test_ada_lin_and_lin_a_fuzzy_merge_without_doi(self):
        document = {"observations": [
            {"fields": {"title": "Synthetic Author Alias Study", "authors": [{"fullName": "Lin A", "given": "Ada", "family": "Lin"}]},
             "dates": {"publication_year": "2025"}},
            {"fields": {"title": "Synthetic Author Alias Study", "authors": ["Lin A"]},
             "dates": {"publication_year": "2025"}},
        ]}
        self.configure([{"source_id": "authors", "adapter": "observations", "path": "snapshots/authors.json"}],
                       {"snapshots/authors.json": document})
        code, result = self.run_audit()
        self.assertEqual(code, 0, result.get("uncertainty"))
        self.assertEqual(result["summary"]["record_count"], 1)
        candidate = json.loads((self.output / "candidates.json").read_text(encoding="utf-8"))["identity_candidates"][0]
        self.assertEqual(candidate["decision"], "auto_merged")
        self.assertGreaterEqual(candidate["author_similarity"], 0.9)
        normalized = self.observations()[0]["fields"]["authors"][0]["normalized_value"][0]
        self.assertEqual(normalized["full_name"], "Ada Lin")
        self.assertEqual(normalized["raw_full_name"], "Lin A")

    def test_complete_link_still_blocks_cross_cluster_author_conflict(self):
        document = {"observations": [
            {"fields": {"title": "Synthetic Complete Link Study", "authors": ["Ada Lin"]}, "dates": {"publication_year": "2025"}},
            {"fields": {"title": "Synthetic Complete Link Study"}, "dates": {"publication_year": "2025"}},
            {"fields": {"title": "Synthetic Complete Link Study", "authors": ["Zoe Other"]}, "dates": {"publication_year": "2025"}},
        ]}
        self.configure([{"source_id": "complete", "adapter": "observations", "path": "snapshots/complete.json"}],
                       {"snapshots/complete.json": document})
        code, result = self.run_audit()
        self.assertEqual(code, 2)
        self.assertEqual(result["summary"]["record_count"], 2)
        reviews = json.loads((self.output / "review_queue.json").read_text(encoding="utf-8"))["review_queue"]
        self.assertIn("transitive_chain_risk", {row["kind"] for row in reviews})

    def test_bad_source_spec_and_non_dict_records_do_not_block_valid_record(self):
        document = {"message": {"items": [
            {"DOI": "10.9999/synthetic.valid", "title": ["Synthetic Valid Record"]},
            42,
            "synthetic malformed record",
        ]}}
        sources = [{"source_id": "bad_path", "adapter": "crossref", "path": ["not", "a", "path"]},
                   {"source_id": "partially_valid", "adapter": "crossref", "path": "snapshots/partial.json"}]
        self.configure(sources, {"snapshots/partial.json": document})
        code, result = self.run_audit()
        self.assertEqual(code, 2)
        self.assertEqual(result["summary"]["record_count"], 1)
        codes = {row["code"] for row in result["uncertainty"]}
        self.assertIn("invalid_source_spec", codes)
        self.assertIn("malformed_source_record", codes)
        source = next(row for row in result["sources"] if row["source_id"] == "partially_valid")
        self.assertEqual(source["status"], "partial")
        self.assertEqual(source["observation_count"], 1)
        self.assertTrue(result["partial_reasons"])

    def test_every_partial_checkpoint_has_reasons(self):
        args = types.SimpleNamespace(input=str(self.input), work=str(self.work), output=str(self.output),
                                     case_id="SYNTHETIC-CHECKPOINT", contract_map=None, source=None)
        auditor = MODULE.Auditor(args)
        self.output.mkdir()
        for phase in ("initialized_partial", "ingested_partial", "merged_partial", "failed_partial"):
            with self.subTest(phase=phase):
                auditor.checkpoint(phase)
                result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
                self.assertEqual(result["status"], "partial")
                self.assertTrue(result["partial_reasons"])

    def test_incremental_alias_inherits_record_id_and_source_absence_is_explicit(self):
        primary = {"observations": [{"fields": {"title": "Synthetic Identifier Enrichment", "authors": ["Ada Lin"]},
                                     "dates": {"publication_year": "2025"}}]}
        secondary = {"observations": [{"identifiers": {"doi": "10.9999/synthetic.secondary"},
                                       "fields": {"title": "Synthetic Secondary"}}]}
        sources = [{"source_id": "primary", "adapter": "observations", "path": "snapshots/primary.json"},
                   {"source_id": "secondary", "adapter": "observations", "path": "snapshots/secondary.json"}]
        self.configure(sources, {"snapshots/primary.json": primary, "snapshots/secondary.json": secondary})
        self.run_audit()
        old_id = json.loads((self.output / "records.json").read_text(encoding="utf-8"))["records"]
        old_primary_id = next(row["record_id"] for row in old_id if row["fields"]["title"]["selected_value"] == "Synthetic Identifier Enrichment")
        old_observation_id = self.observations()[0]["observation_id"]
        primary["observations"][0]["identifiers"] = {"doi": "10.9999/synthetic.enriched"}
        self.put_json("snapshots/primary.json", primary)
        _, second = self.run_audit()
        records = json.loads((self.output / "records.json").read_text(encoding="utf-8"))["records"]
        enriched = next(row for row in records if row["fields"]["title"]["selected_value"] == "Synthetic Identifier Enrichment")
        self.assertEqual(enriched["record_id"], old_primary_id)
        self.assertEqual(enriched["observation_ids"], [old_observation_id])
        self.assertIn(old_primary_id, second["change_log"]["records"]["changed"])
        self.assertNotIn(old_primary_id, second["change_log"]["records"]["added"])
        self.assertNotIn(old_primary_id, second["change_log"]["records"]["not_observed_in_current_input"])
        state = json.loads((self.output / "import_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["observation_aliases"][old_observation_id], old_primary_id)
        self.assertEqual(state["identifier_aliases"]["doi:10.9999/synthetic.enriched"], old_primary_id)
        self.put_json("sources.json", {"sources": sources[:1]})
        _, third = self.run_audit()
        self.assertIn("secondary", third["change_log"]["sources"]["not_observed_in_current_input"])
        self.assertIn("secondary", state["sources"])

    def test_portable_internal_paths_and_explicit_external_paths(self):
        document = {"observations": [{"identifiers": {"doi": "10.9999/synthetic.portable"},
                                      "fields": {"title": "Synthetic Portable"}}]}
        self.configure([{"source_id": "portable", "adapter": "observations", "path": "snapshots/portable.json"}],
                       {"snapshots/portable.json": document})
        self.run_audit()
        for path in self.output.iterdir():
            if path.is_file():
                self.assertNotIn(str(self.input), path.read_text(encoding="utf-8"), path.name)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["sources"][0]["source_path"], "snapshots/portable.json")
        self.assertEqual(result["sources"][0]["path_scope"], "relative_to_input_root")
        self.assertTrue(all(not value.startswith("/") for value in result["artifacts"].values()))

        external = self.base / "external.json"
        external.write_text(json.dumps(document), encoding="utf-8")
        _, external_result = self.run_audit(extra=("--source", "observations::" + str(external)))
        external_source = next(row for row in external_result["sources"] if row["source_path"] == str(external))
        self.assertEqual(external_source["path_scope"], "external_to_input_root")
        self.assertIsNone(external_source["input_relative_path"])

    def test_malformed_source_recovery_and_byte_identical_repeat(self):
        valid = {"response": json.dumps({"observations": [{"identifiers": {"doi": "10.9999/synthetic.recovery"},
                                                            "fields": {"title": "Synthetic Recovery"}}]})}
        self.configure([{"source_id": "valid", "adapter": "observations", "path": "snapshots/valid.json"},
                        {"source_id": "broken", "adapter": "crossref", "path": "snapshots/broken.json"}],
                       {"snapshots/valid.json": valid})
        (self.input / "snapshots/broken.json").write_text('{"message":', encoding="utf-8")
        code, result = self.run_audit()
        self.assertEqual(code, 2)
        self.assertEqual(result["summary"]["record_count"], 1)
        self.assertEqual(next(row for row in result["sources"] if row["source_id"] == "valid")["status"], "recognized")
        self.assertEqual(next(row for row in result["sources"] if row["source_id"] == "broken")["status"], "failed")
        self.run_audit()
        before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in self.output.iterdir() if path.is_file()}
        self.run_audit()
        after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in self.output.iterdir() if path.is_file()}
        self.assertEqual(before, after)

    def test_packaged_examples_contain_no_machine_specific_paths(self):
        for path in (ROOT / "examples").rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("/Users/liuhengshen", text, str(path.relative_to(ROOT)))
                self.assertNotIn("/tmp/sta-", text, str(path.relative_to(ROOT)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
