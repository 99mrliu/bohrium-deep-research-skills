#!/usr/bin/env python3
"""End-to-end failure reproductions for graph-release-gate (synthetic inputs only)."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "release_engine.py"
SYNTHETIC = ROOT / "examples" / "synthetic"


class ReleaseRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="graph-release-gate-tests-")
        cls.root = Path(cls.temporary.name)
        cls.good = cls.root / "good"
        cls.run_command(
            "init", "--input-dir", SYNTHETIC / "input",
            "--work-dir", cls.good / "work", "--output-dir", cls.good / "output",
        )
        for name in ("base_graph", "incoming", "decisions", "queries"):
            shutil.copy2(SYNTHETIC / "agent" / f"{name}.json", cls.good / "work" / f"{name}.json")
        completed = cls.run_command(
            "release", "--work-dir", cls.good / "work", "--output-dir", cls.good / "output",
        )
        if completed.returncode != 0:
            raise AssertionError(completed.stdout + completed.stderr)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    @staticmethod
    def run_command(*arguments: object) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ENGINE), *(str(value) for value in arguments)],
            text=True, capture_output=True, check=False,
        )

    def setUp(self) -> None:
        self.case = self.root / self._testMethodName
        shutil.copytree(self.good / "work", self.case / "work")

    def load(self, name: str) -> dict:
        return json.loads((self.case / "work" / f"{name}.json").read_text(encoding="utf-8"))

    def save(self, name: str, value: dict) -> None:
        (self.case / "work" / f"{name}.json").write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )

    def release(self) -> tuple[subprocess.CompletedProcess[str], dict, dict]:
        completed = self.run_command(
            "release", "--work-dir", self.case / "work", "--output-dir", self.case / "output",
        )
        result = json.loads((self.case / "output" / "result.json").read_text(encoding="utf-8"))
        gates = json.loads((self.case / "output" / "quality_gates.json").read_text(encoding="utf-8"))
        return completed, result, gates

    def assert_blocked(self, expected_gate: str) -> None:
        completed, result, gates = self.release()
        self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "partial")
        failed = {check["id"] for check in gates["checks"] if not check["passed"]}
        self.assertIn(expected_gate, failed)

    def test_cross_kind_identifier_collision_is_rejected(self) -> None:
        baseline = self.load("base_graph")
        baseline["edges"][1]["id"] = "B_METHOD_CALORX"
        self.save("base_graph", baseline)
        self.assert_blocked("dangling_edges")

    def test_missing_edge_assertion_is_rejected(self) -> None:
        baseline = self.load("base_graph")
        del baseline["edges"][1]["assertion"]
        self.save("base_graph", baseline)
        self.assert_blocked("dangling_edges")

    def test_merge_requires_node_locators_not_only_source_ids(self) -> None:
        decisions = self.load("decisions")
        decisions["decisions"][0]["evidence"][1] = {
            "source_id": "SYN-PAPER-B", "paragraph_id": "B-P2", "quote": "left ductility unchanged",
        }
        self.save("decisions", decisions)
        self.assert_blocked("all_incoming_nodes_dispositioned")

    def test_top_level_identity_attributes_are_not_ignored(self) -> None:
        baseline, incoming, decisions = self.load("base_graph"), self.load("incoming"), self.load("decisions")
        for graph in (baseline, incoming):
            sample = next(node for node in graph["nodes"] if node["id"].endswith("SAMPLE_ABX"))
            sample["attributes"] = sample["source_attributes"][0]["attributes"]
            sample["source_attributes"] = []
        sample_decision = next(item for item in decisions["decisions"] if item["incoming_node_id"] == "I_SAMPLE_ABX")
        sample_decision.update({"action": "merge", "target_id": "B_SAMPLE_ABX"})
        self.save("base_graph", baseline)
        self.save("incoming", incoming)
        self.save("decisions", decisions)
        self.assert_blocked("all_incoming_nodes_dispositioned")

    def test_conflict_records_require_valid_exact_evidence(self) -> None:
        baseline = self.load("base_graph")
        baseline["conflicts"] = [{
            "id": "C_BAD", "edge_a": "B_EDGE_EFFECT", "edge_b": "B_EDGE_SAMPLE_TREATMENT",
            "status": "coexisting_unresolved", "rationale": "Synthetic malformed conflict.",
            "evidence": [{"source_id": "SYN-PAPER-A", "paragraph_id": "A-P2", "quote": "not in the source"}],
        }]
        self.save("base_graph", baseline)
        self.assert_blocked("conflicts_not_lost")

    def test_three_empty_queries_are_not_useful_regressions(self) -> None:
        queries = self.load("queries")
        queries["queries"] = [{
            "id": f"EMPTY_{number}", "type": "find", "description": "Synthetic empty query.",
            "match": {"label_contains": f"ABSENT_{number}"}, "regression": True,
        } for number in range(1, 4)]
        self.save("queries", queries)
        self.assert_blocked("at_least_3_actual_queries")

    def test_valid_good_case_still_completes(self) -> None:
        result = json.loads((self.good / "output" / "result.json").read_text(encoding="utf-8"))
        gates = json.loads((self.good / "output" / "quality_gates.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(gates["checks"]), 12)
        self.assertTrue(all(check["passed"] for check in gates["checks"]))
        self.assertEqual(len(result["release_graph"]["conflicts"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
