#!/usr/bin/env python3
"""Run deterministic SYNTHETIC positive, provenance, response, search, and alias tests."""
from pathlib import Path
import json
from fractions import Fraction
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback


ARTIFACTS = ["result.json", "revised_plan.json", "plan.md", "validation.json", "evidence_ledger.json",
             "sources.json", "response_tradeoff.json", "search_trace.json", "feasibility.svg"]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def blocker_ids(result):
    return {item["id"] for item in result["validation"]["blockers"]}


def assert_no_predicted_responses(search):
    forbidden = {"assay_yield", "impurity", "predicted_response", "responses", "response_values"}

    def walk(value):
        if isinstance(value, dict):
            assert not (set(value) & forbidden), "next-point evaluation contains response values"
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(search["parameter_evaluations"])
    walk(search["next_points"])
    assert search["response_model"]["status"] == "not_used"


def main():
    skill = Path(__file__).resolve().parents[1]
    examples = skill / "examples"
    output = examples / "output"
    ledger = skill / "scripts" / "ledger.py"
    ledger_api = runpy.run_path(str(ledger))
    categorical_domains = {"mode": {"type": "enum", "values": ["standard", "alpha", "zulu"]}}
    for category in ("alpha", "zulu"):
        assert ledger_api["parameter_distance"](
            {"mode": category}, {"mode": "standard"}, categorical_domains, ["mode"]
        ) == Fraction(1), "unordered enum categories must use mismatch distance 1"
    ordered_domains = {"mode": {"type": "enum", "values": ["standard", "alpha", "zulu"], "ordered": True}}
    assert ledger_api["parameter_distance"](
        {"mode": "alpha"}, {"mode": "standard"}, ordered_domains, ["mode"]
    ) == Fraction(1, 2), "explicit ordered enum retains normalized position distance"
    report = {"synthetic": True, "warning": "纯 SYNTHETIC 运行记录，不是正式案例答案、实测或测评分数。", "runs": []}
    with tempfile.TemporaryDirectory(prefix=".constraint-ledger-plus-example-", dir=examples) as temporary:
        temp = Path(temporary)

        def run(command, expected, output_dir, label):
            proc = subprocess.run([sys.executable, str(ledger)] + command, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)

            def portable_log(text):
                return text.strip().replace(str(temp), "<TEMP>").replace(str(skill), "<SKILL_DIR>")

            report["runs"].append({"label": label, "exit_code": proc.returncode,
                                   "expected_exit": expected, "stdout": portable_log(proc.stdout),
                                   "stderr": portable_log(proc.stderr)})
            if proc.returncode != expected:
                dump(output / "run_report.json", report)
                raise RuntimeError(label + ": expected " + str(expected) + ", got " + str(proc.returncode)
                                   + "; " + proc.stdout + proc.stderr)
            result_path = output_dir / "result.json"
            if not result_path.is_file():
                raise RuntimeError(label + ": result.json missing")
            return load(result_path)

        def verify_fixture(label, spec, expected, out_dir, input_dir=None):
            input_dir = input_dir or examples / "input"
            work = temp / (label + "-work")
            run(["bootstrap", "--input", str(input_dir), "--work", str(work), "--output", str(out_dir)],
                0, out_dir, label + "-bootstrap")
            spec_path = temp / (label + "-spec.json")
            dump(spec_path, spec)
            return run(["verify", "--input", str(input_dir), "--work", str(work), "--output", str(out_dir),
                        "--spec", str(spec_path)], expected, out_dir, label + "-verify")

        pos_out = output
        run(["bootstrap", "--input", str(examples / "input"), "--work", str(temp / "positive-work"), "--output", str(pos_out)],
            0, pos_out, "positive-bootstrap")
        positive = run(["verify", "--input", str(examples / "input"), "--work", str(temp / "positive-work"),
                        "--output", str(pos_out), "--spec", str(examples / "evidence_spec.json")],
                       0, pos_out, "positive-complete")
        assert positive["status"] == "complete"
        assert positive["case_id"] == "SYNTHETIC-EC02B694-001"
        assert positive["synthetic"] is True and "audit_note" in positive
        assert positive["validation"]["verified_supported_claims"] == 3
        assert positive["validation"]["scientific_validation"] == "not_performed"
        assert positive["revised_plan"]["candidate_id"] == "S-R"
        assert positive["best_supplied_evaluation"]["candidate_id"] == "S-R"
        assert positive["best_supplied_evaluation"]["utility"] == "4/5"
        tradeoff = load(pos_out / "response_tradeoff.json")
        assert tradeoff["pareto"]["layers"] == [["S-A", "S-R"]]
        assert tradeoff["utility"]["normalized_weights"] == {
            "assay_yield": "2/5", "impurity": "1/5", "total_cost": "1/5", "est_days": "1/5"}
        assert tradeoff["utility"]["regret_by_candidate"] == {"S-A": "1/5", "S-R": "0"}
        excluded = {record["candidate_id"]: record for record in tradeoff["all_evaluations"]}
        assert excluded["S-B"]["ranking_status"] == "excluded_infeasible"
        assert excluded["S-C"]["ranking_status"] == "excluded_infeasible"
        assert excluded["S-B"]["utility"] is None and excluded["S-C"]["utility"] is None
        search = load(pos_out / "search_trace.json")
        assert search["stop"]["code"] == "next_point_selected"
        assert search["enumeration"]["examined"] == 12
        assert search["enumeration"]["total_domain_points"] == 30
        assert search["enumeration"]["complete_enumeration"] is False
        assert len(search["enumeration"]["canonical_subset_sha256"]) == 64
        assert search["enumeration"]["method"] == "deterministic_domain_cover_lattice"
        assert search["enumeration"]["unique_examined"] == 12
        coverage = search["enumeration"]["axis_coverage"]
        assert all(coverage[name]["covered_fraction"] == "1" for name in ("mix_minutes", "mode", "temperature"))
        assert coverage["mix_minutes"]["covered_values"] == ["10", "20", "30"]
        assert coverage["temperature"]["covered_values"] == ["20.0", "25.0", "30.0", "35.0", "40.0"]
        anchor_ids = {anchor["candidate_id"] for anchor in search["anchors"]}
        assert "S-B" not in anchor_ids, "out-of-domain candidate must not distort geometric distance"
        anchor_audit = {record["candidate_id"]: record for record in search["anchor_audit"]}
        assert anchor_audit["S-B"]["status"] == "excluded_out_of_domain"
        assert anchor_audit["S-C"]["status"] == "accepted_domain_valid"
        assert len(search["parameter_evaluations"]) == 12 and len(search["next_points"]) == 1
        selected = search["next_points"][0]
        assert selected["parameters"] == {"mix_minutes": "30", "mode": "gentle", "temperature": "25.0"}
        assert selected["min_anchor_distance"] == "5/12"
        eligible_distances = [Fraction(record["min_anchor_distance"]) for record in search["parameter_evaluations"]
                              if not record["rejection_reasons"] and record["min_anchor_distance"] is not None]
        assert Fraction(selected["min_anchor_distance"]) == max(eligible_distances)
        assert selected["per_point_cost"] == "170"
        assert search["comparison_accounting"]["cumulative_planned_path_cost"] == "340"
        assert search["comparison_accounting"]["cumulative_planned_path_days"] == "2"
        assert search["comparison_accounting"]["alternatives_added_to_spent_cost"] is False
        assert search["comparison_accounting"]["spent_cost"] is None
        assert_no_predicted_responses(search)

        # Main result is executable/self-contained; revised_plan.json remains the raw agent identity.
        raw_revision = load(pos_out / "revised_plan.json")
        executable = positive["revised_plan"]
        assert raw_revision["candidate_id"] == "S-R" and raw_revision["version"] == "synthetic-r1"
        assert raw_revision["parameters"] == {"temperature": "20.0", "mix_minutes": "10", "mode": "gentle"}
        assert executable["agent_authored_revision"] == raw_revision
        assert executable["parameters"] == raw_revision["parameters"]
        assert executable["total_cost"] == raw_revision["total_cost"] == "170"
        assert not ({"agent_authored_revision", "best_supplied_evaluation", "next_experiments"} & set(raw_revision))
        protocol_sections = {"hypotheses", "variables", "controls", "response_metrics", "steps", "resources",
                             "time_breakdown", "risks", "exceptions", "expert_confirmations", "uncertainties"}
        assert protocol_sections <= set(executable["scientific_protocol"])
        assert all(executable["scientific_protocol"][section] for section in protocol_sections)
        assert [step["order"] for step in executable["scientific_protocol"]["steps"]] == [1, 2, 3]
        assert all(all(metric.get(key) for key in ("method", "unit", "acceptance"))
                   for metric in executable["scientific_protocol"]["response_metrics"])
        assert {"parameter_choices", "search_strategy", "stop_criteria", "bounded_enumeration"} <= set(executable["planning"])
        assert executable["best_supplied_evaluation"]["candidate_id"] == "S-R"
        assert "never a replacement" in executable["best_supplied_evaluation"]["scoped_language"]
        assert executable["response_tradeoff_summary"]["status"] == tradeoff["status"]
        assert executable["response_tradeoff_summary"]["pareto_layers"] == [["S-A", "S-R"]]
        assert executable["response_tradeoff_summary"]["no_missing_response_imputation"] is True
        assert executable["next_experiments"] == [selected]
        assert executable["next_experiments"][0]["per_point_cost"] == "170"
        assert executable["search_stop"]["code"] == "next_point_selected"
        assert executable["comparison_accounting"] == search["comparison_accounting"]
        assert "revised_plan.json" in executable["document_distinction"]
        assessments = {item["plan_id"]: item for item in positive["candidate_assessment"]}
        assert assessments["S-A"]["feasible"] and not assessments["S-B"]["feasible"]
        assert assessments["revised_plan"]["feasible"] and assessments["revised_plan"]["total_cost"] == "170"
        assert any(check["id"] == "S-B.cost.total" and check["status"] == "fail" for check in assessments["S-B"]["checks"])
        assert any(check["id"] == "S-C.budget" and check["status"] == "fail" for check in assessments["S-C"]["checks"])
        assert any(check["id"] == "S-C.deadline" and check["status"] == "fail" for check in assessments["S-C"]["checks"])
        mixer_check = next(check for check in assessments["revised_plan"]["checks"]
                           if check["id"] == "revised_plan.cost.item[1].prospective_price")
        assert mixer_check["status"] == "pass" and mixer_check["price_basis"] == "per_hour"
        assert mixer_check["candidate_quantity_unit"] == "hour"
        booking = [item for item in positive["confirmation_items"] if item.get("equipment_id") == "EQ-MIXER"]
        assert booking and booking[0]["booking"]["confirmed"] is False
        for artifact in ARTIFACTS + ["evidence_spec.template.json"]:
            assert (pos_out / artifact).is_file(), artifact

        # Scalarization must choose within the efficient set, even under zero-weight ties.
        pareto_first_spec = load(examples / "evidence_spec.json")
        for metric_id, value in (("assay_yield", "82"), ("impurity", "3")):
            pareto_first_spec["candidate_responses"]["S-R"][metric_id].update(
                value=value, basis="prospective_assumption", basis_claim_ids=[],
                rationale="SYNTHETIC prospective value for a Pareto-first zero-weight tie regression; not measured.")
        pareto_first_spec["response_ranking"]["weights"] = {
            "assay_yield": "0", "impurity": "0", "cost_weight": "1", "time_weight": "0"}
        pareto_first = verify_fixture("pareto-first-utility", pareto_first_spec, 0, temp / "pareto-first-output")
        assert pareto_first["status"] == "complete"
        pareto_first_trade = load(temp / "pareto-first-output" / "response_tradeoff.json")
        assert pareto_first_trade["pareto"]["layers"][0] == ["S-R"]
        assert pareto_first_trade["pareto"]["layers"] == [["S-R"], ["S-A"]]
        assert pareto_first_trade["utility"]["utility_by_candidate"]["S-A"] == "1"
        assert pareto_first_trade["utility"]["utility_by_candidate"]["S-R"] == "1"
        assert pareto_first["best_supplied_evaluation"]["candidate_id"] == "S-R"
        assert "first Pareto layer" in pareto_first["best_supplied_evaluation"]["selection_basis"]

        # The capped lattice must not alter complete enumeration when the cap covers the domain.
        full_domain_spec = load(examples / "evidence_spec.json")
        full_domain_spec["search_strategy"]["max_enumeration"] = 30
        full_domain = verify_fixture("complete-domain-enumeration", full_domain_spec, 0, temp / "complete-domain-output")
        full_search = load(temp / "complete-domain-output" / "search_trace.json")
        assert full_domain["status"] == "complete"
        assert full_search["enumeration"]["complete_enumeration"] is True
        assert full_search["enumeration"]["examined"] == full_search["enumeration"]["unique_examined"] == 30
        assert full_search["enumeration"]["order"] == "canonical Cartesian complete enumeration"
        full_points = {json.dumps(record["parameters"], sort_keys=True) for record in full_search["parameter_evaluations"]}
        assert len(full_points) == 30
        full_distances = [Fraction(record["min_anchor_distance"]) for record in full_search["parameter_evaluations"]
                          if not record["rejection_reasons"] and record["min_anchor_distance"] is not None]
        assert Fraction(full_search["next_points"][0]["min_anchor_distance"]) == max(full_distances)

        # Deterministic full verify rerun, including Decimal/Fraction ordering and canonical SVG/JSON.
        expected_text = {name: (pos_out / name).read_text(encoding="utf-8") for name in ARTIFACTS}
        rerun_out = temp / "deterministic-rerun-output"
        rerun = verify_fixture("deterministic-rerun", load(examples / "evidence_spec.json"), 0, rerun_out)
        assert rerun["status"] == "complete"
        for name, expected_text_value in expected_text.items():
            assert (rerun_out / name).read_text(encoding="utf-8") == expected_text_value, "nondeterministic " + name

        # A source with no response values: complete planning is honest unranked/unknown, never imputed.
        no_response_input = temp / "no-response-input"
        shutil.copytree(examples / "input", no_response_input)
        no_response_input.joinpath("source.txt").write_text(
            "SYNTHETIC SOURCE — NOT A SCIENTIFIC PUBLICATION\n"
            "Section S1. Scope\n"
            "本合成材料仅用于审计演示；未提供响应实测数据，任何候选的响应表现均为 unknown。\n"
            "Section S2. Planning convention\n"
            "所有价格均为组织者给定的 prospective price，不是供应商报价；学习计划必须在测量前由专家确认。\n",
            encoding="utf-8")
        no_response_case = load(no_response_input / "case.json")
        no_response_case["research_goal"] = "SYNTHETIC NO-RESPONSE：无来源响应值，只审计可行性，不做响应排序或 next 响应预测。"
        dump(no_response_input / "case.json", no_response_case)
        no_response_spec = load(examples / "evidence_spec.json")
        del no_response_spec["candidate_responses"]
        del no_response_spec["response_ranking"]
        del no_response_spec["search_strategy"]["per_point_cost_model"]
        no_response_spec["scientific_claims"] = [claim for claim in no_response_spec["scientific_claims"]
                                                   if claim["id"] != "C-RESPONSES"]
        scope_claim = next(claim for claim in no_response_spec["scientific_claims"] if claim["id"] == "C-SCOPE")
        scope_claim["claim"] = "本合成材料没有响应实测数据，候选响应 unknown。"
        scope_claim["evidence"][0].update(line=3, quote="本合成材料仅用于审计演示；未提供响应实测数据，任何候选的响应表现均为 unknown。")
        price_claim = next(claim for claim in no_response_spec["scientific_claims"] if claim["id"] == "C-PRICE")
        price_claim["claim"] = "本例价格仅为合成 prospective price，不是供应商报价。"
        price_claim["evidence"][0].update(section="Section S2. Planning convention", line=5,
            quote="所有价格均为组织者给定的 prospective price，不是供应商报价；学习计划必须在测量前由专家确认。")
        for container in (no_response_spec["hypotheses"], [no_response_spec["revised_plan"]]):
            for item in container:
                if "basis_claim_ids" in item:
                    item["basis_claim_ids"] = [ref for ref in item["basis_claim_ids"] if ref != "C-RESPONSES"]
        no_response_spec["hypotheses"][0]["statement"] = "没有 supplied response；只审计参数、成本和时间，不排序科学表现。"
        no_response_spec["variables"][1] = {"role": "dependent", "names": ["assay_yield", "impurity"], "status": "unmeasured_unknown"}
        for metric in no_response_spec["response_metrics"]:
            for key in ("direction", "target", "acceptable_tolerance", "dominance_tolerance"):
                metric.pop(key, None)
            metric["method"] = "NO-RESPONSE 来源没有测量值；真实 SOP 待确认。"
            metric["acceptance"] = "numeric target/direction unknown；不推断、不排序。"
        no_response_spec["steps"][1]["action"] = "没有 supplied response：保持 unranked/unknown；不读取或生成 response fixture。"
        no_response_spec["revised_plan"]["rationale"] = "只满足合成机器约束；响应 unknown，未做响应取舍。"
        no_response_spec["uncertainties"].append("NO-RESPONSE variant：来源没有响应值；不请求排序；缺 per-point 成本模型，不发布 next point。")
        no_response_out = output / "no-response"
        no_response = verify_fixture("no-response", no_response_spec, 0, no_response_out, no_response_input)
        assert no_response["validation"]["verified_supported_claims"] == 2
        assert no_response["status"] == "complete"
        no_trade = load(no_response_out / "response_tradeoff.json")
        assert no_trade["status"] == "not_requested" and no_trade["ranking_status"] == "unranked"
        assert no_trade["pareto"]["layers"] == []
        assert no_response["best_supplied_evaluation"]["status"] == "unavailable"
        assert all(record["ranking_status"] == "not_requested" for record in no_trade["all_evaluations"])
        assert all(record["responses"][metric]["value"] is None
                   for record in no_trade["all_evaluations"] for metric in ("assay_yield", "impurity"))
        no_search = load(no_response_out / "search_trace.json")
        assert no_search["stop"]["code"] == "missing_per_point_cost_model"
        assert no_search["next_points"] == []
        assert_no_predicted_responses(no_search)

        # Organizer-style version-only candidate and revised candidate version response alias.
        version_input = temp / "version-only-input"
        shutil.copytree(examples / "input", version_input)
        version_case = load(version_input / "case.json")
        del version_case["candidate_plans"][0]["candidate_id"]
        version_case["candidate_plans"][0]["version"] = "C1"
        dump(version_input / "case.json", version_case)
        version_spec = load(examples / "evidence_spec.json")
        version_spec["candidate_revisions"][0]["base_candidate_id"] = "C1"
        version_spec["candidate_revisions"][0]["version_from"] = "C1"
        version_spec["revised_plan"]["base_candidate_id"] = "C1"
        version_spec["candidate_responses"]["C1"] = version_spec["candidate_responses"].pop("S-A")
        version_spec["candidate_responses"]["synthetic-r1"] = version_spec["candidate_responses"].pop("S-R")
        version_only = verify_fixture("version-alias", version_spec, 0, temp / "version-only-output", version_input)
        assert version_only["status"] == "complete"
        version_candidate = next(item for item in version_only["candidate_assessment"] if item["plan_id"] == "C1")
        assert version_candidate["candidate_id"] == "C1" and version_candidate["version"] == "C1"
        version_trade = load(temp / "version-only-output" / "response_tradeoff.json")
        alias_records = {item["candidate_id"]: item for item in version_trade["all_evaluations"]}
        assert alias_records["C1"]["response_entry_key"] == "C1"
        assert alias_records["S-R"]["response_entry_key"] == "synthetic-r1"

        duplicate_input = temp / "duplicate-identity-input"
        shutil.copytree(examples / "input", duplicate_input)
        duplicate_case = load(duplicate_input / "case.json")
        duplicate_case["candidate_plans"][1]["candidate_id"] = "S-A"
        dump(duplicate_input / "case.json", duplicate_case)
        duplicate = verify_fixture("duplicate-identity", load(examples / "evidence_spec.json"), 4,
                                   temp / "duplicate-output", duplicate_input)
        assert duplicate["status"] == "partial"
        duplicate_blockers = blocker_ids(duplicate)
        assert "candidate_plans[0].identity.unique" in duplicate_blockers
        assert "candidate_plans[1].identity.unique" in duplicate_blockers
        assert "revised_plan.base_candidate_id" in duplicate_blockers
        duplicate_assessments = [item for item in duplicate["candidate_assessment"] if item["plan_id"] == "S-A"]
        assert len(duplicate_assessments) == 2 and all(not item["feasible"] for item in duplicate_assessments)

        # Persist one combined negative output: old arithmetic/quote plus invalid response unit and basis claim.
        negative_spec = load(examples / "evidence_spec.json")
        negative_spec["revised_plan"]["total_cost"] = "171"
        negative_spec["scientific_claims"][0]["evidence"][0]["quote"] = "这句话故意不存在，用于失败定位。"
        negative_spec["candidate_responses"]["S-R"]["assay_yield"]["unit"] = "a.u."
        negative_spec["candidate_responses"]["S-R"]["assay_yield"]["basis_claim_ids"] = ["H-RESPONSE"]
        negative = verify_fixture("negative-response-arithmetic-quote", negative_spec, 4, output / "negative")
        assert negative["status"] == "partial" and negative["case_id"] == positive["case_id"]
        negative_blockers = blocker_ids(negative)
        assert "revised_plan.cost.total" in negative_blockers
        assert "response.S-R.assay_yield.unit" in negative_blockers
        assert "response.S-R.assay_yield.basis_claim_ids" in negative_blockers
        assert any(item.startswith("C-SCOPE.evidence[") for item in negative_blockers)
        assert (output / "negative" / "feasibility.svg").is_file()

        # A specified but incomplete response contract cannot silently rank or impute S-R.
        incomplete_spec = load(examples / "evidence_spec.json")
        del incomplete_spec["candidate_responses"]["S-R"]["impurity"]
        incomplete = verify_fixture("incomplete-response", incomplete_spec, 4, temp / "incomplete-output")
        assert incomplete["status"] == "partial"
        assert "response.S-R.impurity.missing" in blocker_ids(incomplete)
        incomplete_trade = load(temp / "incomplete-output" / "response_tradeoff.json")
        incomplete_record = next(item for item in incomplete_trade["all_evaluations"] if item["candidate_id"] == "S-R")
        assert incomplete_record["ranking_status"] == "unranked_incomplete_or_invalid_response"
        assert incomplete_record["utility"] is None
        assert incomplete_record["responses"]["impurity"]["value"] is None

        # Exact per-point arithmetic is valid alone (770), but 170 revised + 770 exceeds the 900 cap.
        budget_spec = load(examples / "evidence_spec.json")
        model = budget_spec["search_strategy"]["per_point_cost_model"]
        model["cost_items"][1]["quantity"] = "12"
        model["cost_items"][1]["subtotal"] = "720"
        model["total_cost"] = "770"
        infeasible = verify_fixture("infeasible-next-budget", budget_spec, 4, temp / "infeasible-budget-output")
        infeasible_search = load(temp / "infeasible-budget-output" / "search_trace.json")
        assert infeasible_search["stop"]["code"] == "infeasible_next_point_budget"
        assert infeasible_search["next_points"] == []
        assert "search.next_point.infeasible" in blocker_ids(infeasible)
        feasible_geometry = [record for record in infeasible_search["parameter_evaluations"]
                             if record["cost_status"] == "valid_arithmetic"]
        assert feasible_geometry
        assert all(any(reason.startswith("cumulative_budget:940>900") for reason in record["rejection_reasons"])
                   for record in feasible_geometry)
        assert_no_predicted_responses(infeasible_search)

        # Unique direct legacy matches inherit omitted units, with explicit confirmation required.
        legacy_input = temp / "legacy-unit-inheritance-input"
        shutil.copytree(examples / "input", legacy_input)
        legacy_case = load(legacy_input / "case.json")
        legacy_equipment = legacy_case["resource_contract"]["equipment"][0]
        legacy_equipment.pop("billing_unit", None)
        legacy_equipment.pop("price_unit", None)
        dump(legacy_input / "case.json", legacy_case)
        legacy_spec = load(examples / "evidence_spec.json")
        for cost_item in legacy_spec["revised_plan"]["cost_items"][:2]:
            cost_item.pop("quantity_unit", None)
            cost_item.pop("unit_price_unit", None)
        legacy = verify_fixture("legacy-unit-inheritance", legacy_spec, 0, temp / "legacy-inheritance-output", legacy_input)
        assert legacy["status"] == "complete"
        legacy_assessment = next(item for item in legacy["candidate_assessment"] if item["plan_id"] == "revised_plan")
        legacy_checks = [check for check in legacy_assessment["checks"] if check["id"].endswith(".prospective_price")]
        assert len(legacy_checks) == 2 and all(check["status"] == "pass" for check in legacy_checks)
        assert all(check["unit_check"] == "inherited" for check in legacy_checks)
        assert all(check["unit_inheritance"]["confirmation_required"] is True for check in legacy_checks)
        assert legacy_checks[0]["unit_inheritance"]["quantity_unit"]["value"] == "mL"
        assert legacy_checks[0]["unit_inheritance"]["price_unit"]["value"] == "CNY/mL"
        assert legacy_checks[1]["unit_inheritance"]["quantity_unit"]["value"] == "hour"
        assert legacy_checks[1]["unit_inheritance"]["quantity_unit"]["source"] == "resource.price_per_hour"
        assert legacy_checks[1]["unit_inheritance"]["price_unit"] == {
            "value": None, "source": "resource.price_per_hour", "basis_only": True}
        inherited_confirmations = [item for item in legacy["confirmation_items"]
                                   if item.get("confirmation_type") == "inherited_cost_units"]
        assert len(inherited_confirmations) == 2
        assert all(item["status"] == "required" and item["confirmed_by_this_skill"] is False
                   for item in inherited_confirmations)

        # Explicit run/reagent/hour conflicts still fail; inheritance never overrules supplied units.
        hourly_spec = load(examples / "evidence_spec.json")
        hourly_spec["revised_plan"]["cost_items"][1]["quantity_unit"] = "run"
        hourly = verify_fixture("hourly-run-unit-mismatch", hourly_spec, 4, temp / "hourly-mismatch-output")
        assert any(item["id"] == "revised_plan.cost.item[1].prospective_price"
                   and item.get("unit_check") == "mismatch" for item in hourly["validation"]["blockers"])

        early_work = temp / "early-work"
        early_out = output / "early-partial"
        run(["bootstrap", "--input", str(examples / "input"), "--work", str(early_work), "--output", str(early_out)],
            0, early_out, "early-bootstrap")
        early = run(["verify", "--input", str(examples / "input"), "--work", str(early_work), "--output", str(early_out)],
                    2, early_out, "missing-spec-remains-partial")
        assert early["status"] == "partial"
        assert early["validation"]["failure_category"] == "missing_material"
        assert early["audit_note"]["status"] == "partial"
        assert early["response_tradeoff"]["status"] == "pending"
        assert early["search_trace"]["stop"]["code"] == "awaiting_evidence_spec"

        report["optimization_quality_regressions"] = {
            "unordered_enum_distance": {
                "standard_to_alpha": str(ledger_api["parameter_distance"](
                    {"mode": "alpha"}, {"mode": "standard"}, categorical_domains, ["mode"])),
                "standard_to_zulu": str(ledger_api["parameter_distance"](
                    {"mode": "zulu"}, {"mode": "standard"}, categorical_domains, ["mode"])),
                "ordered_standard_to_alpha": str(ledger_api["parameter_distance"](
                    {"mode": "alpha"}, {"mode": "standard"}, ordered_domains, ["mode"])),
            },
            "pareto_first_zero_weight_tie": {
                "layers": pareto_first_trade["pareto"]["layers"],
                "utilities": pareto_first_trade["utility"]["utility_by_candidate"],
                "best_supplied_evaluation": pareto_first["best_supplied_evaluation"],
            },
            "domain_cover_search": {
                "axis_coverage": search["enumeration"]["axis_coverage"],
                "anchor_audit": search["anchor_audit"],
                "baseline_prefix_next_point": {"mix_minutes": "10", "mode": "standard", "temperature": "35.0"},
                "baseline_prefix_min_anchor_distance": "1/3",
                "optimized_next_point": selected["parameters"],
                "optimized_min_anchor_distance": selected["min_anchor_distance"],
                "exact_distance_increase": "1/12",
            },
            "complete_domain_control": {
                "examined": full_search["enumeration"]["examined"],
                "unique_examined": full_search["enumeration"]["unique_examined"],
                "order": full_search["enumeration"]["order"],
                "next_point": full_search["next_points"][0]["parameters"],
                "min_anchor_distance": full_search["next_points"][0]["min_anchor_distance"],
            },
        }
        report["assertions"] = {
            "positive_complete": True, "three_verified_source_claims": True,
            "pareto_and_exact_min_max_regret_utility": True, "best_supplied_revision_not_overwritten": True,
            "bounded_search_cap_and_subset_hash": True, "exact_cumulative_next_cost": True,
            "pareto_first_utility_selection_under_zero_weight_tie": True,
            "unordered_enum_hamming_and_explicit_ordered_distance": True,
            "out_of_domain_anchors_excluded_from_maximin": True,
            "domain_cover_lattice_covers_every_axis_value_in_capped_fixture": True,
            "complete_domain_enumeration_remains_canonical_and_exhaustive": True,
            "optimized_next_point_exact_distance": "5/12",
            "no_response_prediction_for_next_points_any_run": True,
            "no_response_complete_but_unranked_and_missing_cost_stop": True,
            "invalid_response_unit_and_basis_claim_rejected": True,
            "incomplete_response_unranked_partial": True, "infeasible_next_point_budget_rejected": True,
            "legacy_unique_resource_unit_inheritance_with_confirmation": True,
            "hourly_equipment_explicit_run_unit_mismatch_rejected": True,
            "main_revised_plan_complete_and_raw_revision_retained": True,
            "negative_arithmetic_and_provenance_rejected": True, "missing_spec_early_partial": True,
            "version_candidate_and_revision_response_aliases": True, "duplicate_identity_rejected": True,
            "dynamic_required_fields_preserved": True, "deterministic_full_artifact_rerun": True,
            "booking_confirmation_retained": True, "exact_revised_total": "170",
            "exact_positive_utility": {"S-A": "3/5", "S-R": "4/5"},
        }
        report["artifact_set"] = ARTIFACTS
        report["test_counts"] = {"bootstrap_invocations": sum(item["label"].endswith("bootstrap") for item in report["runs"]),
                                 "verify_invocations": sum(item["label"].endswith(("verify", "complete", "remains-partial")) for item in report["runs"]),
                                 "focused_negative_or_edge_verify_cases": 9}
        dump(output / "run_report.json", report)
        invocation = {
            "synthetic": True, "skill_relative_invocation": "sh examples/invoke.sh",
            "manual_equivalent": [
                "python3 scripts/ledger.py bootstrap --input examples/input --work WORK --output examples/output",
                "cp examples/evidence_spec.json WORK/evidence_spec.json",
                "python3 scripts/ledger.py verify --input examples/input --work WORK --output examples/output"
            ],
            "actual_runner": "scripts/run_example.py", "positive_exit": 0, "deterministic_rerun_exit": 0,
            "no_response_exit": 0, "version_alias_exit": 0, "duplicate_identity_exit": 4,
            "negative_response_arithmetic_quote_exit": 4, "incomplete_response_exit": 4,
            "infeasible_next_budget_exit": 4, "pareto_first_utility_exit": 0, "complete_domain_enumeration_exit": 0,
            "legacy_unit_inheritance_exit": 0, "hourly_run_unit_mismatch_exit": 4, "missing_spec_exit": 2,
            "search_method": "deterministic_domain_cover_lattice with domain-valid anchors and categorical mismatch distance",
            "determinism": "all nine verify artifacts byte-identical on isolated rerun"
        }
        dump(output / "invocation.json", invocation)
    print("PASS: Pareto-first utility; categorical/ordered distances; domain-valid anchors; full-axis capped lattice; exact next distance 5/12; executable/raw plans; response/budget negatives; early partial; deterministic rerun")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        traceback.print_exc()
        print("EXAMPLE TEST FAILED: " + str(exc), file=sys.stderr)
        sys.exit(1)
