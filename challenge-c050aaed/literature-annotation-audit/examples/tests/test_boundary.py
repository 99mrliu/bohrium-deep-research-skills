#!/usr/bin/env python3
"""Stdlib boundary tests for the synthetic, non-official example."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

EXAMPLES = Path(__file__).resolve().parents[1]
TOOL = EXAMPLES.parent / "scripts" / "audit_library.py"


def run(*args, expected=0):
    completed = subprocess.run(["python3", str(TOOL), *map(str, args)], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"exit {completed.returncode}, expected {expected}\n{completed.stdout}\n{completed.stderr}")
    return completed


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        parent = os.environ.get("TEST_TMPDIR")
        if parent:
            Path(parent).mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.input = self.root / "input"
        self.output = self.root / "output"
        self.work = self.root / "work"
        shutil.copytree(EXAMPLES / "input", self.input)
        self.output.mkdir()
        run("inventory", "--input", self.input, "--output", self.output / "inventory.json")

    def tearDown(self):
        self.temp.cleanup()

    def test_escape_is_issue_and_source_unchanged(self):
        before = {p.relative_to(self.input).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.input.rglob("*") if p.is_file()}
        raw = {"case_id": "synthetic-nonofficial-001", "operations": [{"op_id": "escape", "op": "write_text", "target": "../escape.txt", "content": "must not escape\n"}]}
        (self.output / "raw.json").write_text(json.dumps(raw), encoding="utf-8")
        run("plan", "--input", self.input, "--inventory", self.output / "inventory.json", "--plan", self.output / "raw.json", "--output", self.output / "plan.json")
        plan = json.loads((self.output / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual([], plan["operations"])
        self.assertEqual("operation_rejected", plan["issues"][0]["code"])
        run("apply", "--input", self.input, "--work", self.work, "--plan", self.output / "plan.json", "--output-dir", self.output)
        self.assertFalse((self.root / "escape.txt").exists())
        after = {p.relative_to(self.input).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.input.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_duplicate_rule_and_hash_conflict(self):
        inventory = json.loads((self.output / "inventory.json").read_text(encoding="utf-8"))
        groups = {tuple(group["paths"]) for group in inventory["duplicates"]}
        self.assertIn(("papers/paper-copy.txt", "papers/paper.txt"), groups)
        self.assertEqual(1, len(groups))
        raw = {"operations": [{"op_id": "bad-hash", "op": "restore", "source": "backup/recovered.txt", "target": "restored/recovered.txt", "expected_source_sha256": "0" * 64}]}
        (self.output / "bad.json").write_text(json.dumps(raw), encoding="utf-8")
        run("plan", "--input", self.input, "--inventory", self.output / "inventory.json", "--plan", self.output / "bad.json", "--output", self.output / "bad-plan.json")
        plan = json.loads((self.output / "bad-plan.json").read_text(encoding="utf-8"))
        self.assertEqual([], plan["operations"])
        self.assertIn("expected hash", plan["issues"][0]["message"])

    def test_json_patch_replay_is_idempotent(self):
        metadata = self.input / "metadata.json"
        original = b'{"item":{"status":"active"}}\n'
        metadata.write_bytes(original)
        run("inventory", "--input", self.input, "--output", self.output / "inventory.json")
        raw = {"operations": [{
            "op_id": "patch", "op": "json_patch", "target": "metadata.json",
            "expected_target_sha256": hashlib.sha256(original).hexdigest(),
            "updates": [{"path": ["item", "status"], "expected": "active", "value": "recovered"}],
        }]}
        (self.output / "patch.json").write_text(json.dumps(raw), encoding="utf-8")
        run("plan", "--input", self.input, "--inventory", self.output / "inventory.json", "--plan", self.output / "patch.json", "--output", self.output / "patch-plan.json")
        run("apply", "--input", self.input, "--work", self.work, "--plan", self.output / "patch-plan.json", "--output-dir", self.output)
        target = self.work / "repaired_library" / "metadata.json"
        first = target.read_bytes()
        completed = run("apply", "--input", self.input, "--work", self.work, "--plan", self.output / "patch-plan.json", "--output-dir", self.output)
        self.assertEqual(first, target.read_bytes())
        self.assertIn('"replayed": true', completed.stdout)
        self.assertEqual(original, metadata.read_bytes())

    def test_overwrite_rollback_restores_exact_bytes(self):
        source = self.input / "drafts" / "v1.txt"
        original = source.read_bytes()
        raw = {"operations": [{
            "op_id": "overwrite", "op": "write_text", "target": "drafts/v1.txt",
            "content": "Synthetic replacement for rollback testing.\n",
            "expected_target_sha256": hashlib.sha256(original).hexdigest(),
        }]}
        (self.output / "overwrite.json").write_text(json.dumps(raw), encoding="utf-8")
        run("plan", "--input", self.input, "--inventory", self.output / "inventory.json", "--plan", self.output / "overwrite.json", "--output", self.output / "overwrite-plan.json")
        run("apply", "--input", self.input, "--work", self.work, "--plan", self.output / "overwrite-plan.json", "--output-dir", self.output)
        changed = self.work / "repaired_library" / "drafts" / "v1.txt"
        self.assertNotEqual(original, changed.read_bytes())
        run("rollback", "--work", self.work, "--manifest", self.output / "recovery_manifest.json", "--output", self.output / "rollback.json")
        self.assertEqual(original, changed.read_bytes())
        self.assertEqual(original, source.read_bytes())
        report = json.loads((self.output / "rollback.json").read_text(encoding="utf-8"))
        self.assertEqual("complete", report["status"])


if __name__ == "__main__":
    unittest.main()
