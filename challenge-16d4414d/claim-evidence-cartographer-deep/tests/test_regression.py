#!/usr/bin/env python3
"""Deterministic regression tests for source-bound logic auditing."""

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
    objects = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>")
    objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 4 0 R >>")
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
        self.temp = tempfile.TemporaryDirectory(prefix="cec-regression-")
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.run_prepare()
        for source in AGENT.glob("*.json"):
            shutil.copy2(source, self.work / source.name)
        chains = AGENT / "reasoning_chains.json"
        if chains.is_file():
            shutil.copy2(chains, self.work / chains.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_prepare(self, generated_at=None):
        command = [sys.executable, str(SCRIPTS / "prepare_case.py"),
                   "--input-dir", str(BUNDLE / "examples" / "synthetic-input"),
                   "--work-dir", str(self.work), "--out-dir", str(self.out)]
        if generated_at:
            command.extend(["--generated-at", generated_at])
        completed = subprocess.run(
            command,
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def build(self, strict=True, generated_at=None):
        command = [sys.executable, str(SCRIPTS / "build_review.py"),
                   "--work-dir", str(self.work), "--out-dir", str(self.out)]
        if generated_at:
            command.extend(["--generated-at", generated_at])
        if strict:
            command.append("--strict")
        completed = subprocess.run(command, text=True, capture_output=True, check=False)
        result = read_json(self.out / "result.json")
        return completed, result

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
        self.assertTrue((self.out / "reasoning_audit.json").is_file())

    def test_reasoning_gap_cannot_be_unanchored(self):
        def mutate(value):
            finding = value["findings"][0]
            finding["type"] = "reasoning_gap"
            finding["claim_ids"] = []
            finding["evidence_link_ids"] = []
            finding["promise_ids"] = []
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "finding_unanchored", "F001")

    def test_unresisted_grill_requires_linked_finding(self):
        def mutate(value):
            value["findings"] = [f for f in value["findings"] if f["finding_id"] != "F001"]
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(result["status"], "partial")
        self.assertIn("unresisted_grill_unreported", {issue["code"] for issue in result["validation"]["errors"]})

    def test_cross_section_finding_requires_cross_section_basis(self):
        def mutate(value):
            value["findings"].append({
                "finding_id": "F004", "facet": "reasoning",
                "type": "cross_section_inconsistency", "status": "confirmed",
                "severity": "major",
                "location": {"block_id": "S001-B00005", "quote": "The treatment reduced systemic inflammation and prevents disease in all adults."},
                "reason": "摘要与正文不一致。", "claim_ids": [], "evidence_link_ids": [], "promise_ids": [],
                "severity_rationale": {"conclusion_impact": "high", "reasoning_break": "high", "repairability": "easy", "explanation": "影响核心结论但可直接降scope。"},
                "revision": {"target_quote": "The treatment reduced systemic inflammation and prevents disease in all adults.", "action": "downscope to observed biomarker result", "replacement_text": "CRP changed by -0.4 mg/L over 12 weeks.", "required_evidence": "", "completion_test": "The revised abstract reports only CRP and 12 weeks.", "verification_block_ids": ["S001-B00019"]},
            })
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "cross_section_basis_missing", "F004")

    def test_vague_revision_is_not_actionable(self):
        def mutate(value):
            revision = value["findings"][0]["revision"]
            revision.update({"action": "加强论证", "replacement_text": "", "required_evidence": "", "completion_test": "充分证明"})
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "non_actionable_revision", "F001")

    def test_bad_quote_is_downgraded(self):
        def mutate(value):
            value["findings"][0]["location"]["block_id"] = "S001-B99999"
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assert_rejected(result, "unknown_block", "F001")

    def test_core_claim_requires_reasoning_chain(self):
        self.mutate("reasoning_chains.json", lambda value: value.update({"reasoning_chains": [value["reasoning_chains"][1]]}))
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assertIn("core_claim_chain_missing", {issue["code"] for issue in result["validation"]["errors"]})

    def test_adequate_verdict_cannot_hide_open_alternatives(self):
        def mutate(value):
            value["reasoning_chains"][0]["verdict"] = "adequate"
        self.mutate("reasoning_chains.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assertIn("adequate_chain_has_open_gap", {issue["code"] for issue in result["validation"]["errors"]})

    def test_excluded_alternative_requires_exclusion_basis(self):
        def mutate(value):
            alternative = value["reasoning_chains"][0]["alternative_explanations"][0]
            alternative.update({"disposition": "excluded", "basis_link_ids": [], "exclusion_basis": ""})
        self.mutate("reasoning_chains.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 2)
        self.assertIn("alternative_exclusion_unproven", {issue["code"] for issue in result["validation"]["errors"]})

    def test_cross_section_finding_with_real_basis_is_accepted(self):
        def mutate(value):
            value["findings"].append({
                "finding_id": "F004", "facet": "reasoning",
                "type": "cross_section_inconsistency", "status": "confirmed", "severity": "major",
                "location": {"block_id": "S001-B00005", "quote": "The treatment reduced systemic inflammation and prevents disease in all adults."},
                "reason": "摘要范围超过结果和局限。", "claim_ids": ["C001"], "evidence_link_ids": ["L001"], "promise_ids": [],
                "severity_rationale": {"conclusion_impact": "high", "reasoning_break": "high", "repairability": "easy", "explanation": "影响核心结论但可直接降scope。"},
                "revision": {"target_quote": "The treatment reduced systemic inflammation and prevents disease in all adults.", "action": "downscope to observed biomarker result", "replacement_text": "CRP changed by -0.4 mg/L over 12 weeks.", "required_evidence": "", "completion_test": "The revised abstract reports only CRP and 12 weeks.", "verification_block_ids": ["S001-B00005", "S001-B00019"]},
            })
        self.mutate("findings.json", mutate)
        completed, result = self.build()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result["status"], "complete")

    def test_fixed_timestamp_outputs_are_byte_deterministic(self):
        stamp = "2026-12-27T12:00:00+00:00"
        self.run_prepare(stamp)
        first_prepare = (self.out / "result.json").read_bytes()
        self.run_prepare(stamp)
        self.assertEqual(first_prepare, (self.out / "result.json").read_bytes())
        first, _ = self.build(generated_at=stamp)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        names = ["result.json", "claim_graph.json", "promise_matrix.json", "coverage.json", "reasoning_audit.json", "review_report.md"]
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
