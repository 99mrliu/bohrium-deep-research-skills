#!/usr/bin/env python3
"""Focused regression tests for the transactional archive main flow."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"


class ArchiveRegression(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="archive-regression-")
        self.root = Path(self.temp.name)
        self.input = self.root / "input"
        self.work = self.root / "work"
        self.output = self.root / "output"
        self.input.mkdir()
        self.work.mkdir()
        (self.input / "case.json").write_text(
            json.dumps({"case_id": "regression", "output_contract": ["manifest"]}), encoding="utf-8"
        )
        (self.input / "task.md").write_text("Archive every material file.\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def put(self, relative, content):
        path = self.input / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_script(self, name, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / name), *map(str, args)],
            text=True, capture_output=True, check=False,
        )

    def archive(self):
        return self.run_script(
            "archive.py", "--input", self.input, "--work", self.work, "--output", self.output
        )

    def verify(self):
        return self.run_script("verify.py", "--input", self.input, "--output", self.output)

    def result(self):
        return json.loads((self.output / "result.json").read_text(encoding="utf-8"))

    def issues(self):
        return json.loads((self.output / "issues.json").read_text(encoding="utf-8"))

    def test_main_flow_deterministic_and_queryable(self):
        self.put("project/report v1.txt", "old\n")
        self.put("project/report v2.txt", "new\n")
        self.put("project/copy.txt", "new\n")
        self.put("project/admin.md", "subject: project/report v2.txt\nsupersedes: project/report v1.txt\n")
        first = self.archive()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.verify().returncode, 0)
        zip_before = (self.output / "handoff.zip").read_bytes()
        second = self.archive()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.verify().returncode, 0)
        self.assertEqual((self.output / "handoff.zip").read_bytes(), zip_before)
        result = self.result()
        self.assertEqual(len(result["exact_aliases"]), 1)
        self.assertEqual(len(result["version_relations"]), 1)
        query = self.run_script("query.py", "--manifest", self.output / "manifest.jsonl", "--query", "supersedes")
        self.assertEqual(query.returncode, 0)
        self.assertGreater(json.loads(query.stdout)["match_count"], 0)

    def test_source_mutation_rejected_by_independent_verifier(self):
        source = self.put("data.txt", "original bytes\n")
        self.assertEqual(self.archive().returncode, 0)
        source.write_text("changed after archive\n", encoding="utf-8")
        verified = self.verify()
        self.assertNotEqual(verified.returncode, 0, "verifier accepted a changed source")
        self.assertEqual(self.result()["status"], "partial")

    def test_parent_symlink_cannot_escape_output(self):
        self.put("a/data.txt", "payload\n")
        self.assertEqual(self.archive().returncode, 0)
        outside = self.root / "outside"
        outside.mkdir()
        archived_dir = self.output / "archive" / "a"
        shutil.rmtree(archived_dir)
        archived_dir.symlink_to(outside, target_is_directory=True)
        rerun = self.archive()
        self.assertNotEqual(rerun.returncode, 0, "archive followed an output parent symlink")
        self.assertFalse((outside / "data.txt").exists(), "archive escaped through parent symlink")
        self.assertEqual(self.result()["status"], "partial")

    def test_version_cycle_is_not_complete(self):
        self.put("a.txt", "a\n")
        self.put("b.txt", "b\n")
        self.put("admin.md", "subject: b.txt\nsupersedes: a.txt\nsubject: a.txt\nsupersedes: b.txt\n")
        archived = self.archive()
        self.assertNotEqual(archived.returncode, 0, "cyclic version evidence was accepted as complete")
        self.assertEqual(self.result()["status"], "partial")
        self.assertTrue(any(issue["code"] == "version_relation_cycle" for issue in self.issues()))

    def test_missing_required_source_is_partial(self):
        self.put("data.txt", "payload\n")
        (self.work / "task_policy.json").write_text(
            json.dumps({"required_sources": ["missing.dat"]}), encoding="utf-8"
        )
        archived = self.archive()
        self.assertEqual(archived.returncode, 1)
        self.assertEqual(self.result()["status"], "partial")
        self.assertTrue(any(issue["code"] == "required_source_missing" for issue in self.issues()))

    def test_corrupt_zip_degrades_complete_to_partial(self):
        self.put("data.txt", "payload\n")
        self.assertEqual(self.archive().returncode, 0)
        package = self.output / "handoff.zip"
        package.write_bytes(package.read_bytes()[:40])
        verified = self.verify()
        self.assertNotEqual(verified.returncode, 0)
        self.assertEqual(self.result()["status"], "partial")
        self.assertTrue(any(issue["code"] == "external_verification_failed" for issue in self.issues()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
