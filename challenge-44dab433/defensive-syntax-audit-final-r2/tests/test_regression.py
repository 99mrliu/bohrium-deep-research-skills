#!/usr/bin/env python3
"""End-to-end regression probes for the explicitly synthetic examples.

Runs scan/finalize as real subprocesses in temporary directories outside the
bundle. Expected failures must exit 2 and restore the byte-identical draft.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts" / "defense_diagnostics.py"
ADD = SKILL / "examples" / "additional_case"
ORIGINAL = SKILL / "examples"


class DefenseRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="defensive-regression-")
        self.root = Path(self.temp.name)
        self.case = ADD / "input" / "case.json"
        self.draft_path = ADD / "input" / "materials" / "discussion.md"
        self.original = self.draft_path.read_text(encoding="utf-8")
        self.revision = json.loads((ADD / "revision.json").read_text(encoding="utf-8"))
        self.scan = self.root / "scan.json"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "scan", "--case", str(self.case),
             "--draft", str(self.draft_path), "--out", str(self.scan)],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.scan_data = json.loads(self.scan.read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def finalize(self, revision: dict, name: str = "run") -> tuple[subprocess.CompletedProcess, dict, str, str]:
        work = self.root / name
        work.mkdir()
        revision_path = work / "revision.json"
        revision_path.write_text(json.dumps(revision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        output = work / "output"
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "finalize", "--case", str(self.case),
             "--draft", str(self.draft_path), "--scan", str(self.scan),
             "--revision", str(revision_path), "--output", str(output)],
            capture_output=True, text=True,
        )
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        report = (output / "diagnostic_report.md").read_text(encoding="utf-8")
        text = (output / "revised_discussion.md").read_text(encoding="utf-8")
        self.assertEqual(result["result"]["text"], text)
        return proc, result, report, text

    def assert_safe_failure(self, revision: dict, expected_error: str, name: str) -> None:
        proc, result, report, text = self.finalize(revision, name)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(result["uncertainties"])
        self.assertIn(expected_error, " ".join(result["uncertainties"]))
        self.assertEqual(text, self.original)
        self.assertIn(expected_error, report)

    def test_additional_full_body_success_and_report_coverage(self) -> None:
        proc, result, report, text = self.finalize(self.revision)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["case_id"], "SYNTHETIC-FULLBODY-001")
        self.assertEqual(text, self.revision["revised_text"])
        self.assertEqual(len(result["evidence"]), 9)
        self.assertEqual(len(text.strip().split("\n\n")), 4)
        for paragraph in self.original.strip().split("\n\n")[::3]:
            self.assertIn(paragraph, text)
        for marker in ("A0001", "A0002", "A0003", "A0004", "P0001", "P0003", "原稿 P0004", "后续建议开展多中心随机对照研究。"):
            self.assertIn(marker, report)
        self.assertIn("这一结果仍需审慎看待。", report)  # before/after remains auditable
        self.assertNotIn("这一结果仍需审慎看待。", text)

    def test_original_example_regression(self) -> None:
        work = self.root / "original"
        work.mkdir()
        proc = subprocess.run(
            ["sh", str(ORIGINAL / "run_synthetic.sh"), str(work / "work"), str(work / "output")],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((work / "output" / "result.json").read_text(encoding="utf-8"))
        scan = json.loads((work / "work" / "scan.json").read_text(encoding="utf-8"))
        self.assertEqual(scan["candidate_count"], 2)
        self.assertEqual(result["status"], "success")

    def test_no_change_path_is_byte_identical(self) -> None:
        revision = copy.deepcopy(self.revision)
        for record in revision["decisions"]:
            record["decision"] = "retain"
            record.pop("after", None)
        revision["additional_changes"] = []
        revision["revised_text"] = self.original
        revision["no_change_reason"] = "Synthetic accurate draft; no defensive expression requires editing."
        proc, result, _, text = self.finalize(revision, "no-change")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "success")
        self.assertEqual(text, self.original)

    def test_legitimate_partial_exits_zero(self) -> None:
        revision = copy.deepcopy(self.revision)
        for record in revision["decisions"]:
            record["decision"] = "retain"
            record.pop("after", None)
        revision["additional_changes"] = []
        revision["revised_text"] = self.original
        revision["no_change_reason"] = "Safe unchanged draft."
        revision["status"] = "partial"
        revision["uncertainties"] = ["Synthetic probe: material ambiguity remains."]
        proc, result, _, text = self.finalize(revision, "partial")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(text, self.original)

    def test_deterministic_outputs(self) -> None:
        first = self.finalize(self.revision, "determinism-a")
        second = self.finalize(self.revision, "determinism-b")
        self.assertEqual(first[0].returncode, 0, first[0].stderr)
        self.assertEqual(second[0].returncode, 0, second[0].stderr)
        for index in (1, 2, 3):
            self.assertEqual(first[index], second[index])

    def test_missing_candidate_decision(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["decisions"] = []
        self.assert_safe_failure(revision, "缺少 decision", "missing-decision")

    def test_duplicate_text_without_occurrence(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"] = [copy.deepcopy(self.revision["additional_changes"][2])]
        revision["additional_changes"][0].pop("occurrence")
        self.assert_safe_failure(revision, "出现 2 次", "duplicate-no-occurrence")

    def test_occurrence_out_of_range(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"][3]["occurrence"] = 3
        self.assert_safe_failure(revision, "超出", "occurrence-range")

    def test_additional_cannot_overlap_candidate(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"] = [{
            "before": revision["decisions"][0]["before"], "after": "x",
            "rationale": "Invalid overlap probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "结果不能外推至所有情况"}],
        }]
        self.assert_safe_failure(revision, "重叠", "overlap")

    def test_additional_draft_self_citation(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"] = [{
            "before": "是否与患者依从性有关，目前仍不明确。", "after": "",
            "rationale": "Invalid self-citation probe.",
            "evidence": [{"source": "draft", "quote": "是否与患者依从性有关，目前仍不明确。"}],
        }]
        self.assert_safe_failure(revision, "不得以原稿自身", "draft-self-cite")

    def test_locked_comparison_term_change(self) -> None:
        revision = copy.deepcopy(self.revision)
        before = self.original.strip().split("\n\n")[0]
        revision["additional_changes"] = [{
            "before": before, "after": before.replace("常规管理组", "常规治疗组"),
            "rationale": "Invalid locked-term probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "常规管理组"}],
        }]
        self.assert_safe_failure(revision, "锁定文本", "locked-term")

    def test_added_number_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"] = [{
            "before": "是否与患者依从性有关，目前仍不明确。",
            "after": "本研究未测量患者依从性，补充值为1.3。",
            "rationale": "Invalid number probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "本研究未测量患者依从性"}],
        }]
        self.assert_safe_failure(revision, "多重集合", "number-add")

    def test_number_sign_flip_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        before = self.original.strip().split("\n\n")[0]
        revision["additional_changes"] = [{
            "before": before, "after": before.replace("4.6", "-4.6"),
            "rationale": "Invalid sign probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "高4.6分"}],
        }]
        self.assert_safe_failure(revision, "多重集合", "number-sign")

    def test_causal_boundary_deletion_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"] = [{
            "before": "由于本研究采用非随机分组，不能据此确认因果关系。", "after": "",
            "rationale": "Invalid causal-boundary probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "不能确认因果关系"}],
        }]
        self.assert_safe_failure(revision, "受保护科学句", "causal-boundary")

    def test_null_result_reversal_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"] = [{
            "before": "差异无统计学意义", "after": "差异有统计学意义",
            "rationale": "Invalid null-reversal probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "差异无统计学意义"}],
        }]
        self.assert_safe_failure(revision, "受保护科学句", "null-reversal")

    def test_preservation_quote_change_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["preservations"][0]["revised_quote"] = "干预组生活质量评分。"
        self.assert_safe_failure(revision, "revised_quote", "preservation-change")

    def test_unverifiable_evidence_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"][1]["evidence"][0]["quote"] = "此句不存在于研究记录"
        self.assert_safe_failure(revision, "无法在 source 中逐字回查", "bad-quote")

    def test_candidate_rewrite_requires_external_evidence(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["decisions"][0]["evidence"] = [{"source": "draft", "quote": revision["decisions"][0]["before"]}]
        self.assert_safe_failure(revision, "不能只引用原稿自身", "candidate-self-cite")

    def test_supplied_complete_text_mismatch_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["revised_text"] = "Only a fragment."
        self.assert_safe_failure(revision, "完整正文不一致", "text-mismatch")

    def test_unknown_candidate_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["decisions"].append({
            "candidate_id": "C9999", "decision": "retain", "before": "x",
            "rationale": "Unknown-id probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "常规管理组"}],
        })
        self.assert_safe_failure(revision, "未知候选", "unknown-candidate")

    def test_additional_cannot_rewrite_whole_document(self) -> None:
        revision = copy.deepcopy(self.revision)
        for record in revision["decisions"]:
            record["decision"] = "retain"
            record.pop("after", None)
        revision["additional_changes"] = [{
            "before": self.original, "after": "A short summary.",
            "rationale": "Invalid whole-document rewrite probe.",
            "evidence": [{"source": "materials/research_notes.md", "quote": "常规管理组"}],
        }]
        self.assert_safe_failure(revision, "不用于全文重写", "whole-document")

    def test_whitespace_only_rewrite_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"][1]["after"] = "   "
        self.assert_safe_failure(revision, "不能仅为空白", "whitespace-rewrite")

    def test_no_change_requires_reason(self) -> None:
        revision = copy.deepcopy(self.revision)
        for record in revision["decisions"]:
            record["decision"] = "retain"
            record.pop("after", None)
        revision["additional_changes"] = []
        revision["revised_text"] = self.original
        self.assert_safe_failure(revision, "no_change_reason", "missing-no-change-reason")

    def test_stress_case_complete_body_and_unmatched_coverage(self) -> None:
        stress = SKILL / "examples" / "stress_case"
        work = self.root / "stress"
        work.mkdir()
        proc = subprocess.run(
            ["sh", str(SKILL / "examples" / "run_stress_synthetic.sh"), str(work / "work"), str(work / "output")],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads((work / "output" / "result.json").read_text(encoding="utf-8"))
        scan = json.loads((work / "work" / "scan.json").read_text(encoding="utf-8"))
        report = (work / "output" / "diagnostic_report.md").read_text(encoding="utf-8")
        text = (work / "output" / "revised_discussion.md").read_text(encoding="utf-8")
        self.assertEqual(result["status"], "success")
        self.assertEqual(scan["candidate_count"], 2)
        self.assertEqual(len(result["evidence"]), 7)
        # Six original paragraphs minus the audited A0002 whole-paragraph deletion.
        self.assertEqual(len(text.strip().split("\n\n")), 5)
        self.assertIn("A0001", report)
        self.assertIn("A0002", report)
        self.assertNotIn("always effective", text)
        self.assertNotIn("cautious reading", text)
        self.assertIn("usual care", text)
        self.assertIn("does not establish causation", text)
        self.assertIn("No significant difference", text)
        self.assertIn("Future studies should validate", text)

    def test_whole_paragraph_deletion_tolerates_uncollapsed_revised_text(self) -> None:
        stress = SKILL / "examples" / "stress_case"
        case = stress / "input" / "case.json"
        draft = stress / "input" / "materials" / "discussion.md"
        work = self.root / "stress-uncollapsed"
        work.mkdir()
        scan = work / "scan.json"
        revision = json.loads((stress / "revision.json").read_text(encoding="utf-8"))
        revision["revised_text"] = revision["revised_text"].replace(
            "does not establish causation.\n\nNo significant",
            "does not establish causation.\n\n\n\nNo significant",
        )
        revision_path = work / "revision.json"
        revision_path.write_text(json.dumps(revision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        scanned = subprocess.run(
            [sys.executable, str(SCRIPT), "scan", "--case", str(case), "--draft", str(draft), "--out", str(scan)],
            capture_output=True, text=True,
        )
        self.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)
        output = work / "output"
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "finalize", "--case", str(case), "--draft", str(draft),
             "--scan", str(scan), "--revision", str(revision_path), "--output", str(output)],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        text = (output / "revised_discussion.md").read_text(encoding="utf-8")
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(text.strip().split("\n\n")), 5)
        self.assertNotIn("causation.\n\n\n\n", text)

    def test_materials_discussion_alias_cannot_self_cite(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"][0]["evidence"] = [
            {"source": "materials/discussion.md", "quote": revision["additional_changes"][0]["before"]}
        ]
        self.assert_safe_failure(revision, "不得以原稿自身", "materials-alias-self-cite")

    def test_additional_after_cannot_expand_into_document(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision.pop("revised_text")
        revision["additional_changes"][0]["after"] = (
            "This is an unauthorized expansion. It adds another sentence. "
            "It adds a third sentence and crosses the local-edit boundary."
        )
        self.assert_safe_failure(revision, "补充改写的 after", "additional-after-expansion")

    def test_preservation_occurrences_cannot_be_duplicated(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision.pop("revised_text")
        protected = revision["preservations"][1]["original_quote"]
        revision["additional_changes"][0]["after"] = "Empty frame removed. " + protected + " " + protected
        self.assert_safe_failure(revision, "出现次数发生变化", "preservation-duplication")

    def test_additional_after_cannot_add_paragraph(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision.pop("revised_text")
        revision["additional_changes"][0]["after"] = (
            "The measurement boundary is retained.\n\nThis second paragraph is unauthorized."
        )
        self.assert_safe_failure(revision, "补充改写的 after", "additional-after-paragraph")

    def test_whitespace_only_evidence_quote_rejected(self) -> None:
        revision = copy.deepcopy(self.revision)
        revision["additional_changes"][0]["evidence"][0]["quote"] = "\n\n"
        self.assert_safe_failure(revision, "quote 不能仅为空白", "blank-evidence-quote")


if __name__ == "__main__":
    unittest.main(verbosity=2)
