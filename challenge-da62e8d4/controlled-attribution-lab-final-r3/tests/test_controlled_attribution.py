#!/usr/bin/env python3
"""End-to-end regression, failure reproduction and determinism verification."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "controlled_attribution.py"
EXAMPLE = ROOT / "examples" / "synthetic"
RUNNER_API = runpy.run_path(str(RUNNER))


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def seal(path: Path):
    subprocess.run([sys.executable, str(RUNNER), "--seal-plan", str(path)], check=True, capture_output=True, text=True)


def execute(plan: Path, output: Path):
    return subprocess.run([sys.executable, str(RUNNER), "--plan", str(plan), "--output-dir", str(output)], capture_output=True, text=True)


def fixture(base: Path, name: str) -> Path:
    target = base / name
    shutil.copytree(EXAMPLE, target)
    return target


def projection(output: Path) -> dict:
    """Remove only timestamps, durations and absolute machine paths."""
    result = load(output / "result.json")
    report = load(output / "intervention_report.json")
    index = load(output / "runs/index.json")

    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key not in {"started_unix", "duration_seconds", "started_at", "finished_at", "resolved_path", "cwd", "path"}}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return clean({"result": result, "report": report, "index": index})


def main() -> int:
    checks = []
    with tempfile.TemporaryDirectory(prefix="controlled-attribution-regression-") as temporary:
        base = Path(temporary)
        # Positive plus zero-execution confounding preflight control.
        first = base / "first"
        proc = subprocess.run(["bash", str(EXAMPLE / "run_example.sh"), str(first)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        positive = load(first / "positive" / "result.json")
        report = load(first / "positive" / "intervention_report.json")
        expected = {"A_steps_4_to_40": "supported", "A_steps_4_to_2": "falsified", "B_seed_only": "inconclusive"}
        assert {item["variant_id"]: item["status"] for item in report["conclusions"]} == expected
        assert positive["status"] == "success" and positive["execution_command_count"] == 15
        assert load(first / "confounded" / "result.json")["execution_command_count"] == 0
        checks.append({"name": "positive_and_confounded_preflight", "status": "passed", "commands": 15})

        # Independent rerun must have identical scientific/audit projections.
        second = base / "second"
        subprocess.run([sys.executable, str(RUNNER), "--plan", str(EXAMPLE / "plan.json"), "--output-dir", str(second)], check=True, capture_output=True)
        assert projection(first / "positive") == projection(second)
        projection_hash = hashlib.sha256(json.dumps(projection(second), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        checks.append({"name": "deterministic_semantic_projection", "status": "passed", "ignored": ["timestamps", "durations", "absolute_paths"], "projection_sha256": projection_hash})

        # Failure reproduction: one nonexistent A entry must not skip B or other runs.
        failed = fixture(base, "failed")
        plan = load(failed / "plan.json")
        plan["runs"][0]["argv"][0] = "definitely-not-an-installed-program"
        plan["registration"].pop("plan_sha256", None)
        save(failed / "plan.json", plan)
        seal(failed / "plan.json")
        failed_out = base / "failed"
        proc = execute(failed / "plan.json", failed_out)
        failed_result = load(failed_out / "result.json")
        failed_index = load(failed_out / "runs/index.json")
        assert proc.returncode == 1 and failed_result["status"] == "partial"
        assert failed_result["execution_command_count"] == 15
        assert any(run["candidate"] == "B" and run["success"] for run in failed_index["runs"])
        assert any(run["launch_error"] for run in failed_index["runs"])
        checks.append({"name": "launch_failure_continues_other_candidate", "status": "passed", "status_axis": "partial"})

        # Candidate lies about tolerance: runner must detect it independently.
        liar = fixture(base, "liar")
        candidate = liar / "candidate_a.py"
        text = candidate.read_text(encoding="utf-8")
        text = text.replace('"within_preregistered_tolerance": error <= tolerance', '"within_preregistered_tolerance": not (error <= tolerance)')
        candidate.write_text(text, encoding="utf-8")
        liar_out = base / "liar"
        proc = execute(liar / "plan.json", liar_out)
        liar_result = load(liar_out / "result.json")
        liar_runs = load(liar_out / "runs/index.json")["runs"]
        assert proc.returncode == 1 and liar_result["status"] == "partial"
        assert any("numeric_claim_mismatch" in run["failures"] for run in liar_runs)
        checks.append({"name": "candidate_claim_mismatch_detected", "status": "passed", "status_axis": "partial"})

        # A hidden second change defeats the declared parameter intervention.
        hidden = fixture(base, "hidden")
        plan = load(hidden / "plan.json")
        run = next(item for item in plan["runs"] if item["run_id"] == "a_steps_40_1")
        run["argv"][run["argv"].index("--seed") + 1] = "999"
        plan["registration"].pop("plan_sha256", None)
        save(hidden / "plan.json", plan)
        seal(hidden / "plan.json")
        hidden_out = base / "hidden"
        proc = execute(hidden / "plan.json", hidden_out)
        hidden_result = load(hidden_out / "result.json")
        hidden_report = load(hidden_out / "intervention_report.json")
        affected = next(item for item in hidden_report["conclusions"] if item["variant_id"] == "A_steps_4_to_40")
        assert proc.returncode == 1 and hidden_result["status"] == "partial"
        assert affected["status"] == "inconclusive" and not affected["single_factor_mechanically_verified"]
        checks.append({"name": "hidden_second_change_blocks_attribution", "status": "passed", "verdict": "inconclusive"})

        # A parameter intervention with an extra environment change is confounded.
        env_changed = fixture(base, "env_changed")
        plan = load(env_changed / "plan.json")
        run = next(item for item in plan["runs"] if item["run_id"] == "a_steps_40_1")
        run["env"]["UNDECLARED_FLAVOR"] = "changed"
        plan["registration"].pop("plan_sha256", None)
        save(env_changed / "plan.json", plan)
        seal(env_changed / "plan.json")
        env_out = base / "env_changed"
        proc = execute(env_changed / "plan.json", env_out)
        env_result = load(env_out / "result.json")
        env_report = load(env_out / "intervention_report.json")
        affected = next(item for item in env_report["conclusions"] if item["variant_id"] == "A_steps_4_to_40")
        assert proc.returncode == 1 and env_result["status"] == "partial"
        assert affected["status"] == "inconclusive" and not affected["single_factor_mechanically_verified"]
        checks.append({"name": "parameter_plus_environment_change_blocks_attribution", "status": "passed", "verdict": "inconclusive"})

        # An environment intervention may not silently add an argv change.
        env_argv_changed = fixture(base, "env_argv_changed")
        plan = load(env_argv_changed / "plan.json")
        b_runs = [run for run in plan["runs"] if run["candidate"] == "B"]
        for run in b_runs:
            run["env"]["EXPERIMENT_FLAVOR"] = (
                "baseline" if run["role"] == "baseline" else "variant"
            )
        variant = next(item for item in plan["variants"] if item["variant_id"] == "B_seed_only")
        variant["factor"] = "environment"
        variant["changed_paths"] = ["environment.flavor"]
        variant.pop("factor_argument")
        variant["environment_key"] = "EXPERIMENT_FLAVOR"
        plan["registration"].pop("plan_sha256", None)
        save(env_argv_changed / "plan.json", plan)
        seal(env_argv_changed / "plan.json")
        env_argv_out = base / "env_argv_changed"
        proc = execute(env_argv_changed / "plan.json", env_argv_out)
        env_argv_result = load(env_argv_out / "result.json")
        env_argv_report = load(env_argv_out / "intervention_report.json")
        affected = next(item for item in env_argv_report["conclusions"] if item["variant_id"] == "B_seed_only")
        assert proc.returncode == 1 and env_argv_result["status"] == "partial"
        assert affected["status"] == "inconclusive" and not affected["single_factor_mechanically_verified"]
        checks.append({"name": "environment_plus_argv_change_blocks_attribution", "status": "passed", "verdict": "inconclusive"})

        # A failed pair must not be repaired by silently analyzing unpaired survivors.
        failed_pair = fixture(base, "failed_pair")
        candidate = failed_pair / "candidate_a.py"
        text = candidate.read_text(encoding="utf-8")
        text = text.replace(
            "    if args.steps < 1:\n",
            "    if args.steps == 40 and args.seed == 22:\n        raise SystemExit(3)\n    if args.steps < 1:\n",
        )
        candidate.write_text(text, encoding="utf-8")
        pair_out = base / "failed_pair"
        proc = execute(failed_pair / "plan.json", pair_out)
        pair_result = load(pair_out / "result.json")
        pair_report = load(pair_out / "intervention_report.json")
        affected = next(item for item in pair_report["conclusions"] if item["variant_id"] == "A_steps_4_to_40")
        assert proc.returncode == 1 and pair_result["status"] == "partial"
        assert affected["failed_runs"] == ["a_steps_40_2"]
        assert affected["status"] == "inconclusive"
        assert affected["effect_variant_minus_baseline"] is None and affected["noise_floor"] is None
        checks.append({"name": "failed_pair_never_uses_unpaired_survivors", "status": "passed", "verdict": "inconclusive"})

        # Equivalent structured tolerance declarations are a numeric convention,
        # not a scientific discrepancy.
        tolerance_object = fixture(base, "tolerance_object")
        candidate = tolerance_object / "candidate_a.py"
        text = candidate.read_text(encoding="utf-8")
        text = text.replace('"tolerance": tolerance,', '"tolerance": {"abs": tolerance, "rel": 0.0},')
        candidate.write_text(text, encoding="utf-8")
        tolerance_out = base / "tolerance_object"
        proc = execute(tolerance_object / "plan.json", tolerance_out)
        tolerance_result = load(tolerance_out / "result.json")
        assert proc.returncode == 0 and tolerance_result["status"] == "success"
        checks.append({"name": "equivalent_tolerance_object_accepted", "status": "passed"})

        # A non-boolean within-tolerance claim must not pass by string equality.
        malformed_claim = fixture(base, "malformed_claim")
        candidate = malformed_claim / "candidate_a.py"
        text = candidate.read_text(encoding="utf-8")
        text = text.replace(
            '"within_preregistered_tolerance": error <= tolerance,',
            '"within_preregistered_tolerance": "matched" if error <= tolerance else "mismatched",',
        )
        candidate.write_text(text, encoding="utf-8")
        malformed_out = base / "malformed_claim"
        proc = execute(malformed_claim / "plan.json", malformed_out)
        malformed_result = load(malformed_out / "result.json")
        malformed_runs = load(malformed_out / "runs/index.json")["runs"]
        assert proc.returncode == 1 and malformed_result["status"] == "partial"
        assert any("numeric_claim_mismatch" in run["failures"] for run in malformed_runs)
        assert RUNNER_API["numeric_claim_equal"](True, 1.0) is False
        assert RUNNER_API["numeric_claim_equal"](False, 0.0) is False
        checks.append({"name": "non_boolean_tolerance_claim_rejected", "status": "passed", "status_axis": "partial"})

        # Decimal boundary equality must not flip because of binary float ULPs.
        boundary_metric = {
            "target": 0.6,
            "tolerance": {"abs": 0.2, "rel": 0.0},
            "unit": "dimensionless",
            "definition": "synthetic boundary check",
            "aggregation": "per-run scalar",
            "target_source": "synthetic test",
            "locator": "unit test",
            "tolerance_basis": "synthetic decimal boundary fixed before execution",
        }
        boundary = RUNNER_API["target_audit"](
            0.8, boundary_metric, {"within_preregistered_tolerance": True, "tolerance": 0.2}
        )
        assert boundary["status"] == "matched"
        assert boundary["boundary_ulp_slack"] > 0
        checks.append({"name": "decimal_boundary_is_ulp_stable", "status": "passed", "boundary_ulp_slack": boundary["boundary_ulp_slack"]})

        # Placeholder tolerance provenance is not a preregistered basis.
        placeholder = fixture(base, "placeholder")
        plan = load(placeholder / "plan.json")
        plan["metric"]["tolerance_basis"] = "unknown"
        plan["registration"].pop("plan_sha256", None)
        save(placeholder / "plan.json", plan)
        seal(placeholder / "plan.json")
        placeholder_out = base / "placeholder"
        proc = execute(placeholder / "plan.json", placeholder_out)
        assert proc.returncode == 2
        assert load(placeholder_out / "result.json")["execution_command_count"] == 0
        checks.append({"name": "placeholder_tolerance_basis_rejected", "status": "passed", "commands": 0})

        # The preregistered noise epsilon is a non-negative noise scale.
        negative_epsilon = fixture(base, "negative_epsilon")
        plan = load(negative_epsilon / "plan.json")
        plan["metric"]["noise_epsilon"] = -1.0
        plan["registration"].pop("plan_sha256", None)
        save(negative_epsilon / "plan.json", plan)
        seal(negative_epsilon / "plan.json")
        negative_epsilon_out = base / "negative_epsilon"
        proc = execute(negative_epsilon / "plan.json", negative_epsilon_out)
        assert proc.returncode == 2
        assert load(negative_epsilon_out / "result.json")["execution_command_count"] == 0
        checks.append({"name": "negative_noise_epsilon_rejected", "status": "passed", "commands": 0})

        # Sealed source hash mismatch rejects before any candidate command.
        tampered = fixture(base, "tampered")
        plan = load(tampered / "plan.json")
        plan["sources"][0]["sha256"] = "0" * 64
        plan["registration"].pop("plan_sha256", None)
        save(tampered / "plan.json", plan)
        seal(tampered / "plan.json")
        tampered_out = base / "tampered"
        proc = execute(tampered / "plan.json", tampered_out)
        assert proc.returncode == 2
        assert load(tampered_out / "result.json")["execution_command_count"] == 0
        checks.append({"name": "sealed_source_hash_tamper_rejected", "status": "passed", "commands": 0})

        # Post-seal plan modification is rejected, never silently resealed.
        changed = fixture(base, "changed")
        plan = load(changed / "plan.json")
        plan["metric"]["tolerance"]["abs"] = 100.0
        save(changed / "plan.json", plan)
        changed_out = base / "changed"
        proc = execute(changed / "plan.json", changed_out)
        assert proc.returncode == 2
        assert load(changed_out / "result.json")["execution_command_count"] == 0
        checks.append({"name": "post_seal_tolerance_change_rejected", "status": "passed", "commands": 0})

    print(json.dumps({"all_passed": True, "checks": checks}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
