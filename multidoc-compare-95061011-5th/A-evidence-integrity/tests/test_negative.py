#!/usr/bin/env python3
"""Positive control plus negative tests for quote, source, and completeness failures."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True


class EvidenceAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_dir = Path(__file__).resolve().parents[1]
        cls.example_dir = cls.skill_dir / "examples"
        cls.input_dir = cls.example_dir / "input"
        cls.original_ledger = json.loads(
            (cls.example_dir / "agent-semantic-ledger.json").read_text(encoding="utf-8")
        )
        cls.temporary = tempfile.TemporaryDirectory(prefix="evidence-integrity-tests-")
        cls.root = Path(cls.temporary.name)
        cls.environment = dict(os.environ)
        cls.environment["PYTHONDONTWRITEBYTECODE"] = "1"
        cls.work = cls.root / "work"
        completed = subprocess.run(
            [
                sys.executable,
                str(cls.skill_dir / "scripts" / "prepare_sources.py"),
                "--input-dir",
                str(cls.input_dir),
                "--work-dir",
                str(cls.work),
            ],
            env=cls.environment,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stdout + completed.stderr)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def run_audit(self, name: str, ledger: dict, case_path: Path | None = None) -> tuple[subprocess.CompletedProcess, dict, dict]:
        ledger_path = self.root / f"{name}.json"
        output_dir = self.root / name
        ledger_path.write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
        completed = subprocess.run(
            [
                sys.executable,
                str(self.skill_dir / "scripts" / "audit_evidence.py"),
                "--case",
                str(case_path or self.input_dir / "case.json"),
                "--workorder",
                str(self.input_dir / "comparison-workorder.json"),
                "--corpus",
                str(self.work / "prepared-sources.json"),
                "--ledger",
                str(ledger_path),
                "--output-dir",
                str(output_dir),
            ],
            env=self.environment,
            capture_output=True,
            text=True,
            check=False,
        )
        result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        audited = json.loads((output_dir / "evidence-ledger.json").read_text(encoding="utf-8"))
        for artifact in ("comparison-matrix.md", "source-audit.md", "evidence-ledger.json", "result.json"):
            self.assertTrue((output_dir / artifact).is_file(), artifact)
        return completed, result, audited

    def test_01_valid_but_noncomparable_is_success(self) -> None:
        completed, result, audited = self.run_audit("valid", copy.deepcopy(self.original_ledger))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["case_id"], "synthetic-evidence-integrity-001")
        self.assertEqual(result["comparability"]["pollutant"]["status"], "not_comparable")
        self.assertEqual(audited["validation"]["errors"], [])

    def test_02_wrong_quote_fails_with_partial(self) -> None:
        ledger = copy.deepcopy(self.original_ledger)
        ledger["documents"][0]["fields"]["research_object"]["evidence"][0]["quote"] = "This sentence is not present in the synthetic source."
        completed, result, audited = self.run_audit("wrong-quote", ledger)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(result["status"], "partial")
        self.assertIn("quote_mismatch", {error["code"] for error in audited["validation"]["errors"]})

    def test_03_wrong_source_fails_with_partial(self) -> None:
        ledger = copy.deepcopy(self.original_ledger)
        ledger["documents"][0]["fields"]["research_object"]["evidence"][0]["source_document_id"] = "SYN-PAPER-B"
        completed, result, audited = self.run_audit("wrong-source", ledger)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(result["status"], "partial")
        self.assertIn("source_mismatch", {error["code"] for error in audited["validation"]["errors"]})

    def test_04_missing_field_fails_with_partial(self) -> None:
        ledger = copy.deepcopy(self.original_ledger)
        del ledger["documents"][0]["fields"]["limitations"]
        completed, result, audited = self.run_audit("missing-field", ledger)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(result["status"], "partial")
        self.assertIn("missing_field", {error["code"] for error in audited["validation"]["errors"]})

    def test_05_undeclared_file_is_not_ignored(self) -> None:
        with tempfile.TemporaryDirectory(prefix="evidence-integrity-unbound-") as temporary:
            root = Path(temporary)
            input_copy = root / "input"
            shutil.copytree(self.input_dir, input_copy)
            (input_copy / "papers" / "undeclared.md").write_text("SYNTHETIC undeclared material", encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(self.skill_dir / "scripts" / "prepare_sources.py"),
                    "--input-dir",
                    str(input_copy),
                    "--work-dir",
                    str(root / "work"),
                ],
                env=self.environment,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 2)
            manifest = json.loads((root / "work" / "prepared-sources.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "partial")
            self.assertIn("papers/undeclared.md", {item["source_path"] for item in manifest["unbound_files"]})

    def test_06_unknown_contract_keys_are_blank_and_partial(self) -> None:
        case = json.loads((self.input_dir / "case.json").read_text(encoding="utf-8"))
        case["output_contract"]["unknown_note"] = ""
        case["output_contract"]["unknown_numeric_value"] = 0
        case_path = self.root / "unknown-contract-case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        completed, result, _ = self.run_audit("unknown-contract", copy.deepcopy(self.original_ledger), case_path)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["unknown_note"], "")
        self.assertIsNone(result["unknown_numeric_value"])
        self.assertIn("unmapped_output_contract_keys", {item["kind"] for item in result["uncertainty"]})

    def test_07_declared_resources_metadata_is_not_a_paper(self) -> None:
        with tempfile.TemporaryDirectory(prefix="evidence-integrity-resources-") as temporary:
            root = Path(temporary)
            input_copy = root / "input"
            shutil.copytree(self.input_dir, input_copy)
            (input_copy / "environment").mkdir()
            (input_copy / "environment" / "resources.yaml").write_text("pdf-text-tool: pdftotext\n", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(self.skill_dir / "scripts" / "prepare_sources.py"), "--input-dir", str(input_copy), "--work-dir", str(root / "work")],
                env=self.environment, capture_output=True, text=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            manifest = json.loads((root / "work" / "prepared-sources.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["unbound_files"], [])

    def test_08_ocr_recovery_rebinds_original_id_and_hash(self) -> None:
        corpus = json.loads((self.work / "prepared-sources.json").read_text(encoding="utf-8"))
        document = corpus["documents"][0]
        original_hash = document["sha256"]
        document["status"] = "failed"
        document["paragraphs"] = []
        document["errors"] = ["pdf_no_text_blocks: synthetic failure"]
        corpus["status"] = "partial"
        corpus["errors"] = ["one_or_more_documents_failed_extraction"]
        corpus_path = self.root / "failed-corpus.json"
        transcript_path = self.root / "recovered.txt"
        corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
        transcript_path.write_text("Recovered page one block.\f\nRecovered page two block.\n", encoding="utf-8")
        output_path = self.root / "recovered-corpus.json"
        command = [
            sys.executable, str(self.skill_dir / "scripts" / "recover_source.py"),
            "--corpus", str(corpus_path), "--source-id", "SYN-PAPER-A",
            "--transcript", str(transcript_path), "--output", str(output_path),
        ]
        completed = subprocess.run(command, env=self.environment, capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        recovered = json.loads(output_path.read_text(encoding="utf-8"))
        document = recovered["documents"][0]
        self.assertEqual(document["source_document_id"], "SYN-PAPER-A")
        self.assertEqual(document["sha256"], original_hash)
        self.assertEqual(document["initial_errors"], ["pdf_no_text_blocks: synthetic failure"])
        self.assertEqual(len(document["paragraphs"]), 2)
        self.assertTrue(document["recovery"]["requires_original_page_check"])
        first_ids = [item["paragraph_id"] for item in document["paragraphs"]]
        command[command.index(str(corpus_path))] = str(output_path)
        completed = subprocess.run(command, env=self.environment, capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        repeated = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual(first_ids, [item["paragraph_id"] for item in repeated["documents"][0]["paragraphs"]])
        self.assertEqual(len(repeated["recovery_records"]), 1)

    def test_09_contract_aliases_are_normalized_and_mapped(self) -> None:
        case = json.loads((self.input_dir / "case.json").read_text(encoding="utf-8"))
        case["output_contract"]["Comparison-Matrix"] = ""
        case["output_contract"]["Run Status"] = ""
        case["output_contract"]["answer"] = ""
        case_path = self.root / "alias-contract-case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        completed, result, _ = self.run_audit("alias-contract", copy.deepcopy(self.original_ledger), case_path)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["Run Status"], "success")
        self.assertEqual(result["Comparison-Matrix"], "comparison-matrix.md")
        self.assertEqual(result["answer"], "comparison-matrix.md")

    def test_10_no_python_bytecode_cache_in_bundle(self) -> None:
        caches = list(self.skill_dir.rglob("__pycache__"))
        self.assertEqual(caches, [], f"Unexpected bytecode caches: {caches}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
