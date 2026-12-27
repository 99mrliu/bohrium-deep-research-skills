#!/usr/bin/env python3
"""Standard-library regression tests for the transactional research archive."""

import hashlib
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
        self.temporary = tempfile.TemporaryDirectory(prefix="archive-regression-")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def make_input(self, files, contract=None):
        source = self.root / "input"
        source.mkdir()
        (source / "case.json").write_text(json.dumps({
            "case_id": "regression-case",
            "output_contract": {} if contract is None else contract,
        }, ensure_ascii=False), encoding="utf-8")
        (source / "task.md").write_text("# Synthetic regression task\n", encoding="utf-8")
        for name, content in files.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content, encoding="utf-8")
        return source

    def work_output(self, label="run"):
        work = self.root / (label + "-work")
        output = self.root / (label + "-output")
        work.mkdir()
        return work, output

    def invoke(self, script, *arguments):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / script), *map(str, arguments)],
            text=True, capture_output=True, env=env, check=False,
        )

    def archive(self, source, work, output):
        return self.invoke("archive.py", "--input", source, "--work", work, "--output", output)

    def verify(self, source, output):
        return self.invoke("verify.py", "--input", source, "--output", output)

    def read_json(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def read_jsonl(self, path):
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    def copy_synthetic(self, label="synthetic"):
        source = self.root / (label + "-input")
        shutil.copytree(SKILL / "examples" / "synthetic-input", source)
        work, output = self.work_output(label)
        shutil.copy2(SKILL / "examples" / "synthetic-agent_updates.json", work / "agent_updates.json")
        return source, work, output

    def test_main_archive_rerun_query_zip_and_restore(self):
        source, work, output = self.copy_synthetic()
        first = self.archive(source, work, output)
        self.assertEqual(first.returncode, 0, first.stderr)
        first_result = self.read_json(output / "result.json")
        self.assertEqual(first_result["status"], "complete")
        self.assertEqual(len(first_result["exact_aliases"]), 1)
        self.assertEqual(len(first_result["version_relations"]), 1)
        self.assertTrue(all(item["value"] is not None for item in first_result["contract_fields"].values()))
        self.assertEqual(self.verify(source, output).returncode, 0)

        second = self.archive(source, work, output)
        self.assertEqual(second.returncode, 0, second.stderr)
        audit = self.read_json(output / "audit.json")
        self.assertTrue(audit["rerun"]["converged"])
        self.assertTrue(all(op["status"] == "already_committed_identical" for op in self.read_jsonl(output / "operations.jsonl")))
        self.assertEqual(audit["package"]["operation"], "already_committed_identical")
        self.assertEqual(self.verify(source, output).returncode, 0)

        query = self.invoke("query.py", "--manifest", output / "manifest.jsonl", "--query", "报告 v1.txt")
        self.assertEqual(query.returncode, 0, query.stderr)
        payload = json.loads(query.stdout)
        self.assertEqual(payload["match_count"], 1)
        self.assertEqual(payload["matches"][0]["source_path"], "项目A/报告 v1.txt")
        with zipfile.ZipFile(output / "handoff.zip") as package:
            self.assertIsNone(package.testzip())
            self.assertEqual(len(package.namelist()), 11)
            self.assertTrue(all(item.compress_type == zipfile.ZIP_DEFLATED for item in package.infolist()))
            package.extractall(self.root / "restored")
        for record in self.read_jsonl(output / "manifest.jsonl"):
            if record.get("status") == "verified":
                archived = self.root / "restored" / record["archive_path"]
                self.assertEqual(hashlib.sha256(archived.read_bytes()).hexdigest(), record["sha256"])

    def test_missing_required_source_rerun_converges_without_claiming_complete(self):
        source = self.make_input({"present.txt": "present\n"})
        unreadable = source / "unreadable.txt"
        unreadable.write_text("unreadable\n", encoding="utf-8")
        unreadable.chmod(0)
        work, output = self.work_output()
        (work / "task_policy.json").write_text(json.dumps({"required_sources": ["missing.txt"]}), encoding="utf-8")
        for _ in range(2):
            archived = self.archive(source, work, output)
            self.assertEqual(archived.returncode, 1, archived.stderr)
            result = self.read_json(output / "result.json")
            self.assertEqual(result["status"], "partial")
            self.assertTrue(any(item["code"] == "required_source_missing" for item in result["failures_and_recovery"]))
            self.assertTrue(any(item["code"] == "source_read_failed" for item in result["failures_and_recovery"]))
            verified = self.verify(source, output)
            self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
        audit = self.read_json(output / "audit.json")
        self.assertTrue(audit["rerun"]["converged"])
        self.assertFalse(any(item["code"] == "rerun_not_converged" for item in self.read_json(output / "issues.json")))

    def test_empty_output_contract_does_not_create_unknown_leaf(self):
        source = self.make_input({"a.txt": "a\n"}, contract={})
        work, output = self.work_output()
        archived = self.archive(source, work, output)
        self.assertEqual(archived.returncode, 0, archived.stderr)
        result = self.read_json(output / "result.json")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["contract_fields"], {})
        self.assertNotIn("contract", result)

    def test_version_target_must_be_hashed_material_file(self):
        source = self.make_input({
            "new.txt": "new\n",
            "notes.md": "subject: new.txt\nsupersedes: task.md\n",
        })
        work, output = self.work_output()
        archived = self.archive(source, work, output)
        self.assertEqual(archived.returncode, 1, archived.stderr)
        result = self.read_json(output / "result.json")
        self.assertEqual(result["version_relations"][0]["status"], "unresolved_target")
        self.assertTrue(any(item["code"] == "version_target_unresolved" for item in result["failures_and_recovery"]))
        self.assertFalse(any("superseded_by" in record for record in self.read_jsonl(output / "manifest.jsonl")))
        self.assertEqual(self.verify(source, output).returncode, 0)

    def test_version_cycle_is_rejected_and_verifier_checks_graph(self):
        source = self.make_input({
            "a.txt": "a\n", "b.txt": "b\n",
            "notes.md": "subject: a.txt\nsupersedes: b.txt\nsubject: b.txt\nsupersedes: a.txt\n",
        })
        work, output = self.work_output()
        archived = self.archive(source, work, output)
        self.assertEqual(archived.returncode, 1, archived.stderr)
        result = self.read_json(output / "result.json")
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any(item["code"] == "version_relation_cycle" for item in result["failures_and_recovery"]))
        self.assertEqual(self.verify(source, output).returncode, 0)

        tampered = self.root / "cycle-tampered"
        shutil.copytree(output, tampered)
        tampered_result = self.read_json(tampered / "result.json")
        relations = tampered_result["version_relations"]
        relations[0]["status"] = "explicit"
        relations[1]["status"] = "explicit"
        (tampered / "result.json").write_text(json.dumps(tampered_result), encoding="utf-8")
        self.assertEqual(self.verify(source, tampered).returncode, 1)

    def test_corrupt_zip_downgrades_result(self):
        source = self.make_input({"a.txt": "a\n"})
        work, output = self.work_output()
        self.assertEqual(self.archive(source, work, output).returncode, 0)
        with (output / "handoff.zip").open("r+b") as handle:
            handle.truncate(40)
        verified = self.verify(source, output)
        self.assertEqual(verified.returncode, 1)
        self.assertEqual(self.read_json(output / "result.json")["status"], "partial")

    def test_unsafe_path_map_is_rejected_without_escape(self):
        source = self.make_input({"a.txt": "a\n"})
        work, output = self.work_output()
        (work / "task_policy.json").write_text(json.dumps({"path_map": {"a.txt": "../escape.txt"}}), encoding="utf-8")
        archived = self.archive(source, work, output)
        self.assertEqual(archived.returncode, 1, archived.stderr)
        self.assertFalse((self.root / "escape.txt").exists())
        self.assertTrue(any(item["code"] == "unsafe_archive_path" for item in self.read_json(output / "issues.json")))

    def test_control_files_are_evidence_not_archive_payload(self):
        source = self.make_input({"a.txt": "a\n"})
        work, output = self.work_output()
        self.assertEqual(self.archive(source, work, output).returncode, 0)
        records = self.read_jsonl(output / "manifest.jsonl")
        controls = [item for item in records if item["role"] == "control"]
        self.assertEqual({item["source_path"] for item in controls}, {"case.json", "task.md"})
        self.assertTrue(all(item["archive_path"] is None for item in controls))


if __name__ == "__main__":
    unittest.main(verbosity=2)
