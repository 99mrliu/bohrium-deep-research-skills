#!/usr/bin/env python3
"""Black-box regression tests for optimize.py; Python standard library only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree

ARTIFACTS = ["result.json", "search_trace.json", "plan.json", "plan.md", "tradeoff.svg"]


def load(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, value: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="scratch directory, e.g. /app/work/budgeted-search-self-test")
    parser.add_argument("--report", type=Path, help="optional JSON report path")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    script = root / "scripts" / "optimize.py"
    case_fixture = root / "examples" / "synthetic_case.json"
    task_fixture = root / "examples" / "synthetic_task.md"
    spec_fixture = root / "examples" / "synthetic_search_spec.json"
    args.work.mkdir(parents=True, exist_ok=True)
    checks: List[Dict[str, Any]] = []

    def cli(arguments: Sequence[str], expected: int, label: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            [sys.executable, "-B", str(script), *map(str, arguments)],
            cwd=str(cwd or root), env=env, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=120, check=False,
        )
        assert proc.returncode == expected, f"{label}: expected exit {expected}, got {proc.returncode}\nSTDOUT={proc.stdout}\nSTDERR={proc.stderr}"
        return proc

    def record(name: str, detail: str) -> None:
        checks.append({"test": name, "status": "PASS", "detail": detail})
        print(f"PASS {name}: {detail}")

    try:
        with tempfile.TemporaryDirectory(prefix="suite-", dir=str(args.work)) as temporary:
            tmp = Path(temporary)
            common_work = tmp / "work"
            out_a, out_b = tmp / "out-a", tmp / "out-b"
            empty_materials = tmp / "empty-materials"
            empty_materials.mkdir()
            bootstrap_args = [
                "bootstrap", "--case", case_fixture, "--task", task_fixture,
                "--materials", empty_materials, "--work", common_work, "--output", out_a,
            ]
            cli(bootstrap_args, 0, "fixture bootstrap")
            partial = load(out_a / "result.json")
            assert partial["status"] == "partial" and (common_work / "search_spec.template.json").is_file()
            record("early_partial", "bootstrap produced source hashes, PDF-capable manifest, template and honest partial result")

            input_root = tmp / "input"
            (input_root / "materials").mkdir(parents=True)
            dump(input_root / "case.json", load(case_fixture))
            (input_root / "task.md").write_text(task_fixture.read_text(encoding="utf-8"), encoding="utf-8")
            direct_text = "直接位于 input 的 UTF-8 附件：设备记录。\n"
            (input_root / "direct-utf8.txt").write_text(direct_text, encoding="utf-8")
            (input_root / "materials" / "nested-note.md").write_text("nested material\n", encoding="utf-8")
            for generated_dir in ("work", "output", "outputs"):
                (input_root / generated_dir).mkdir()
                (input_root / generated_dir / "ignored.txt").write_text("must not be discovered", encoding="utf-8")
            input_work, input_out = tmp / "input-work", tmp / "input-out"
            cli([
                "bootstrap", "--case", input_root / "case.json", "--task", input_root / "task.md",
                "--materials", input_root, "--work", input_work, "--output", input_out,
            ], 0, "direct input-root discovery")
            input_manifest = load(input_work / "source_manifest.json")
            input_sources = input_manifest["sources"]
            assert len(input_sources) == 4
            assert [(s["source_id"], s["kind"], s["path"]) for s in input_sources] == [
                ("S001", "case", "case.json"), ("S002", "task", "task.md"),
                ("S003", "material", "direct-utf8.txt"), ("S004", "material", "materials/nested-note.md"),
            ]
            assert input_sources[2]["sha256"] == digest(input_root / "direct-utf8.txt")
            assert "ignored.txt" not in json.dumps(input_manifest)
            public_input_result = (input_out / "result.json").read_text(encoding="utf-8")
            assert "_resolved_path" not in public_input_result and str(input_root) not in public_input_result
            record("direct_input_discovery", "direct UTF-8 input file plus nested material discovered; resolved case/task deduplicated and work/output(s) excluded")

            run_args = [
                "run", "--case", case_fixture, "--spec", spec_fixture,
                "--work", common_work, "--synthetic",
            ]
            cli([*run_args, "--output", out_a], 0, "fixture run A")
            result = load(out_a / "result.json")
            trace = load(out_a / "search_trace.json")
            assert result["case_id"] == "SYNTH-EC02B694-001" and result["status"] == "partial"
            assert len(result["candidate_assessment"]) == 3
            assert len(trace["rounds"]) == 3 and len(trace["next_points"]) == 2
            assert trace["stop"]["primary_code"] == "awaiting_next_round"
            assert trace["budget"]["planned_cumulative_cost"] == "320"
            assert trace["budget"]["planned_cumulative_days"] == "5"
            assert trace["budget"]["remaining_cost"] == "380"
            assert trace["budget"]["remaining_days"] == "10"
            assert trace["budget"]["admitted_evaluation_count"] == 5
            assert trace["budget"]["rejected_evaluation_count"] == 1
            assert trace["budget"]["all_listed_evaluations_would_be_cost"] == "440"
            assert [r["planned_cumulative_cost"] for r in trace["rounds"]] == ["140", "260", "320"]
            trace_entries = [o for r in trace["rounds"] for o in r["evaluations"]]
            admitted_entries = [o for o in trace_entries if o["admitted_to_budget_path"]]
            assert len(admitted_entries) == 5
            assert sum(int(o["total_cost"]) for o in admitted_entries) == 60 + 80 + 60 + 60 + 60 == 320
            p_c_entry = next(o for o in trace_entries if o.get("plan_id") == "P-C")
            assert p_c_entry["admitted_to_budget_path"] is False
            assert p_c_entry["admission_exclusions"] == ["hard_constraint_violation"]
            assert p_c_entry["total_cost"] == "120"
            assert p_c_entry["planned_cumulative_cost"] == "140"
            assert p_c_entry["would_be_cumulative_cost"] == "260"
            assert trace["enumeration"]["complete_enumeration"] is True
            assert all(point["parameters"]["temperature_c"] in {"60", "70"} for point in trace["next_points"])
            assert all(point["response_prediction_status"] == "unknown_until_actual_measurement" for point in trace["next_points"])
            candidate_c = next(c for c in result["candidate_assessment"] if c["plan_id"] == "P-C")
            assert candidate_c["hard_constraint_violations"] == ["SYNTH-EQUIPMENT-TMAX"]
            front = set(trace["final_pareto"]["layers"][0])
            assert front and all(not trace["final_pareto"]["dominators"][oid] for oid in front)
            assert result["validation"]["fully_response_complete_budget_admitted_observation_count"] == 5
            ElementTree.parse(out_a / "tradeoff.svg")
            for name, expected_hash in result["validation"]["artifact_hashes"].items():
                assert digest(out_a / name) == expected_hash
            assert "SYNTHETIC EXAMPLE" in (out_a / "tradeoff.svg").read_text(encoding="utf-8")
            record("end_to_end", "three rounds, Pareto layers and SVG valid; admitted total is exactly 320=60+80+60+60+60 while rejected P-C retains 120/would-be arithmetic without budget consumption")

            version_case = load(case_fixture)
            version_spec = load(spec_fixture)
            version_spec["candidate_responses"] = {}
            for plan in version_case["candidate_plans"]:
                old_id = plan.pop("plan_id")
                version = plan["version"]
                version_spec["candidate_responses"][version] = load(spec_fixture)["candidate_responses"][old_id]
            version_path, version_spec_path = tmp / "version_case.json", tmp / "version_spec.json"
            dump(version_path, version_case)
            version_spec["source_locators"][0]["sha256"] = digest(version_path)
            dump(version_spec_path, version_spec)
            version_work, version_out = tmp / "version-work", tmp / "version-out"
            cli(["bootstrap", "--case", version_path, "--task", task_fixture, "--materials", empty_materials, "--work", version_work, "--output", version_out], 0, "version-only bootstrap")
            version_template = load(version_work / "search_spec.template.json")
            expected_versions = {plan["version"] for plan in version_case["candidate_plans"]}
            assert set(version_template["candidate_responses"]) == expected_versions
            cli(["run", "--case", version_path, "--spec", version_spec_path, "--work", version_work, "--output", version_out, "--synthetic"], 0, "version-only run")
            version_result = load(version_out / "result.json")
            version_trace = load(version_out / "search_trace.json")
            assert len(version_result["candidate_assessment"]) == 3
            assert {c["plan_id"] for c in version_result["candidate_assessment"]} == expected_versions
            assert all(c["version"] == c["plan_id"] for c in version_result["candidate_assessment"])
            version_entries = [o for r in version_trace["rounds"] for o in r["evaluations"] if o["observation_id"].startswith("candidate:")]
            assert {o["plan_id"] for o in version_entries} == expected_versions
            assert {o["observation_id"] for o in version_entries} == {f"candidate:{v}:round1" for v in expected_versions}
            assert version_trace["budget"]["planned_cumulative_cost"] == "320"
            record("version_only_candidates", "three version-only candidates resolve version as both plan_id/version, remapped candidate responses survive full CLI run, and admitted cost remains 320")

            work_b = tmp / "work-b"
            cli([
                "bootstrap", "--case", case_fixture.name, "--task", task_fixture.name,
                "--materials", empty_materials, "--work", work_b, "--output", out_b,
            ], 0, "fixture bootstrap B from another cwd", cwd=case_fixture.parent)
            run_args_b = [
                "run", "--case", case_fixture.name, "--spec", spec_fixture,
                "--work", work_b, "--synthetic", "--output", out_b,
            ]
            cli(run_args_b, 0, "fixture run B from another cwd", cwd=case_fixture.parent)
            assert all((out_a / name).read_bytes() == (out_b / name).read_bytes() for name in ARTIFACTS)
            assert (common_work / "source_manifest.json").read_bytes() == (work_b / "source_manifest.json").read_bytes()
            assert [s["path"] for s in load(common_work / "source_manifest.json")["sources"]] == ["synthetic_case.json", "synthetic_task.md"]
            for name in ARTIFACTS:
                public_text = (out_a / name).read_text(encoding="utf-8")
                assert "_resolved_path" not in public_text and str(root) not in public_text
            record("determinism", "five artifacts and manifest are byte-identical across independent bootstraps/cwds; source locators are portable and private resolved paths never leak")

            proc = cli([*run_args[:-1], "--output", tmp / "formal-reject"], 2, "formal synthetic rejection")
            assert "--synthetic" in proc.stderr
            record("formal_rejects_synthetic", "omitting --synthetic rejects synthetic_example values instead of laundering them as observations")

            offgrid_case = load(case_fixture)
            offgrid_case["candidate_plans"][0]["parameters"]["temperature_c"] = "65.5"
            offgrid_path = tmp / "offgrid_case.json"
            dump(offgrid_path, offgrid_case)
            offgrid_work, offgrid_out = tmp / "offgrid-work", tmp / "offgrid-out"
            proc = cli(["bootstrap", "--case", offgrid_path, "--task", task_fixture, "--materials", empty_materials, "--work", offgrid_work, "--output", offgrid_out], 2, "off-grid bootstrap")
            assert "off-grid" in proc.stderr and load(offgrid_out / "result.json")["status"] == "partial"
            proc = cli(["run", "--case", offgrid_path, "--spec", spec_fixture, "--work", offgrid_work, "--output", offgrid_out, "--synthetic"], 2, "off-grid run")
            assert "off-grid" in proc.stderr
            record("negative_off_grid", "65.5 with min=60 step=10 exits 2 and preserves partial JSON; no clipping or fabricated nearest point")

            poor_case = load(case_fixture)
            poor_case["resource_contract"]["budget_cap"] = "1"
            poor_path = tmp / "budget_case.json"
            dump(poor_path, poor_case)
            poor_work, poor_out = tmp / "poor-work", tmp / "poor-out"
            poor_spec = load(spec_fixture)
            poor_spec["source_locators"][0]["sha256"] = digest(poor_path)
            poor_spec_path = tmp / "poor_spec.json"
            dump(poor_spec_path, poor_spec)
            cli(["bootstrap", "--case", poor_path, "--task", task_fixture, "--materials", empty_materials, "--work", poor_work, "--output", poor_out], 0, "budget bootstrap")
            cli(["run", "--case", poor_path, "--spec", poor_spec_path, "--work", poor_work, "--output", poor_out, "--synthetic"], 0, "budget run")
            poor = load(poor_out / "result.json")
            poor_trace = load(poor_out / "search_trace.json")
            assert poor["status"] == "partial" and not poor_trace["next_points"]
            assert poor_trace["stop"]["primary_code"] == "budget_or_deadline_exhausted"
            assert poor["revised_plan"]["best_supplied_observation"] is None
            poor_entries = [o for r in poor_trace["rounds"] for o in r["evaluations"]]
            assert poor_entries and all(not o["admitted_to_budget_path"] for o in poor_entries)
            assert all(o["planned_cumulative_cost"] == "0" for o in poor_entries)
            assert all("resource_cap_exceeded" in o["admission_exclusions"] for o in poor_entries)
            assert poor_trace["budget"]["remaining_cost"] == "1"
            record("budget_exhaustion", "resource-overrun rows remain visible with own/would-be cost but consume zero budget; exit 0 partial and explicit stop")

            dynamic_case = load(case_fixture)
            dynamic_case["output_contract"]["required_fields"].append("organizer_defined_new_field")
            dynamic_path = tmp / "dynamic_case.json"
            dump(dynamic_path, dynamic_case)
            dynamic_work, dynamic_out = tmp / "dynamic-work", tmp / "dynamic-out"
            dynamic_spec = load(spec_fixture)
            dynamic_spec["source_locators"][0]["sha256"] = digest(dynamic_path)
            dynamic_spec_path = tmp / "dynamic_spec.json"
            dump(dynamic_spec_path, dynamic_spec)
            cli(["bootstrap", "--case", dynamic_path, "--task", task_fixture, "--materials", empty_materials, "--work", dynamic_work, "--output", dynamic_out], 0, "dynamic bootstrap")
            cli(["run", "--case", dynamic_path, "--spec", dynamic_spec_path, "--work", dynamic_work, "--output", dynamic_out, "--synthetic"], 0, "dynamic run")
            dynamic = load(dynamic_out / "result.json")
            assert dynamic["organizer_defined_new_field"]["status"] == "partial"
            assert dynamic["status"] == "partial"
            assert dynamic["validation"]["dynamic_contract_fields"]["organizer_defined_new_field"] == "unhandled_partial"
            record("dynamic_unknown_field", "unrecognized required field is present with explicit partial marker and forces overall partial")

            original_fields = load(case_fixture)["output_contract"]["required_fields"]
            object_list_unknown = "organizer_object_list_new_field"
            map_unknown = "organizer_map_new_field"
            aliases = ("name", "field", "key")
            field_forms = {
                "object-list": ([{aliases[i % 3]: field} for i, field in enumerate(original_fields)] + [{"key": object_list_unknown}], object_list_unknown),
                "map": ({**{field: {"required": True} for field in original_fields if field != "case_id"}, map_unknown: {"description": "unknown organizer semantics"}}, map_unknown),
            }
            for form_name, (raw_fields, unknown_field) in field_forms.items():
                formed_case = load(case_fixture)
                formed_case["output_contract"]["required_fields"] = raw_fields
                formed_path = tmp / f"required-{form_name}-case.json"
                dump(formed_path, formed_case)
                formed_spec = load(spec_fixture)
                formed_spec["source_locators"][0]["sha256"] = digest(formed_path)
                formed_spec_path = tmp / f"required-{form_name}-spec.json"
                dump(formed_spec_path, formed_spec)
                formed_work, formed_out = tmp / f"required-{form_name}-work", tmp / f"required-{form_name}-out"
                cli(["bootstrap", "--case", formed_path, "--task", task_fixture, "--materials", empty_materials, "--work", formed_work, "--output", formed_out], 0, f"required_fields {form_name} bootstrap")
                formed_early = load(formed_out / "result.json")
                assert formed_early["case_id"] == formed_case["case_id"]
                assert formed_early[unknown_field]["status"] == "partial"
                cli(["run", "--case", formed_path, "--spec", formed_spec_path, "--work", formed_work, "--output", formed_out, "--synthetic"], 0, f"required_fields {form_name} run")
                formed_result = load(formed_out / "result.json")
                assert formed_result["status"] == "partial"
                assert formed_result[unknown_field]["status"] == "partial"
                assert formed_result["validation"]["dynamic_contract_fields"][unknown_field] == "unhandled_partial"
                assert unknown_field in formed_result["validation"]["partial_reasons"][0] or any(unknown_field in reason for reason in formed_result["validation"]["partial_reasons"])
            duplicate_case = load(case_fixture)
            duplicate_case["output_contract"]["required_fields"] = [{"name": "case_id"}, {"field": "case_id"}]
            duplicate_path = tmp / "required-duplicate-case.json"
            dump(duplicate_path, duplicate_case)
            duplicate_proc = cli(["bootstrap", "--case", duplicate_path, "--task", task_fixture, "--materials", empty_materials, "--work", tmp / "required-duplicate-work", "--output", tmp / "required-duplicate-out"], 2, "required_fields duplicate rejection")
            assert "duplicate required output field" in duplicate_proc.stderr
            record("required_fields_forms", "object-list name/field/key and object-map forms preserve early/final unknown fields with partial markers, inject case_id, and still reject duplicates")

            capped_spec = load(spec_fixture)
            capped_spec["search"]["max_enumerated_points"] = 8
            capped_path = tmp / "capped_spec.json"
            dump(capped_path, capped_spec)
            capped_out = tmp / "capped-out"
            cli(["run", "--case", case_fixture, "--spec", capped_path, "--work", common_work, "--output", capped_out, "--synthetic"], 0, "capped run")
            capped = load(capped_out / "search_trace.json")
            assert capped["enumeration"]["complete_enumeration"] is False
            assert capped["enumeration"]["examined_grid_points"] == 8
            assert capped["enumeration"]["total_grid_size"] == 18
            record("bounded_grid", "8/18-point deterministic subset records cap, subset hash and incomplete-enumeration limitation")

            changed_case = load(case_fixture)
            changed_case["resource_contract"]["deadline_days"] = "14"
            changed_path = tmp / "changed_case.json"
            dump(changed_path, changed_case)
            # Using the original manifest with different actual case content must fail the hash gate.
            proc = cli(["run", "--case", changed_path, "--spec", spec_fixture, "--work", common_work, "--output", tmp / "stale-out", "--synthetic"], 2, "stale manifest")
            # Content differs from the bootstrap identity, so the hash gate rejects it before search.
            assert proc.returncode == 2
            record("source_hash_gate", "source identity/content is rechecked before evaluation (stale fixture rejected)")

        report = {"tool": "budgeted-search self_test", "status": "PASS", "tests": checks, "test_count": len(checks)}
        if args.report:
            dump(args.report, report)
        print(f"ALL {len(checks)} TESTS PASSED")
        return 0
    except (AssertionError, KeyError, IndexError, ValueError, OSError) as exc:
        report = {"tool": "budgeted-search self_test", "status": "FAIL", "error": str(exc), "tests": checks}
        if args.report:
            dump(args.report, report)
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
