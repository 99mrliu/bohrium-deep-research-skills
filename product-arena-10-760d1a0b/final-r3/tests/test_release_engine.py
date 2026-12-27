#!/usr/bin/env python3
"""End-to-end regressions for the two minimal final-r3 corrections."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class ReleaseRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        configured = os.environ.get("GRAPH_RELEASE_ENGINE")
        if configured:
            cls.engine = Path(configured).resolve()
        else:
            test_root = Path(__file__).resolve().parents[1]
            local = test_root / "scripts" / "release_engine.py"
            workspace = test_root / "skill" / "scripts" / "release_engine.py"
            cls.engine = local if local.is_file() else workspace
        cls.skill_dir = cls.engine.parent.parent
        cls.synthetic = cls.skill_dir / "examples" / "synthetic"
        cls.tmp_root = Path(os.environ.get("GRAPH_TEST_TMP", "")) if os.environ.get("GRAPH_TEST_TMP") else None
        if cls.tmp_root:
            cls.tmp_root.mkdir(parents=True, exist_ok=True)

    def run_release(self, mutate) -> tuple[subprocess.CompletedProcess, dict, dict]:
        with tempfile.TemporaryDirectory(prefix="case-", dir=self.tmp_root) as temporary:
            case = Path(temporary)
            input_dir = case / "input"
            work = case / "work"
            output = case / "output"
            input_dir.mkdir()
            for source in (self.synthetic / "input").iterdir():
                if source.is_file():
                    (input_dir / source.name).write_bytes(source.read_bytes())
            initialized = subprocess.run(
                [sys.executable, str(self.engine), "init", "--input-dir", str(input_dir),
                 "--work-dir", str(work), "--output-dir", str(output)],
                text=True, capture_output=True,
            )
            self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
            documents = {}
            for name in ("base_graph.json", "incoming.json", "decisions.json", "queries.json"):
                documents[name] = copy.deepcopy(load_json(self.synthetic / "agent" / name))
            mutate(documents)
            for name, document in documents.items():
                write_json(work / name, document)
            completed = subprocess.run(
                [sys.executable, str(self.engine), "release", "--work-dir", str(work),
                 "--output-dir", str(output)],
                text=True, capture_output=True,
            )
            result = load_json(output / "result.json")
            gates = load_json(output / "quality_gates.json")
            return completed, result, gates

    @staticmethod
    def gate(gates: dict, gate_id: str) -> dict:
        return next(check for check in gates["checks"] if check["id"] == gate_id)

    @staticmethod
    def move_sample_identity_to_top_level(document: dict, sample_id: str) -> None:
        node = next(node for node in document["nodes"] if node["id"] in {"B_SAMPLE_ABX", "I_SAMPLE_ABX"})
        node["attributes"] = {"sample_id": sample_id}
        node["source_attributes"] = [
            record for record in node.get("source_attributes", [])
            if "sample_id" not in record.get("attributes", {})
        ]

    @staticmethod
    def merge_sample_with_evidence(documents: dict) -> None:
        decision = next(item for item in documents["decisions.json"]["decisions"]
                        if item["incoming_node_id"] == "I_SAMPLE_ABX")
        decision.update({
            "action": "merge",
            "target_id": "B_SAMPLE_ABX",
            "rationale": "Synthetic regression: compare the explicit physical specimen identities before merging.",
        })

    def test_valid_good_case_still_completes(self) -> None:
        completed, result, gates = self.run_release(lambda documents: None)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(gates["all_passed"])

    def test_conflicting_top_level_identity_blocks_merge(self) -> None:
        def mutate(documents: dict) -> None:
            self.move_sample_identity_to_top_level(documents["base_graph.json"], "A-17")
            self.move_sample_identity_to_top_level(documents["incoming.json"], "B-04")
            self.merge_sample_with_evidence(documents)

        completed, result, gates = self.run_release(mutate)
        self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(self.gate(gates, "all_incoming_nodes_dispositioned")["passed"])

    def test_matching_top_level_identity_still_allows_merge(self) -> None:
        def mutate(documents: dict) -> None:
            self.move_sample_identity_to_top_level(documents["base_graph.json"], "A-17")
            self.move_sample_identity_to_top_level(documents["incoming.json"], "A-17")
            self.merge_sample_with_evidence(documents)

        completed, result, gates = self.run_release(mutate)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(gates["all_passed"])

    def test_cross_kind_identifier_collision_is_rejected(self) -> None:
        def mutate(documents: dict) -> None:
            baseline = documents["base_graph.json"]
            edge = next(item for item in baseline["edges"] if item["id"] == "B_EDGE_EFFECT")
            edge["id"] = "B_METHOD_CALORX"
            incoming_effect = next(item for item in documents["incoming.json"]["edges"]
                                   if item.get("conflicts_with"))
            incoming_effect["conflicts_with"] = ["B_METHOD_CALORX"]

        completed, result, gates = self.run_release(mutate)
        self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(self.gate(gates, "dangling_edges")["passed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
