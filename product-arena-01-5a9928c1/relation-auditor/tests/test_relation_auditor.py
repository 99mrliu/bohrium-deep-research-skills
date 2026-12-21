#!/usr/bin/env python3
"""Stdlib regression and integration tests for relation-auditor."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_translation as audit
import finalize


def record(segment_id="s1", source="Dose 10 mg.", target="剂量 10 mg。"):
    return {
        "segment_id": segment_id,
        "source": source,
        "target": target,
        "locator": {"page": 1, "segment": segment_id},
        "rationale": "test record",
        "status": "final",
    }


def write_json_array(path, records):
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class AuditTests(unittest.TestCase):
    def test_all_hard_anchor_families_and_glossary_pass(self):
        item = record(
            source="The calibrated flux was 12.5% over 8–16 mV at 25 °C; Figure 2 and Table 1 show $E = mc^2$ [3–5], https://doi.org/10.1000/xyz123, DOI 10.1234/abcd.5.",
            target="校准通量为 12.5%，范围 8–16 mV，温度 25 °C；图 2 和表 1 给出 $E = mc^2$ [3–5]，https://doi.org/10.1000/xyz123，DOI 10.1234/abcd.5。",
        )
        glossary = [{"source": "calibrated flux", "target": "校准通量", "case_sensitive": False, "forbidden_variants": ["校准流量"], "note": ""}]
        first = audit.audit_records([item], glossary, "case-x")
        second = audit.audit_records([item], glossary, "case-x")
        self.assertEqual(first, second)
        self.assertEqual(first["summary"]["findings_total"], 0, first["findings"])

    def test_changed_anchors_and_glossary_are_hard_failures(self):
        item = record(source="The calibrated flux was 42 °C [2].", target="校准流量为 43 °C [3]。")
        glossary = [{"source": "calibrated flux", "target": "校准通量", "case_sensitive": False, "forbidden_variants": ["校准流量"], "note": ""}]
        report = audit.audit_records([item], glossary)
        rules = {finding["rule_id"] for finding in report["findings"]}
        self.assertIn("hard_anchor.number.missing", rules)
        self.assertIn("hard_anchor.unit.added", rules)
        self.assertIn("hard_anchor.reference.missing", rules)
        self.assertIn("glossary.required_target", rules)
        self.assertIn("glossary.forbidden_variant", rules)
        self.assertTrue(all(finding["hard_failure"] for finding in report["findings"]))

    def test_semantic_cues_require_agent_judgment(self):
        item = record(source="It may not improve because X is absent.", target="它可能不会改善，因为 X 不存在。")
        pending = audit.audit_records([item])
        self.assertGreaterEqual(pending["summary"]["manual_review_open"], 4)
        reviews = []
        for relation, source_evidence, target_evidence in (
            ("coreference", "It may", "它可能"),
            ("qualification", "may not", "可能不会"),
            ("negation", "not improve", "不会改善"),
            ("causal", "because X is absent", "因为 X 不存在"),
        ):
            reviews.append({
                "relation_type": relation,
                "direction": "source_to_target",
                "verdict": "preserved",
                "source_evidence": source_evidence,
                "target_evidence": target_evidence,
                "reviewer": "Agent",
                "rationale": relation + " checked against source",
            })
        # 'absent' is a second negation cue but one adjudication covers the relation in this segment.
        item["semantic_reviews"] = reviews
        resolved = audit.audit_records([item])
        self.assertEqual(resolved["summary"]["findings_total"], 0, resolved["findings"])
        self.assertEqual(len(resolved["semantic_judgments"]), 4)

    def test_agent_confirmed_semantic_violation_is_hard(self):
        item = record(source="Only A is allowed.", target="所有组均允许。")
        item["semantic_reviews"] = [{
            "relation_type": "exclusion", "direction": "source_to_target", "verdict": "violated",
            "source_evidence": "Only A", "target_evidence": "所有组", "reviewer": "Agent",
            "rationale": "exclusive scope was broadened",
        }]
        report = audit.audit_records([item])
        self.assertEqual(report["findings"][0]["category"], "semantic_fidelity")
        self.assertTrue(report["findings"][0]["hard_failure"])

    def test_finding_ids_are_stable(self):
        item = record(source="Dose 10 mg.", target="剂量 20 mg。")
        first = audit.audit_records([item])
        second = audit.audit_records([item])
        self.assertEqual(
            [finding["finding_id"] for finding in first["findings"]],
            [finding["finding_id"] for finding in second["findings"]],
        )
        for finding in first["findings"]:
            self.assertIn("source_evidence", finding)
            self.assertIn("target_evidence", finding)
            self.assertIn("locator", finding)
            self.assertIn("severity", finding)

    def test_json_array_and_legacy_line_delimited_json_inputs(self):
        with tempfile.TemporaryDirectory(prefix="relation-auditor-test-", dir=ROOT / "tests") as temp:
            work = Path(temp)
            expected = record()
            array_path = work / "records.json"
            write_json_array(array_path, [expected])
            # The compatibility fixture deliberately uses old line-delimited content,
            # while retaining a .json filename so no legacy-extension resource is created.
            legacy_path = work / "legacy_records.json"
            legacy_path.write_text(json.dumps(expected, ensure_ascii=False) + "\n", encoding="utf-8")

            array_records = audit.load_records(array_path)
            legacy_records = audit.load_records(legacy_path)
            for loaded in (array_records, legacy_records):
                for item in loaded:
                    item.pop("_input_line")
            self.assertEqual(array_records, [expected])
            self.assertEqual(legacy_records, [expected])
            self.assertEqual(audit.audit_records(array_records), audit.audit_records(legacy_records))


class FinalizeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="relation-auditor-test-", dir=ROOT / "tests")
        self.work = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_finalize_reaudits_and_marks_hard_failure_partial(self):
        current = self.work / "current.json"
        write_json_array(current, [record(source="Dose 10 mg.", target="剂量 20 mg。")])
        # A falsely clean old report must not affect the fresh result.
        old = self.work / "old.json"
        old.write_text(json.dumps({"summary": {"findings_total": 0, "hard_failures": 0}, "findings": []}), encoding="utf-8")
        code = finalize.main([
            "--records", str(current), "--output-dir", str(self.work / "out"),
            "--case-id", "real-test-case", "--baseline-report", str(old),
        ])
        result = json.loads((self.work / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "partial")
        self.assertGreater(result["summary"]["hard_failures"], 0)

    def test_unlogged_target_change_is_rejected(self):
        baseline = self.work / "baseline.json"
        current = self.work / "current.json"
        write_json_array(baseline, [record()])
        write_json_array(current, [record(target="剂量 20 mg。")])
        code = finalize.main([
            "--records", str(current), "--baseline-records", str(baseline),
            "--output-dir", str(self.work / "out"), "--case-id", "real-test-case",
        ])
        self.assertEqual(code, 2)
        self.assertFalse((self.work / "out" / "result.json").exists())

    def test_dynamic_output_contract_requires_agent_value(self):
        current = self.work / "current.json"
        write_json_array(current, [record()])
        case = self.work / "case.json"
        case.write_text(json.dumps({
            "case_id": "actual-case-007",
            "output_contract": {"required_fields": ["case_id", "status", "answer", "sources"]},
        }), encoding="utf-8")
        missing_code = finalize.main([
            "--records", str(current), "--case-json", str(case),
            "--output-dir", str(self.work / "missing"),
        ])
        missing = json.loads((self.work / "missing" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(missing_code, 1)
        self.assertEqual(missing["status"], "partial")
        self.assertEqual(missing["contract_missing_fields"], ["answer"])

        values = self.work / "values.json"
        values.write_text(json.dumps({"answer": "完整翻译与审校文件已生成。"}, ensure_ascii=False), encoding="utf-8")
        success_code = finalize.main([
            "--records", str(current), "--case-json", str(case), "--contract-values", str(values),
            "--output-dir", str(self.work / "complete"),
        ])
        complete = json.loads((self.work / "complete" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(success_code, 0)
        self.assertEqual(complete["status"], "success")
        self.assertEqual(complete["answer"], "完整翻译与审校文件已生成。")
        self.assertEqual(complete["case_id"], "actual-case-007")
        self.assertEqual(complete["change_log_file"], "change_log.json")
        change_log = json.loads(
            (self.work / "complete" / "change_log.json").read_text(encoding="utf-8")
        )
        self.assertIsInstance(change_log, list)
        self.assertEqual(change_log, [])

    def test_case_id_mismatch_is_rejected(self):
        current = self.work / "current.json"
        write_json_array(current, [record()])
        case = self.work / "case.json"
        case.write_text(json.dumps({"case_id": "actual-case"}), encoding="utf-8")
        code = finalize.main([
            "--records", str(current), "--case-json", str(case), "--case-id", "invented-case",
            "--output-dir", str(self.work / "out"),
        ])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
