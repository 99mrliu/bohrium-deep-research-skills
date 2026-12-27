#!/usr/bin/env python3
"""End-to-end regression tests for the deep frontier/trend audit Skill."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts/temporal_audit.py"
CASE_DIR = SKILL / "examples/synthetic_case"


class DeepAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = json.loads((CASE_DIR / "case.json").read_text(encoding="utf-8"))
        cls.records = json.loads((CASE_DIR / "records.json").read_text(encoding="utf-8"))
        cls.analysis = json.loads((CASE_DIR / "analysis.json").read_text(encoding="utf-8"))

    def run_case(self, analysis=None, records=None, case=None, raw_case=None, raw_analysis=None):
        tmp = tempfile.TemporaryDirectory(prefix="deep-frontier-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "case.json").write_text(raw_case if raw_case is not None else json.dumps(case or self.case, ensure_ascii=False), encoding="utf-8")
        (root / "records.json").write_text(json.dumps(records or self.records, ensure_ascii=False), encoding="utf-8")
        (root / "analysis.json").write_text(raw_analysis if raw_analysis is not None else json.dumps(analysis or self.analysis, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run([sys.executable, str(SCRIPT), "--case", str(root / "case.json"), "--records", str(root / "records.json"), "--analysis", str(root / "analysis.json"), "--outdir", str(root / "out")], capture_output=True, text=True, env=env)
        result = json.loads((root / "out/result.json").read_text(encoding="utf-8"))
        return proc, root / "out", result

    def assert_blocked(self, proc, result, text=None):
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(result["status"], "blocked")
        if text:
            self.assertIn(text, result["error"]["message"])

    def test_good_example_products_and_manifest(self):
        proc, out, result = self.run_case()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["raw_record_count"], 18)
        self.assertEqual(result["canonical_record_count"], 17)
        self.assertEqual(result["unknown_year_record_ids"], ["r012"])
        self.assertEqual(len(result["topic_trajectories"]), 4)
        self.assertTrue(all(len(t["counts_by_year"]) == 7 for t in result["topic_trajectories"]))
        self.assertEqual(len(result["evolution_events"]), 2)
        self.assertEqual(len(result["frontier_screen"]), 2)
        self.assertTrue(all(f["screening_status"] == "insufficient_recent_activity_evidence" for f in result["frontier_screen"]))
        coverage = result["evidence_coverage"]["coverage_by_product"]
        self.assertTrue(all(v["evidence_id_coverage"] == 1.0 for v in coverage.values()))
        self.assertEqual(coverage["evolution_events"]["with_when_why"], 2)
        self.assertTrue(all(g["status"] == "bounded_absence_supported" for g in result["gap_evidence_audit"]))
        manifest = json.loads((out / "artifact_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["artifacts"]), 12)
        for name, meta in manifest["artifacts"].items():
            payload = (out / name).read_bytes()
            self.assertEqual(meta["bytes"], len(payload))
            self.assertEqual(meta["sha256"], hashlib.sha256(payload).hexdigest())
        for name in ("topic_trajectories.csv", "evolution_events.csv", "frontier_screen.json", "evidence_coverage.json", "evidence_matrix.csv"):
            self.assertTrue((out / name).is_file())
        self.assertEqual(len(result["evidence_matrix"]), 8)
        self.assertEqual(sum(row["conclusion_type"] == "frontier_candidate" for row in result["evidence_matrix"]), 2)
        self.assertTrue(all(f["screen_checks"]["near_miss_references_resolved"] for f in result["frontier_screen"]))
        self.assertTrue(all(e["topic_endpoint_evidence"] and e["evidence_by_year"] for e in result["evolution_events"]))
        self.assertTrue((out / "date_basis_sensitivity.csv").is_file())
        self.assertIn("执行摘要（先读）", (out / "review_outline.md").read_text(encoding="utf-8"))

    def test_date_basis_sensitivity_exposes_version_year_movement(self):
        _, out, result = self.run_case()
        row = next(item for item in result["date_basis_sensitivity"] if item["year"] == 2017)
        self.assertEqual((row["online_count"], row["print_count"], row["preprint_count"], row["first_public_count"]), (0, 0, 1, 1))
        self.assertEqual(row["record_ids_by_basis"]["first_public"], ["r001"])
        audit = json.loads((out / "audit.json").read_text(encoding="utf-8"))
        self.assertTrue(any(item["record_id"] == "r001" and item["alternate_basis"] == "online" and item["alternate_year"] == 2018 for item in audit["date_audit"]["date_basis_sensitivity"]["record_shifts_from_selected_basis"]))

    def test_custom_date_priority_applies_consistently_to_sensitivity(self):
        case = copy.deepcopy(self.case)
        case["date_priority"] = ["print"]
        analysis = copy.deepcopy(self.analysis)
        analysis["trend_findings"] = []  # sample narrative counts use first_public; test only date computation
        proc, _, result = self.run_case(analysis=analysis, case=case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for row in result["date_basis_sensitivity"]:
            self.assertEqual(row["selected_count"], row["online_count"])
            self.assertEqual(row["selected_count"], row["print_count"])
            self.assertEqual(row["selected_count"], row["preprint_count"])
            self.assertEqual(row["selected_count"], row["first_public_count"])

    def test_rejects_event_evidence_without_claimed_topic_endpoints(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_events"][0]["when"] = {"start_year": 2022, "end_year": 2022}
        bad["evolution_events"][0]["evidence_record_ids"] = ["r013"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "端点")

    def test_rejects_topic_count_evidence_without_topic(self):
        bad = copy.deepcopy(self.analysis)
        bad["trend_findings"][0]["analysis_basis"] = {"source": "topic_year_counts.csv", "topic": "时空表征", "years": [2020], "counts": [1]}
        bad["trend_findings"][0]["evidence_record_ids"] = ["r006"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "未承载")

    def test_rejects_unknown_frontier_near_miss_reference(self):
        bad = copy.deepcopy(self.analysis)
        bad["frontier_candidates"][0]["near_miss_record_ids"] = ["missing-record"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "near_miss_record_ids")

    def test_missing_frontier_counterevidence_degrades_to_partial(self):
        bad = copy.deepcopy(self.analysis)
        bad["frontier_candidates"][0].pop("near_miss_records")
        bad["frontier_candidates"][0].pop("near_miss_record_ids")
        proc, _, result = self.run_case(analysis=bad)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(result["frontier_screen"][0]["screen_checks"]["near_miss_references_resolved"])
        self.assertIn("近失/反证记录", " ".join(result["partial_reasons"]))

    def test_rejects_event_finding_link_without_shared_year_or_topic(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_events"][1]["supports_finding_ids"] = ["evolution-joint-theme"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "共同年份/主题证据")

    def test_rejects_emerge_without_target_topic(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_events"][1].pop("to_topics")
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "to_topics")

    def test_rejects_numeric_basis_mismatch(self):
        bad = copy.deepcopy(self.analysis)
        bad["trend_findings"][0]["analysis_basis"]["counts"] = [999, 999]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "counts")

    def test_rejects_counts_without_years(self):
        bad = copy.deepcopy(self.analysis)
        bad["trend_findings"][0]["analysis_basis"]["counts"] = [1, 1]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "years")

    def test_rejects_breakpoint_metric_mismatch(self):
        bad = copy.deepcopy(self.analysis)
        bad["trend_findings"][0]["analysis_basis"]["before_mean"] = 999
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "before_mean")

    def test_topic_basis_uses_topic_counts_not_annual_counts(self):
        good = copy.deepcopy(self.analysis)
        good["trend_findings"][0]["analysis_basis"] = {
            "source": "topic_year_counts.csv", "topic": "联合评测", "years": [2022, 2023], "counts": [0, 1]
        }
        good["trend_findings"][0]["evidence_record_ids"] = ["r013", "r015"]
        proc, _, result = self.run_case(analysis=good)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        bad = copy.deepcopy(good)
        bad["trend_findings"][0]["analysis_basis"]["counts"] = [4, 2]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "topic_year_counts.csv")

    def test_rejects_missing_evolution_when_why(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_findings"] = [{"finding_id": "e", "statement": "主题合并。", "evidence_record_ids": ["r007"], "locator": "synthetic://e"}]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "when")

    def test_rejects_event_evidence_outside_window(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_events"][0]["when"] = {"start_year": 2023, "end_year": 2023}
        bad["evolution_events"][0]["evidence_record_ids"] = ["r011"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "不在")

    def test_rejects_unknown_event_topic(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_events"][0]["to_topics"] = ["不存在主题"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "未在 records")

    def test_rejects_unknown_supporting_finding(self):
        bad = copy.deepcopy(self.analysis)
        bad["evolution_events"][0]["supports_finding_ids"] = ["missing-finding"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "finding_id")

    def test_rejects_phase_evidence_outside_window(self):
        bad = copy.deepcopy(self.analysis)
        bad["phases"][0]["evidence_record_ids"] = ["r015"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "阶段年份窗口")

    def test_rejects_unknown_gap_near_miss(self):
        bad = copy.deepcopy(self.analysis)
        bad["gap_statements"][0]["exclusion_evidence"]["near_miss_records"][0]["record_id"] = "missing"
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "近失记录不存在")

    def test_missing_gap_exclusion_evidence_degrades_to_partial(self):
        bad = copy.deepcopy(self.analysis)
        bad["gap_statements"][0].pop("exclusion_evidence")
        proc, _, result = self.run_case(analysis=bad)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["gap_evidence_audit"][0]["status"], "evidence_limited_or_unresolved")

    def test_unbounded_claim_language_is_flagged(self):
        bad = copy.deepcopy(self.analysis)
        bad["trend_findings"][0]["statement"] = "该领域已无人研究，证明问题彻底解决。"
        proc, _, result = self.run_case(analysis=bad)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(result["claim_calibration_issues"])
        self.assertIn("无界结论措辞", " ".join(result["partial_reasons"]))

    def test_negated_causal_language_is_not_flagged(self):
        good = copy.deepcopy(self.analysis)
        good["trend_findings"][0]["statement"] = "本输入中该变化不证明因果，也未做显著性检验。"
        proc, _, result = self.run_case(analysis=good)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(result["claim_calibration_issues"], [])

    def test_broken_record_reference(self):
        bad = copy.deepcopy(self.analysis)
        bad["trend_findings"][0]["evidence_record_ids"] = ["record-does-not-exist"]
        proc, _, result = self.run_case(analysis=bad)
        self.assert_blocked(proc, result, "record-does-not-exist")

    def test_duplicate_json_keys_rejected(self):
        proc, _, result = self.run_case(raw_analysis='{"trend_findings": [], "trend_findings": []}')
        self.assert_blocked(proc, result, "重复键")

    def test_invalid_frontier_threshold_rejected(self):
        case = copy.deepcopy(self.case)
        case["frontier_min_recent_records"] = 0
        proc, _, result = self.run_case(case=case)
        self.assert_blocked(proc, result, "frontier_min_recent_records")

    def test_unmapped_contract_field_preserved_and_partial(self):
        case = copy.deepcopy(self.case)
        case["output_contract"]["custom_original_field"] = "说明不是答案"
        proc, _, result = self.run_case(case=case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("custom_original_field", result)
        self.assertIsNone(result["custom_original_field"])
        self.assertIn("custom_original_field", result["unmapped_output_contract_fields"])

    def test_deterministic_all_artifacts(self):
        p1, out1, _ = self.run_case()
        p2, out2, _ = self.run_case()
        self.assertEqual(p1.returncode, 0, p1.stderr)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        names1 = sorted(p.name for p in out1.iterdir())
        names2 = sorted(p.name for p in out2.iterdir())
        self.assertEqual(names1, names2)
        for name in names1:
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
