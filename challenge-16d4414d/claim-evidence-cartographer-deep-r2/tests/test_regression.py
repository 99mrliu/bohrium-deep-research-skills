#!/usr/bin/env python3
"""Regression tests for source-bound claim/evidence reasoning review."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


BUNDLE = Path(__file__).resolve().parents[1]
SCRIPTS = BUNDLE / "scripts"
AGENT = BUNDLE / "examples" / "synthetic-agent"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_two_page_pdf(path):
    """Create a tiny valid PDF without third-party dependencies."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 4 0 R >>",
    ]
    stream1 = b"BT /F1 12 Tf 72 720 Td (Methods) Tj 0 -24 Td (We measured CRP at baseline.) Tj ET"
    objects.append(b"<< /Length %d >>\nstream\n" % len(stream1) + stream1 + b"\nendstream")
    objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>")
    stream2 = b"BT /F1 12 Tf 72 720 Td (CRP was measured again at week 12.) Tj ET"
    objects.append(b"<< /Length %d >>\nstream\n" % len(stream2) + stream2 + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(("%d 0 obj\n" % number).encode("ascii") + body + b"\nendobj\n")
    xref = len(data)
    data.extend(("xref\n0 %d\n" % (len(objects) + 1)).encode("ascii"))
    data.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(("%010d 00000 n \n" % offset).encode("ascii"))
    data.extend(("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)).encode("ascii"))
    Path(path).write_bytes(data)


class ReviewRegression(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cec-r2-regression-")
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.run_prepare()
        for source in AGENT.glob("*.json"):
            shutil.copy2(source, self.work / source.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_prepare(self, generated_at=None, input_dir=None):
        command = [
            sys.executable, str(SCRIPTS / "prepare_case.py"),
            "--input-dir", str(input_dir or BUNDLE / "examples" / "synthetic-input"),
            "--work-dir", str(self.work), "--out-dir", str(self.out),
        ]
        if generated_at:
            command.extend(["--generated-at", generated_at])
        completed = subprocess.run(command, text=True, capture_output=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def build(self, strict=True, generated_at=None):
        command = [
            sys.executable, str(SCRIPTS / "build_review.py"),
            "--work-dir", str(self.work), "--out-dir", str(self.out),
        ]
        if generated_at:
            command.extend(["--generated-at", generated_at])
        if strict:
            command.append("--strict")
        completed = subprocess.run(command, text=True, capture_output=True, check=False)
        return completed, read_json(self.out / "result.json")

    def mutate(self, filename, function):
        path = self.work / filename
        value = read_json(path)
        function(value)
        write_json(path, value)

    def assert_rejected(self, result, code, finding_id=None):
        self.assertEqual(result["status"], "partial")
        self.assertIn(code, {issue["code"] for issue in result["validation"]["errors"]})
        if finding_id is not None:
            finding = next(item for item in result["findings"] if item["finding_id"] == finding_id)
            self.assertEqual(finding["status"], "pending_review")

    def test_normal_example_is_complete(self):
        completed, result = self.build()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["validation"]["error_count"], 0)
        self.assertEqual(len(result["findings"]), 3)
        self.assertEqual(sum(f["status"] == "confirmed" for f in result["findings"]), 3)
        self.assertEqual(result["review_report"], (self.out / "review_report.md").read_text(encoding="utf-8"))

    def test_reasoning_gap_cannot_be_unanchored(self):
        def mutate(value):
            finding = value["findings"][0]
            finding.update({
                "type": "reasoning_gap", "claim_ids": [],
                "evidence_link_ids": [], "promise_ids": [],
            })
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "finding_reasoning_unanchored", "F001")

    def test_reasoning_gap_evidence_must_belong_to_linked_claim(self):
        def mutate(value):
            finding = value["findings"][0]
            finding.update({"type": "reasoning_gap", "evidence_link_ids": ["L006"]})
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "finding_evidence_claim_mismatch", "F001")

    def test_reasoning_gap_cannot_use_invalid_evidence_location(self):
        self.mutate("findings.json", lambda value: value["findings"][0].update({"type": "reasoning_gap"}))
        def mutate(value):
            value["evidence_links"][0]["location"]["quote"] = "This quote is absent from the source."
        self.mutate("evidence_links.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "finding_evidence_location_invalid", "F001")

    def test_report_exposes_linked_evidence_and_reason(self):
        completed, result = self.build()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        report = result["review_report"]
        self.assertIn("L001", report)
        self.assertIn("E001", report)
        self.assertIn("qualifies", report)
        self.assertIn("The mean within-person change was -0.4 mg/L (95% CI -0.9 to 0.1).", report)
        self.assertIn("结果只限定到样本内biomarker变化", report)

    def test_generic_revision_is_not_actionable(self):
        def mutate(value):
            revision = value["findings"][0]["revision"]
            revision.update({"action": "加强论证", "completion_test": "充分证明"})
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "generic_revision_text", "F001")

    def test_bad_quote_is_downgraded(self):
        def mutate(value):
            value["findings"][0]["location"]["block_id"] = "S001-B99999"
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "unknown_block", "F001")

    def test_non_author_statement_cannot_confirm_author_defect(self):
        def mutate(value):
            finding = value["findings"][0]
            finding.update({"claim_ids": ["C002"], "evidence_link_ids": ["L005"], "promise_ids": []})
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "non_author_defect_guard", "F001")

    def test_dynamic_contract_field_is_preserved_without_fabrication(self):
        input_dir = self.root / "contract-input"
        shutil.copytree(BUNDLE / "examples" / "synthetic-input", input_dir)
        case_path = input_dir / "case.json"
        case = read_json(case_path)
        case["output_contract"] = {"fields": ["case_id", "status", "findings", "custom_audit_note"]}
        write_json(case_path, case)
        self.run_prepare(input_dir=input_dir)
        for source in AGENT.glob("*.json"):
            shutil.copy2(source, self.work / source.name)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("custom_audit_note", result)
        self.assertIsNone(result["custom_audit_note"])
        self.assertIn("custom_audit_note", result["null_reasons"])
        self.assertEqual(result["status"], "partial")

    def test_fixed_timestamp_outputs_are_byte_deterministic(self):
        stamp = "2026-12-27T12:00:00+00:00"
        self.run_prepare(stamp)
        first_prepare = (self.out / "result.json").read_bytes()
        self.run_prepare(stamp)
        self.assertEqual(first_prepare, (self.out / "result.json").read_bytes())
        first, _ = self.build(generated_at=stamp)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        names = ["result.json", "claim_graph.json", "promise_matrix.json", "coverage.json", "review_report.md"]
        before = {name: (self.out / name).read_bytes() for name in names}
        second, _ = self.build(generated_at=stamp)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        after = {name: (self.out / name).read_bytes() for name in names}
        self.assertEqual(before, after)

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext is not installed")
    def test_pdf_second_page_inherits_methods_section(self):
        input_dir = self.root / "pdf-input"
        input_dir.mkdir()
        write_json(input_dir / "case.json", {"case_id": "pdf-cross-page", "synthetic": True})
        make_two_page_pdf(input_dir / "paper.pdf")
        work, out = self.root / "pdf-work", self.root / "pdf-out"
        completed = subprocess.run(
            [sys.executable, str(SCRIPTS / "prepare_case.py"), "--input-dir", str(input_dir),
             "--work-dir", str(work), "--out-dir", str(out), "--generated-at", "2026-12-27T12:00:00+00:00"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        blocks = read_json(work / "blocks.json")["blocks"]
        continuation = next(block for block in blocks if "week 12" in block["text"])
        self.assertEqual(continuation["page"], 2)
        self.assertEqual(continuation["section"], "methods")


if __name__ == "__main__":
    unittest.main(verbosity=2)
