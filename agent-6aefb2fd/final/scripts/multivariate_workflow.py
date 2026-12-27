#!/usr/bin/env python3
"""Run and verify sealed, endpoint-specific grouped analyses.

The aggregator requires explicit columns and design. It delegates every endpoint
through artifact_consistency.py analyze/seal/verify using subprocesses and Agg.
Only endpoint-specific pairwise Holm correction is implemented; no cross-endpoint
multiplicity correction or pooled causal/independence claim is made.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import html
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import unicodedata
from typing import Any

VERSION = "1.0.0"
SCHEMA = "multivariate-workflow/1.0"
DEFAULT_ARTIFACTS = {
    "analysis_data": "analysis_data.csv",
    "exclusions": "excluded_rows.csv",
    "statistics": "statistics.json",
    "figure_manifest": "figure_manifest.json",
    "report": "report.md",
    "quality": "quality.json",
    "run_log": "run_log.json",
    "result": "result.json",
    "seal": "seal.json",
}
CONTRACT_ALIASES = {
    "analysis_data": "analysis_data",
    "cleaned_data": "analysis_data",
    "exclusions": "exclusions",
    "excluded_rows": "exclusions",
    "exceptions": "exclusions",
    "statistics": "statistics",
    "stats": "statistics",
    "figures": "figure_manifest",
    "figure_manifest": "figure_manifest",
    "plot_manifest": "figure_manifest",
    "report": "report",
    "quality": "quality",
    "quality_evidence": "quality",
    "run_log": "run_log",
    "log": "run_log",
    "result": "result",
    "seal": "seal",
}
PATH_SUFFIXES = {".csv", ".tsv", ".json", ".md", ".txt", ".png", ".svg"}
RESERVED_RESULT_KEYS = {"case_id", "status", "output_contract"}
METRIC_RE = re.compile(
    r'<span data-mv-key="([^"]+)" data-mv-value="([^"]*)">(.*?)</span>',
    flags=re.DOTALL,
)
STATS_HASH_RE = re.compile(r"<!-- multivariate-workflow statistics-sha256: ([0-9a-f]{64}) -->")
ENDPOINT_ROLES = (
    "analysis_data", "excluded_rows", "statistics", "group_summary",
    "figure_manifest", "report", "quality", "run_log", "result", "seal",
)


class WorkflowError(RuntimeError):
    """A configuration, execution, or consistency failure."""


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise WorkflowError(f"Missing JSON file: {path}") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise WorkflowError(f"Invalid UTF-8 JSON file {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def relative_posix(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def safe_output_path(root: Path, declared: str) -> Path:
    if not isinstance(declared, str) or not declared.strip():
        raise WorkflowError(f"Output path must be a nonempty string, got {declared!r}")
    candidate = Path(declared)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise WorkflowError(f"Output path must be relative and may not traverse: {declared}")
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise WorkflowError(f"Declared output path escapes output directory: {declared}") from exc
    return resolved


def assert_finite_tree(value: Any, location: str = "root") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            assert_finite_tree(child, f"{location}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            assert_finite_tree(child, f"{location}[{index}]")
    elif isinstance(value, float) and not math.isfinite(value):
        raise WorkflowError(f"Non-finite number cannot be delivered at {location}")


def values_match(actual: Any, expected: Any) -> bool:
    if isinstance(actual, dict) and isinstance(expected, dict):
        return set(actual) == set(expected) and all(values_match(actual[key], expected[key]) for key in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(values_match(a, e) for a, e in zip(actual, expected))
    if (isinstance(actual, (int, float)) and not isinstance(actual, bool)
            and isinstance(expected, (int, float)) and not isinstance(expected, bool)):
        if not math.isfinite(float(actual)) or not math.isfinite(float(expected)):
            return False
        return math.isclose(float(actual), float(expected), rel_tol=1e-12, abs_tol=1e-12)
    return actual == expected


def contract_field_specs(contract: Any) -> list[dict[str, Any]]:
    if not isinstance(contract, dict):
        raise WorkflowError("case.json output_contract must be an object")
    if "fields" not in contract:
        return [{"name": key, "declared": value} for key, value in contract.items()]
    entries = contract["fields"]
    if not isinstance(entries, list):
        raise WorkflowError("output_contract.fields must be an array")
    specs: list[dict[str, Any]] = []
    for position, entry in enumerate(entries, 1):
        if isinstance(entry, str):
            name, declared = entry, None
        elif isinstance(entry, dict):
            name = next((entry[key] for key in ("name", "field", "key") if key in entry), None)
            declared = entry.get("path", entry.get("value"))
        else:
            name, declared = None, None
        if not isinstance(name, str) or not name.strip():
            raise WorkflowError(f"Contract field {position} needs a nonempty name/field/key")
        specs.append({"name": name, "declared": declared})
    names = [spec["name"] for spec in specs]
    if len(set(names)) != len(names):
        raise WorkflowError("output_contract field names contain duplicates")
    return specs


def contract_declared_paths(contract: Any) -> list[str]:
    found: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str):
            stripped = value.strip()
            if Path(stripped).suffix.lower() in PATH_SUFFIXES and "\n" not in stripped:
                found.append(stripped)

    visit(contract)
    return sorted(set(found))


def load_case(path: Path) -> dict[str, Any]:
    case = read_json(path)
    if not isinstance(case, dict):
        raise WorkflowError("case.json must contain a JSON object")
    if not isinstance(case.get("case_id"), (str, int)):
        raise WorkflowError("case.json requires a string or integer case_id")
    case.setdefault("output_contract", {})
    if not isinstance(case["output_contract"], dict):
        raise WorkflowError("case.json output_contract must be an object")
    return case


def artifact_paths(output: Path, case: dict[str, Any]) -> dict[str, Path]:
    analysis = case.get("analysis", {})
    configured = analysis.get("artifacts", {}) if isinstance(analysis, dict) else {}
    names = dict(DEFAULT_ARTIFACTS)
    if configured:
        if not isinstance(configured, dict):
            raise WorkflowError("analysis.artifacts must be an object")
        for role, value in configured.items():
            if role not in DEFAULT_ARTIFACTS:
                raise WorkflowError(f"Unknown aggregate analysis.artifacts role: {role}")
            if not isinstance(value, str):
                raise WorkflowError(f"Artifact path for {role} must be a string")
            names[role] = value
    for spec in contract_field_specs(case.get("output_contract", {})):
        name, declared = spec["name"], spec["declared"]
        role = CONTRACT_ALIASES.get(name)
        if not role or not isinstance(declared, str) or not declared.strip():
            continue
        if Path(declared.strip()).suffix.lower() not in PATH_SUFFIXES or "\n" in declared:
            continue
        if name == "figures" and Path(declared.strip()).suffix.lower() != ".json":
            raise WorkflowError("Multi-endpoint figures is an array; declare a JSON figure_manifest path, not one PNG")
        names[role] = declared
    paths = {role: safe_output_path(output, value) for role, value in names.items()}
    reverse: dict[str, str] = {}
    for role, path in paths.items():
        relative = relative_posix(path, output)
        if relative == "endpoints" or relative.startswith("endpoints/"):
            raise WorkflowError("Top-level artifact paths may not occupy the reserved endpoints/ tree")
        if relative in reverse:
            raise WorkflowError(f"Artifact roles {reverse[relative]} and {role} share path {relative}")
        reverse[relative] = role
    return paths


def resolve_input_path(value: Any, base: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise WorkflowError("analysis.data must be a nonempty path string")
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def parse_configuration(case: dict[str, Any], case_path: Path) -> dict[str, Any]:
    analysis = case.get("analysis")
    if not isinstance(analysis, dict):
        raise WorkflowError("analysis must be an object")
    group_column = analysis.get("group_column")
    value_columns = analysis.get("value_columns")
    if not isinstance(group_column, str) or not group_column.strip():
        raise WorkflowError("Explicit analysis.group_column is required; no column guessing is performed")
    if (not isinstance(value_columns, list) or len(value_columns) < 2
            or not all(isinstance(value, str) and value.strip() for value in value_columns)):
        raise WorkflowError("analysis.value_columns must explicitly list at least two nonempty column names")
    if len(set(value_columns)) != len(value_columns):
        raise WorkflowError("analysis.value_columns contains duplicates")
    if group_column in value_columns:
        raise WorkflowError("group_column must differ from every value column")
    design = analysis.get("design")
    if isinstance(design, str):
        design = {"structure": design, "independence": "unverified"}
    if not isinstance(design, dict) or design.get("structure") != "between_subjects":
        raise WorkflowError("Only explicitly declared design.structure='between_subjects' is supported")
    independence = design.get("independence", "unverified")
    if independence not in {"unverified", "declared_by_user"}:
        raise WorkflowError("design.independence must be 'unverified' or 'declared_by_user'")
    family = analysis.get("multiplicity_family", "endpoint_specific")
    if family != "endpoint_specific":
        raise WorkflowError(
            f"Unsupported multiplicity_family {family!r}: only 'endpoint_specific' is implemented; "
            "no cross-endpoint correction or global adjusted p-values were calculated"
        )
    alpha = analysis.get("alpha", 0.05)
    if (not isinstance(alpha, (int, float)) or isinstance(alpha, bool)
            or not math.isfinite(float(alpha)) or not 0 < float(alpha) < 1):
        raise WorkflowError("analysis.alpha must be finite and strictly between 0 and 1")
    test = analysis.get("test", "auto")
    if test not in {"auto", "anova", "welch", "kruskal"}:
        raise WorkflowError("analysis.test must be one of auto, anova, welch, kruskal")
    group_order = analysis.get("group_order")
    if group_order is not None and (not isinstance(group_order, list) or not all(isinstance(x, str) for x in group_order)):
        raise WorkflowError("analysis.group_order must be a list of strings")
    endpoint_options = analysis.get("endpoint_options", {})
    if not isinstance(endpoint_options, dict):
        raise WorkflowError("analysis.endpoint_options must be an object keyed by value column")
    if set(endpoint_options) - set(value_columns):
        raise WorkflowError("analysis.endpoint_options contains an undeclared endpoint")
    figure = case.get("figure", {})
    figure_by_endpoint = case.get("figure_by_endpoint", {})
    if not isinstance(figure, dict) or not isinstance(figure_by_endpoint, dict):
        raise WorkflowError("figure and figure_by_endpoint must be objects")
    if set(figure_by_endpoint) - set(value_columns):
        raise WorkflowError("figure_by_endpoint contains an undeclared endpoint")
    data_path = resolve_input_path(analysis.get("data"), case_path.parent)
    if not data_path.is_file():
        raise WorkflowError(f"Input data file does not exist: {data_path}")
    return {
        "analysis": analysis,
        "group_column": group_column,
        "value_columns": list(value_columns),
        "design": design,
        "independence": independence,
        "multiplicity_family": family,
        "alpha": float(alpha),
        "test": test,
        "group_order": group_order,
        "endpoint_options": endpoint_options,
        "figure": figure,
        "figure_by_endpoint": figure_by_endpoint,
        "data_path": data_path,
    }


def endpoint_slug(column: str, used: set[str]) -> str:
    normalized = unicodedata.normalize("NFKC", column).casefold()
    base = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")[:64].strip("-")
    digest = hashlib.sha256(column.encode("utf-8")).hexdigest()[:10]
    if not base:
        base = f"endpoint-{digest}"
    slug = base
    if slug in used:
        slug = f"{base}-{digest}"
    if slug in used:
        raise WorkflowError(f"Could not construct a unique deterministic endpoint slug for {column!r}")
    used.add(slug)
    return slug


def endpoint_contexts(case: dict[str, Any], config: dict[str, Any], output: Path) -> list[dict[str, Any]]:
    contexts: list[dict[str, Any]] = []
    used: set[str] = set()
    for column in config["value_columns"]:
        slug = endpoint_slug(column, used)
        directory = output / "endpoints" / slug
        contexts.append({
            "endpoint": column,
            "slug": slug,
            "directory": directory,
            "case": directory / "case.json",
            "task": directory / "task.md",
            "statistics": directory / "statistics.json",
            "result": directory / "result.json",
            "seal": directory / "seal.json",
            "figure": directory / "group_summary.png",
            "figure_manifest": directory / "figure_manifest.json",
        })
    return contexts


def endpoint_case(case: dict[str, Any], config: dict[str, Any], column: str) -> dict[str, Any]:
    analysis = {
        "data": str(config["data_path"]),
        "group_column": config["group_column"],
        "value_column": column,
        "design": copy.deepcopy(config["design"]),
        "test": config["test"],
        "alpha": config["alpha"],
    }
    if config["group_order"] is not None:
        analysis["group_order"] = copy.deepcopy(config["group_order"])
    options = config["endpoint_options"].get(column, {})
    if not isinstance(options, dict) or set(options) - {"test", "alpha", "group_order"}:
        raise WorkflowError(f"endpoint_options for {column!r} supports only test, alpha, group_order")
    for key, value in options.items():
        analysis[key] = copy.deepcopy(value)
    for key in ("table", "header", "column_names", "delimiter", "encoding", "duplicate_policy", "outliers"):
        if key in config["analysis"]:
            analysis[key] = copy.deepcopy(config["analysis"][key])
    figure = copy.deepcopy(config["figure"])
    overlay = config["figure_by_endpoint"].get(column, {})
    if not isinstance(overlay, dict):
        raise WorkflowError(f"figure_by_endpoint.{column} must be an object")
    figure.update(copy.deepcopy(overlay))
    figure["title"] = f"{figure.get('title', 'Observed values and group means ±1 SD')}\nEndpoint: {column}"
    figure.setdefault("x_label", config["group_column"])
    figure.setdefault("y_label", column)
    return {
        "case_id": case["case_id"],
        "synthetic": bool(case.get("synthetic", False)),
        "analysis": analysis,
        "figure": figure,
        "output_contract": {},
        "endpoint_provenance": {
            "aggregator_schema": SCHEMA,
            "value_column": column,
            "original_output_contract_retained_at_aggregate_level": True,
        },
    }


def initial_result(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA,
        "case_id": case.get("case_id", "UNKNOWN"),
        "status": "partial",
        "summary": {},
        "artifacts": [],
        "sources": [],
        "uncertainty": ["Aggregate analysis has not completed; no cross-endpoint inference is available."],
        "change_records": [{"stage": "initialization", "change": "Wrote honest aggregate partial checkpoint."}],
        "limitations": ["No cross-endpoint multiplicity correction is implemented."],
        "errors": [],
        "output_contract": copy.deepcopy(case.get("output_contract", {})),
    }


def all_output_files(output: Path, exclude: set[Path] | None = None) -> list[Path]:
    excluded = {path.resolve() for path in (exclude or set())}
    files: list[Path] = []
    if not output.exists():
        return files
    for path in output.rglob("*"):
        if path.is_symlink():
            raise WorkflowError(f"Output symlinks are not permitted: {path}")
        if path.is_file() and path.resolve() not in excluded:
            files.append(path)
    return sorted(files, key=lambda path: relative_posix(path, output))


def file_record(path: Path, output: Path) -> dict[str, Any]:
    return {"path": relative_posix(path, output), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def result_summary(statistics: dict[str, Any], paths: dict[str, Path], output: Path) -> dict[str, Any]:
    endpoints = []
    for entry in statistics["endpoints"]:
        stats = entry["statistics"]
        endpoints.append({
            "endpoint": entry["endpoint"],
            "slug": entry["slug"],
            "status": entry["status"],
            "n_used": stats["analysis"]["n_used"],
            "n_excluded": stats["analysis"]["n_excluded"],
            "omnibus_test": stats["omnibus"]["test"],
            "omnibus_statistic": stats["omnibus"]["statistic"],
            "omnibus_p_value": stats["omnibus"]["p_value"],
            "effect_size": copy.deepcopy(stats["omnibus"]["effect_size"]),
            "statistics": entry["statistics_path"],
            "figure": entry["artifacts"]["group_summary"]["path"],
        })
    return {
        "endpoint_count": len(endpoints),
        "endpoints": endpoints,
        "multiplicity_family": "endpoint_specific",
        "cross_endpoint_adjustment": "not_performed",
        "global_adjusted_p_available": False,
        "analysis_data": relative_posix(paths["analysis_data"], output),
        "exclusions": relative_posix(paths["exclusions"], output),
        "report": relative_posix(paths["report"], output),
    }


def populate_output_contract(
    result: dict[str, Any], case: dict[str, Any], paths: dict[str, Path], output: Path,
) -> None:
    result["output_contract"] = copy.deepcopy(case.get("output_contract", {}))
    manifest_path = paths["figure_manifest"]
    figures: list[str] = []
    if manifest_path.is_file():
        manifest = read_json(manifest_path)
        figures = [entry["path"] for entry in manifest.get("figures", [])]
    for spec in contract_field_specs(case.get("output_contract", {})):
        name, declared = spec["name"], spec["declared"]
        if name in RESERVED_RESULT_KEYS:
            continue
        role = CONTRACT_ALIASES.get(name)
        existing = result.get(name)
        if name == "figures":
            result[name] = figures
        elif name == "quality_evidence":
            result[name] = [relative_posix(paths[key], output) for key in ("quality", "figure_manifest", "run_log")]
        elif role:
            result[name] = relative_posix(paths[role], output)
        elif name == "code":
            result[name] = "scripts/multivariate_workflow.py"
        elif existing is None or (isinstance(existing, str) and existing == declared):
            if isinstance(declared, str):
                result[name] = declared if Path(declared.strip()).suffix.lower() in PATH_SUFFIXES else None
            elif declared is not None:
                result[name] = copy.deepcopy(declared)
            else:
                result[name] = None
    result["unpopulated_contract_fields"] = [
        spec["name"] for spec in contract_field_specs(case.get("output_contract", {}))
        if spec["name"] not in RESERVED_RESULT_KEYS and result.get(spec["name"]) is None
    ]


def save_result(result: dict[str, Any], paths: dict[str, Path], output: Path, case: dict[str, Any]) -> None:
    result["artifacts"] = [
        file_record(path, output)
        for path in all_output_files(output, {paths["result"], paths["seal"]})
    ]
    populate_output_contract(result, case, paths, output)
    if result.get("status") == "success" and result.get("unpopulated_contract_fields"):
        result["status"] = "partial"
        result.setdefault("errors", []).append(
            "Unpopulated output_contract fields: " + ", ".join(result["unpopulated_contract_fields"])
        )
    assert_finite_tree(result)
    write_json(paths["result"], result)


def seal_output(case: dict[str, Any], output: Path, paths: dict[str, Path]) -> dict[str, Any]:
    result = read_json(paths["result"])
    seal = {
        "schema_version": SCHEMA,
        "case_id": case.get("case_id", "UNKNOWN"),
        "status": result.get("status", "partial"),
        "hash_algorithm": "sha256",
        "files": [file_record(path, output) for path in all_output_files(output, {paths["seal"]})],
    }
    write_json(paths["seal"], seal)
    return seal


def execute(command: list[str], env: dict[str, str], stage: str, run_log: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
    run_log.setdefault("commands", []).append({
        "stage": stage,
        "command": command,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    })
    return completed


def parse_verify_output(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    text = completed.stdout.strip() or completed.stderr.strip()
    try:
        outcome = json.loads(text)
    except json.JSONDecodeError:
        return {"status": "invalid", "failures": ["Endpoint verifier did not emit JSON"], "raw_output": text}
    return outcome if isinstance(outcome, dict) else {"status": "invalid", "failures": ["Endpoint verifier JSON is not an object"]}


def input_sources(
    case_path: Path, task_path: Path, data_path: Path, workflow_path: Path, primary_path: Path,
) -> list[dict[str, Any]]:
    return [
        {"role": "case", "path": str(case_path), "sha256": sha256_file(case_path)},
        {"role": "task", "path": str(task_path), "sha256": sha256_file(task_path)},
        {"role": "input_data", "path": str(data_path), "sha256": sha256_file(data_path)},
        {"role": "workflow_script", "path": str(workflow_path), "sha256": sha256_file(workflow_path)},
        {"role": "primary_script", "path": str(primary_path), "sha256": sha256_file(primary_path)},
    ]


def build_statistics(case: dict[str, Any], config: dict[str, Any], contexts: list[dict[str, Any]], output: Path) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for context in contexts:
        endpoint_result = read_json(context["result"])
        endpoint_stats = read_json(context["statistics"])
        directory = context["directory"]
        artifacts: dict[str, Any] = {}
        for role in ENDPOINT_ROLES:
            if role == "group_summary":
                filename = "group_summary.png"
            elif role == "excluded_rows":
                filename = "excluded_rows.csv"
            elif role == "report":
                filename = "report.md"
            else:
                filename = f"{role}.json"
            if role == "analysis_data":
                filename = "analysis_data.csv"
            path = directory / filename
            artifacts[role] = file_record(path, output)
        artifacts["case"] = file_record(context["case"], output)
        artifacts["task"] = file_record(context["task"], output)
        entries.append({
            "endpoint": context["endpoint"],
            "slug": context["slug"],
            "output_dir": relative_posix(directory, output),
            "status": endpoint_result.get("status"),
            "statistics_path": relative_posix(context["statistics"], output),
            "statistics_sha256": sha256_file(context["statistics"]),
            "result_path": relative_posix(context["result"], output),
            "result_sha256": sha256_file(context["result"]),
            "seal_path": relative_posix(context["seal"], output),
            "seal_sha256": sha256_file(context["seal"]),
            "artifacts": artifacts,
            "statistics": endpoint_stats,
        })
    aggregate = {
        "n_endpoints": len(entries),
        "n_total": sum(entry["statistics"]["analysis"]["n_total"] for entry in entries),
        "n_used": sum(entry["statistics"]["analysis"]["n_used"] for entry in entries),
        "n_excluded": sum(entry["statistics"]["analysis"]["n_excluded"] for entry in entries),
        "accounting_scope": "Endpoint-row bookkeeping sums, not counts of unique specimens and not a pooled independent sample.",
    }
    statistics = {
        "schema_version": SCHEMA,
        "case_id": case["case_id"],
        "synthetic": bool(case.get("synthetic", False)),
        "analysis": {
            "data_path": str(config["data_path"]),
            "data_sha256": sha256_file(config["data_path"]),
            "group_column": config["group_column"],
            "value_columns": config["value_columns"],
            "design": copy.deepcopy(config["design"]),
            "independence_machine_verified": False,
        },
        "multiplicity": {
            "family": "endpoint_specific",
            "within_endpoint_pairwise_correction": "Holm-Bonferroni",
            "cross_endpoint_adjustment": "not_performed",
            "global_adjusted_p_available": False,
            "warning": "No multiplicity correction across endpoints was performed. Endpoint-specific Holm results are not globally adjusted p-values.",
        },
        "aggregate": aggregate,
        "endpoints": entries,
    }
    assert_finite_tree(statistics)
    return statistics


def write_long_artifacts(
    config: dict[str, Any], contexts: list[dict[str, Any]], paths: dict[str, Path], output: Path,
) -> None:
    analysis_rows: list[dict[str, Any]] = []
    exclusion_rows: list[dict[str, Any]] = []
    group_column = config["group_column"]
    for context in contexts:
        endpoint = context["endpoint"]
        with context["statistics"].open("r", encoding="utf-8") as handle:
            json.load(handle)  # UTF-8/readability check; main verifier checks content.
        analysis_path = context["directory"] / "analysis_data.csv"
        with analysis_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"source_row", group_column, endpoint}
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise WorkflowError(f"Endpoint analysis_data lacks required columns: {endpoint}")
            for row in reader:
                analysis_rows.append({
                    "endpoint": endpoint,
                    "source_row": row["source_row"],
                    "group": row[group_column],
                    "value": row[endpoint],
                })
        exclusion_path = context["directory"] / "excluded_rows.csv"
        with exclusion_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"source_row", "group_raw", "value_raw", "reason"}
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise WorkflowError(f"Endpoint exclusion ledger lacks required columns: {endpoint}")
            for row in reader:
                exclusion_rows.append({
                    "endpoint": endpoint,
                    "source_row": row["source_row"],
                    "group_raw": row["group_raw"],
                    "value_raw": row["value_raw"],
                    "reason": row["reason"],
                })
    paths["analysis_data"].parent.mkdir(parents=True, exist_ok=True)
    with paths["analysis_data"].open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["endpoint", "source_row", "group", "value"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(analysis_rows)
    paths["exclusions"].parent.mkdir(parents=True, exist_ok=True)
    with paths["exclusions"].open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["endpoint", "source_row", "group_raw", "value_raw", "reason"], lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(exclusion_rows)


def build_figure_manifest(statistics: dict[str, Any], paths: dict[str, Path], output: Path) -> dict[str, Any]:
    figures = []
    for entry in statistics["endpoints"]:
        figure = entry["artifacts"]["group_summary"]
        endpoint_manifest = entry["artifacts"]["figure_manifest"]
        figures.append({
            "endpoint": entry["endpoint"],
            "slug": entry["slug"],
            "path": figure["path"],
            "sha256": sha256_file(safe_output_path(output, figure["path"])),
            "bytes": figure["bytes"],
            "endpoint_figure_manifest": endpoint_manifest["path"],
            "endpoint_figure_manifest_sha256": sha256_file(safe_output_path(output, endpoint_manifest["path"])),
            "visual_scope": "Source-row points and group means ±1 SD; no p-values or causal effects encoded.",
        })
    return {
        "schema_version": SCHEMA,
        "case_id": statistics["case_id"],
        "source_data": {
            "path": relative_posix(paths["analysis_data"], output),
            "sha256": sha256_file(paths["analysis_data"]),
            "format": "long",
            "columns": ["endpoint", "source_row", "group", "value"],
            "row_identifier_base": "1-based input record position within each endpoint, excluding header",
        },
        "figures": figures,
        "aggregation": "Each PNG is generated and independently recomputed by artifact_consistency.py from its endpoint analysis_data.csv; the aggregate long CSV is a concatenation, not a pooled analysis.",
    }


def metric(key: str, value: Any) -> str:
    encoded = html.escape(json.dumps(value, ensure_ascii=False, allow_nan=False), quote=True)
    if value is None:
        display = "NA"
    elif isinstance(value, float):
        display = f"{value:.6g}"
    else:
        display = str(value)
    return f'<span data-mv-key="{html.escape(key, quote=True)}" data-mv-value="{encoded}">{html.escape(display)}</span>'


def required_metric_keys(statistics: dict[str, Any]) -> set[str]:
    required = {
        "multiplicity.family", "multiplicity.cross_endpoint_adjustment", "multiplicity.global_adjusted_p_available",
        "aggregate.n_endpoints", "aggregate.n_total", "aggregate.n_used", "aggregate.n_excluded",
    }
    for index, entry in enumerate(statistics["endpoints"]):
        prefix = f"endpoints.{index}.statistics"
        required.update({
            f"endpoints.{index}.endpoint",
            f"{prefix}.analysis.n_total", f"{prefix}.analysis.n_used", f"{prefix}.analysis.n_excluded",
            f"{prefix}.omnibus.test", f"{prefix}.omnibus.statistic", f"{prefix}.omnibus.p_value",
            f"{prefix}.omnibus.effect_size.name", f"{prefix}.omnibus.effect_size.value",
            f"{prefix}.pairwise.correction", f"{prefix}.pairwise.family_size",
        })
        for row_index, _ in enumerate(entry["statistics"]["descriptives"]):
            for field in ("n", "mean", "sd"):
                required.add(f"{prefix}.descriptives.{row_index}.{field}")
        for row_index, _ in enumerate(entry["statistics"]["pairwise"]["comparisons"]):
            for field in ("p_unadjusted", "p_adjusted"):
                required.add(f"{prefix}.pairwise.comparisons.{row_index}.{field}")
    return required


def nested_value(root: Any, dotted: str) -> Any:
    value = root
    for component in dotted.split("."):
        if isinstance(value, dict):
            if component not in value:
                raise WorkflowError(f"Report metric key absent from statistics: {dotted}")
            value = value[component]
        elif isinstance(value, list):
            try:
                value = value[int(component)]
            except (ValueError, IndexError) as exc:
                raise WorkflowError(f"Invalid report list index in key: {dotted}") from exc
        else:
            raise WorkflowError(f"Cannot resolve report metric key: {dotted}")
    return value


def generate_report(statistics: dict[str, Any], stats_hash: str, manifest: dict[str, Any]) -> str:
    synthetic = statistics.get("synthetic", False)
    title = "SYNTHETIC / 合成示例：多终点材料分析" if synthetic else "多终点聚合分析与一致性证据"
    aggregate = statistics["aggregate"]
    multiplicity = statistics["multiplicity"]
    lines = [
        f"# {title}",
        "",
        "<!-- Generated by multivariate_workflow.py; data-mv spans are machine-backfilled. -->",
        f"<!-- multivariate-workflow statistics-sha256: {stats_hash} -->",
        "",
        f"- Case ID: `{statistics['case_id']}`",
        f"- Group variable: `{statistics['analysis']['group_column']}`. Endpoint order is explicit and preserved.",
        "",
        "> **多重性边界 / MULTIPLICITY LIMIT：仅做每个终点内部的 pairwise Holm 校正；未做跨终点校正，不提供全局 adjusted p。**",
        "",
        f"- Family: {metric('multiplicity.family', multiplicity['family'])}; cross-endpoint adjustment: {metric('multiplicity.cross_endpoint_adjustment', multiplicity['cross_endpoint_adjustment'])}.",
        f"- Global adjusted p available: {metric('multiplicity.global_adjusted_p_available', multiplicity['global_adjusted_p_available'])}.",
        "",
        "## Aggregate row accounting",
        "",
        f"Endpoints: {metric('aggregate.n_endpoints', aggregate['n_endpoints'])}; endpoint-row total: {metric('aggregate.n_total', aggregate['n_total'])}; analyzed: {metric('aggregate.n_used', aggregate['n_used'])}; excluded: {metric('aggregate.n_excluded', aggregate['n_excluded'])}.",
        "",
        "These are sums across endpoint-specific analysis tables, not unique-specimen counts or a pooled independent sample. Complete-case exclusion is repeated separately for each endpoint.",
        "",
    ]
    figure_by_endpoint = {entry["endpoint"]: entry for entry in manifest["figures"]}
    for index, entry in enumerate(statistics["endpoints"]):
        endpoint = entry["endpoint"]
        prefix = f"endpoints.{index}.statistics"
        stats = entry["statistics"]
        analysis = stats["analysis"]
        omnibus = stats["omnibus"]
        effect = omnibus["effect_size"]
        lines.extend([
            f"## Endpoint {index + 1}: `{endpoint}`",
            "",
            f"- Endpoint name: {metric(f'endpoints.{index}.endpoint', entry['endpoint'])}.",
            f"- Rows total/analyzed/excluded: {metric(prefix + '.analysis.n_total', analysis['n_total'])} / {metric(prefix + '.analysis.n_used', analysis['n_used'])} / {metric(prefix + '.analysis.n_excluded', analysis['n_excluded'])}.",
            f"- Omnibus: {metric(prefix + '.omnibus.test', omnibus['test'])}; statistic={metric(prefix + '.omnibus.statistic', omnibus['statistic'])}; p={metric(prefix + '.omnibus.p_value', omnibus['p_value'])} (unadjusted across endpoints).",
            f"- Effect: {metric(prefix + '.omnibus.effect_size.name', effect['name'])}={metric(prefix + '.omnibus.effect_size.value', effect['value'])}.",
            f"- Pairwise family: {metric(prefix + '.pairwise.correction', stats['pairwise']['correction'])}; family size={metric(prefix + '.pairwise.family_size', stats['pairwise']['family_size'])}; scope=this endpoint only.",
            "",
            "| Group | n | Mean | SD |",
            "|---|---:|---:|---:|",
        ])
        for row_index, row in enumerate(stats["descriptives"]):
            row_prefix = f"{prefix}.descriptives.{row_index}"
            lines.append(
                f"| {row['group']} | {metric(row_prefix + '.n', row['n'])} | "
                f"{metric(row_prefix + '.mean', row['mean'])} | {metric(row_prefix + '.sd', row['sd'])} |"
            )
        lines.extend([
            "",
            "| Group 1 − Group 2 | Unadjusted p | Within-endpoint Holm p |",
            "|---|---:|---:|",
        ])
        for row_index, row in enumerate(stats["pairwise"]["comparisons"]):
            row_prefix = f"{prefix}.pairwise.comparisons.{row_index}"
            lines.append(
                f"| {row['group_1']} − {row['group_2']} | {metric(row_prefix + '.p_unadjusted', row['p_unadjusted'])} | "
                f"{metric(row_prefix + '.p_adjusted', row['p_adjusted'])} |"
            )
        figure = figure_by_endpoint[endpoint]
        lines.extend([
            "",
            f"![{endpoint}: observed values and group means ±1 SD]({figure['path']})",
            "",
            f"Figure SHA-256: `{figure['sha256']}`. Full independent endpoint artifacts: `{entry['output_dir']}/`.",
            "",
        ])
    lines.extend([
        "## Limits and provenance",
        "",
        "- Independence and between-subjects design are declarations, not machine-verified facts. No pairing, repeated measures, clustering, or causal structure is inferred.",
        "- No pooled omnibus test, cross-endpoint effect, or global multiplicity-adjusted p-value is claimed. Different endpoint scales are not combined into a composite score.",
        "- The long CSV preserves endpoint, original source row, group, and value. The exclusion CSV adds endpoint and row-level reason; no imputation, deduplication, outlier deletion, or source-truth adjudication is performed.",
        "- Endpoint directories contain their own case/task, complete standard artifacts, result, and seal so the primary verifier can independently reverify each one.",
    ])
    if synthetic:
        lines.extend(["", "**SYNTHETIC / 合成示例：玩具材料数据，不是正式案例、真实实验或基准答案。**"])
    return "\n".join(lines) + "\n"


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def expected_long_rows(config: dict[str, Any], contexts: list[dict[str, Any]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    analysis_rows: list[dict[str, str]] = []
    exclusion_rows: list[dict[str, str]] = []
    group_column = config["group_column"]
    for context in contexts:
        endpoint = context["endpoint"]
        for row in read_csv_rows(context["directory"] / "analysis_data.csv"):
            analysis_rows.append({
                "endpoint": endpoint, "source_row": row["source_row"],
                "group": row[group_column], "value": row[endpoint],
            })
        for row in read_csv_rows(context["directory"] / "excluded_rows.csv"):
            exclusion_rows.append({
                "endpoint": endpoint, "source_row": row["source_row"],
                "group_raw": row["group_raw"], "value_raw": row["value_raw"], "reason": row["reason"],
            })
    return analysis_rows, exclusion_rows


def verify_report(path: Path, statistics: dict[str, Any], stats_hash: str, manifest: dict[str, Any], failures: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    match = STATS_HASH_RE.search(text)
    if not match or match.group(1) != stats_hash:
        failures.append("Aggregate report does not carry the current statistics.json SHA-256")
    matches = METRIC_RE.findall(text)
    keys = [html.unescape(item[0]) for item in matches]
    required = required_metric_keys(statistics)
    if set(keys) != required or len(keys) != len(required):
        failures.append(
            f"Aggregate report metric coverage mismatch; missing={sorted(required - set(keys))}, "
            f"extra={sorted(set(keys) - required)}, occurrences={len(keys)}, required={len(required)}"
        )
    for raw_key, raw_value, _display in matches:
        key = html.unescape(raw_key)
        try:
            reported = json.loads(html.unescape(raw_value))
            expected = nested_value(statistics, key)
            if not values_match(reported, expected):
                failures.append(f"Aggregate report metric {key} is {reported!r}, statistics value is {expected!r}")
        except Exception as exc:
            failures.append(f"Cannot verify aggregate report metric {key}: {exc}")
    expected_text = generate_report(statistics, stats_hash, manifest)
    if text != expected_text:
        failures.append("Aggregate report differs from the machine-generated statistics/report template")


def verify_output(
    case_path: Path, task_path: Path, work: Path, output: Path, script_path: Path,
) -> dict[str, Any]:
    failures: list[str] = []
    checks: list[str] = []
    endpoint_outcomes: list[dict[str, Any]] = []
    case = load_case(case_path)
    result = read_json(artifact_paths(output, case)["result"])
    try:
        config = parse_configuration(case, case_path)
        paths = artifact_paths(output, case)
        result = read_json(paths["result"])
        if result.get("case_id") != case["case_id"]:
            failures.append(f"case_id mismatch: result={result.get('case_id')!r}, case={case['case_id']!r}")
        else:
            checks.append("case_id exact match")
        if result.get("output_contract") != case["output_contract"]:
            failures.append("result.output_contract is not a verbatim copy, including fields array")
        else:
            checks.append("original output_contract verbatim, including fields array")
        if result.get("status") != "success":
            failures.append(f"Aggregate result is incomplete or failed: status={result.get('status')!r}")
        if not task_path.is_file():
            failures.append(f"task.md missing: {task_path}")
        for declared in contract_declared_paths(case["output_contract"]):
            declared_path = safe_output_path(output, declared)
            if not declared_path.is_file() or declared_path.is_symlink():
                failures.append(f"Contract-declared regular file missing or unsafe: {declared}")

        contexts = endpoint_contexts(case, config, output)
        env = os.environ.copy()
        env.update({
            "PYTHONDONTWRITEBYTECODE": "1", "MPLBACKEND": "Agg",
            "MPLCONFIGDIR": str(work / "verify-matplotlib"), "PYTHONHASHSEED": "0",
        })
        work.mkdir(parents=True, exist_ok=True)
        for context in contexts:
            command = [
                sys.executable, str(script_path), "verify",
                "--case", str(context["case"]), "--task", str(context["task"]), "--output", str(context["directory"]),
            ]
            completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
            outcome = parse_verify_output(completed)
            endpoint_result = read_json(context["result"]) if context["result"].is_file() else {}
            if completed.returncode != 0 or outcome.get("status") != "valid" or endpoint_result.get("status") != "success":
                failures.append(
                    f"Endpoint {context['endpoint']} main verifier rejected or is not success: "
                    f"returncode={completed.returncode}, verifier={outcome.get('status')}, result={endpoint_result.get('status')}"
                )
            endpoint_outcomes.append({
                "endpoint": context["endpoint"], "returncode": completed.returncode,
                "status": outcome.get("status"), "result_status": endpoint_result.get("status"),
                "failures": outcome.get("failures", []),
            })
        checks.append("every endpoint verify subprocess executed with Agg")

        statistics = read_json(paths["statistics"])
        if statistics.get("case_id") != case["case_id"]:
            failures.append("Aggregate statistics case_id mismatch")
        expected_statistics = build_statistics(case, config, contexts, output)
        if not values_match(statistics, expected_statistics):
            failures.append("Aggregate statistics endpoints array or cross-endpoint bookkeeping differs from endpoint artifacts")
        else:
            checks.append("complete endpoints summaries and aggregate row accounting recomputed")
        if statistics.get("multiplicity", {}).get("family") != "endpoint_specific":
            failures.append("Aggregate multiplicity family is not endpoint_specific")
        multiplicity = statistics.get("multiplicity", {})
        if multiplicity.get("cross_endpoint_adjustment") != "not_performed" or multiplicity.get("global_adjusted_p_available") is not False:
            failures.append("Aggregate statistics must explicitly deny cross-endpoint adjustment/global adjusted p-values")
        if statistics.get("analysis", {}).get("value_columns") != config["value_columns"]:
            failures.append("Aggregate endpoint order differs from explicit value_columns")

        expected_analysis, expected_exclusions = expected_long_rows(config, contexts)
        if read_csv_rows(paths["analysis_data"]) != expected_analysis:
            failures.append("Aggregate long analysis_data differs from endpoint analysis tables")
        if read_csv_rows(paths["exclusions"]) != expected_exclusions:
            failures.append("Aggregate exclusion ledger differs from endpoint exclusion ledgers")
        if len(expected_analysis) != statistics["aggregate"]["n_used"] or len(expected_exclusions) != statistics["aggregate"]["n_excluded"]:
            failures.append("Aggregate CSV row counts differ from cross-endpoint bookkeeping")
        checks.append("long analysis and exclusion CSV rows recomputed")

        manifest = read_json(paths["figure_manifest"])
        expected_manifest = build_figure_manifest(statistics, paths, output)
        if not values_match(manifest, expected_manifest):
            failures.append("Aggregate figure manifest links/hashes differ from actual endpoint figures")
        else:
            checks.append("all aggregate figure links and actual SHA-256 values match")
        stats_hash = sha256_file(paths["statistics"])
        verify_report(paths["report"], statistics, stats_hash, manifest, failures)

        quality = read_json(paths["quality"])
        if quality.get("status") != "success" or quality.get("case_id") != case["case_id"]:
            failures.append("Aggregate quality status/case_id mismatch")
        sources = {source.get("role"): source for source in quality.get("input_sources", [])}
        for role, actual_path in (
            ("case", case_path), ("task", task_path), ("input_data", config["data_path"]),
            ("workflow_script", Path(__file__).resolve()), ("primary_script", script_path),
        ):
            source = sources.get(role)
            if not actual_path.is_file() or not source or source.get("sha256") != sha256_file(actual_path):
                failures.append(f"Aggregate quality input hash mismatch for {role}")
        if quality.get("checks", {}).get("cross_endpoint_multiplicity_adjusted") is not False:
            failures.append("Quality must explicitly state cross_endpoint_multiplicity_adjusted=false")
        if quality.get("checks", {}).get("independence_machine_verified") is not False:
            failures.append("Quality must explicitly state independence_machine_verified=false")
        if result.get("sources") != quality.get("input_sources"):
            failures.append("Aggregate result sources differ from quality input_sources")
        if not result.get("uncertainty") or not result.get("change_records"):
            failures.append("Aggregate result requires nonempty uncertainty and change_records")

        expected_summary = result_summary(statistics, paths, output)
        if not values_match(result.get("summary"), expected_summary):
            failures.append("Aggregate result summary differs from statistics")
        expected_contract_result = copy.deepcopy(result)
        populate_output_contract(expected_contract_result, case, paths, output)
        for spec in contract_field_specs(case["output_contract"]):
            key = spec["name"]
            if key in RESERVED_RESULT_KEYS:
                continue
            if key not in result:
                failures.append(f"Top-level output_contract field {key!r} missing")
            elif not values_match(result[key], expected_contract_result.get(key)) or result[key] is None:
                failures.append(
                    f"Top-level output_contract field {key!r} actual value mismatch/null: "
                    f"actual={result.get(key)!r}, expected={expected_contract_result.get(key)!r}"
                )
        checks.append("every original contract field actual value recomputed")

        run_log = read_json(paths["run_log"])
        if run_log.get("status") != "success" or run_log.get("renderer") != "Agg":
            failures.append("Aggregate run_log is not a successful Agg run")
        if any(command.get("returncode") != 0 for command in run_log.get("commands", [])):
            failures.append("Aggregate run_log contains a failed endpoint subprocess")

        seal = read_json(paths["seal"])
        if seal.get("case_id") != case["case_id"] or seal.get("hash_algorithm") != "sha256":
            failures.append("Aggregate seal case_id/hash algorithm mismatch")
        if seal.get("status") != result.get("status"):
            failures.append("Aggregate seal status differs from result status")
        actual_sealed_paths = {
            relative_posix(path, output): path for path in all_output_files(output, {paths["seal"]})
        }
        sealed_records: dict[str, dict[str, Any]] = {}
        for record in seal.get("files", []):
            relative = record.get("path")
            if not isinstance(relative, str):
                failures.append("Aggregate seal contains a non-string path")
                continue
            if relative in sealed_records:
                failures.append(f"Aggregate seal contains duplicate path: {relative}")
            sealed_records[relative] = record
            path = safe_output_path(output, relative)
            if path.is_symlink() or not path.is_file():
                failures.append(f"Aggregate sealed file missing/symlink: {relative}")
            elif sha256_file(path) != record.get("sha256") or path.stat().st_size != record.get("bytes"):
                failures.append(f"Hash or byte-size mismatch: {relative}")
        if set(sealed_records) != set(actual_sealed_paths):
            failures.append(
                f"Aggregate seal coverage mismatch; missing={sorted(set(actual_sealed_paths)-set(sealed_records))}, "
                f"stale={sorted(set(sealed_records)-set(actual_sealed_paths))}"
            )
        if relative_posix(paths["result"], output) not in sealed_records:
            failures.append("Aggregate result.json is not sealed")
        actual_artifact_paths = {
            relative_posix(path, output): path
            for path in all_output_files(output, {paths["result"], paths["seal"]})
        }
        result_records = {record.get("path"): record for record in result.get("artifacts", [])}
        if set(result_records) != set(actual_artifact_paths):
            failures.append("Aggregate result artifacts do not exactly cover actual non-result/non-seal files")
        for relative, path in actual_artifact_paths.items():
            record = result_records.get(relative)
            if record and (record.get("sha256") != sha256_file(path) or record.get("bytes") != path.stat().st_size):
                failures.append(f"Aggregate result artifact hash/size stale: {relative}")
        checks.append("aggregate seal/result hashes, sizes, paths, and exact coverage examined")
    except Exception as exc:
        failures.append(f"{type(exc).__name__}: {exc}")
    return {
        "status": "valid" if not failures else "invalid",
        "case_id": case.get("case_id"),
        "result_status": result.get("status"),
        "multiplicity_family": (
            case.get("analysis", {}).get("multiplicity_family", "endpoint_specific")
            if isinstance(case.get("analysis"), dict) else "unknown"
        ),
        "cross_endpoint_adjustment": "not_performed",
        "checks": checks,
        "endpoints": endpoint_outcomes,
        "failures": failures,
    }


def run_workflow(args: argparse.Namespace) -> int:
    case_path = Path(args.case).resolve()
    task_path = Path(args.task).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    script_path = Path(args.script).resolve()
    case: dict[str, Any] = {"case_id": "UNKNOWN", "output_contract": {}}
    paths = {role: output / name for role, name in DEFAULT_ARTIFACTS.items()}
    result = initial_result(case)
    run_log: dict[str, Any] = {
        "schema_version": SCHEMA, "case_id": "UNKNOWN", "tool_version": VERSION,
        "status": "partial", "renderer": "Agg", "stages": [], "commands": [], "errors": [],
    }
    config: dict[str, Any] | None = None
    output_claimed = False
    try:
        output.mkdir(parents=True, exist_ok=True)
        if any(output.iterdir()):
            raise WorkflowError("run requires a new or empty output directory; refusing to mix stale aggregate artifacts")
        output_claimed = True
        if not script_path.is_file():
            raise WorkflowError(f"Primary artifact_consistency.py script does not exist: {script_path}")
        case = load_case(case_path)
        if not task_path.is_file():
            raise WorkflowError(f"Task file does not exist: {task_path}")
        paths = artifact_paths(output, case)
        result = initial_result(case)
        run_log["case_id"] = case["case_id"]
        write_json(paths["quality"], {
            "schema_version": SCHEMA, "case_id": case["case_id"], "status": "partial",
            "checks": {"cross_endpoint_multiplicity_adjusted": False, "independence_machine_verified": False},
            "errors": [], "limitations": ["Run has not completed."],
        })
        write_json(paths["run_log"], run_log)
        save_result(result, paths, output, case)
        config = parse_configuration(case, case_path)
        sources = input_sources(case_path, task_path, config["data_path"], Path(__file__).resolve(), script_path)
        run_log["stages"].append({"stage": "partial_checkpoint_and_explicit_configuration", "status": "completed"})
        contexts = endpoint_contexts(case, config, output)
        env = os.environ.copy()
        env.update({
            "PYTHONDONTWRITEBYTECODE": "1", "MPLBACKEND": "Agg",
            "MPLCONFIGDIR": str(work / "matplotlib"), "PYTHONHASHSEED": "0",
        })
        work.mkdir(parents=True, exist_ok=True)
        failed_endpoints: list[str] = []
        for context in contexts:
            endpoint = context["endpoint"]
            context["directory"].mkdir(parents=True, exist_ok=True)
            write_json(context["case"], endpoint_case(case, config, endpoint))
            write_text(context["task"], task_path.read_text(encoding="utf-8"))
            common = ["--case", str(context["case"]), "--task", str(context["task"]), "--output", str(context["directory"])]
            analyze = execute([
                sys.executable, str(script_path), "analyze", *common,
                "--work", str(work / "endpoints" / context["slug"]),
            ], env, f"{endpoint}.analyze", run_log)
            seal = execute([
                sys.executable, str(script_path), "seal", "--case", str(context["case"]),
                "--output", str(context["directory"]),
            ], env, f"{endpoint}.seal", run_log)
            verified = execute([
                sys.executable, str(script_path), "verify", *common,
            ], env, f"{endpoint}.verify", run_log)
            outcome = parse_verify_output(verified)
            context["verify_outcome"] = outcome
            endpoint_status = None
            if context["result"].is_file():
                endpoint_status = read_json(context["result"]).get("status")
            if (analyze.returncode != 0 or seal.returncode != 0 or verified.returncode != 0
                    or outcome.get("status") != "valid" or endpoint_status != "success"):
                failed_endpoints.append(endpoint)
            run_log["stages"].append({
                "stage": f"endpoint:{endpoint}", "slug": context["slug"],
                "analyze_returncode": analyze.returncode, "seal_returncode": seal.returncode,
                "verify_returncode": verified.returncode, "verify_status": outcome.get("status"),
                "result_status": endpoint_status,
            })
            write_json(paths["run_log"], run_log)
        if failed_endpoints:
            raise WorkflowError(
                "One or more endpoints failed analyze/seal/verify or remained partial: " + ", ".join(failed_endpoints)
            )
        run_log["stages"].append({"stage": "all_endpoint_analyze_seal_verify", "status": "completed"})
        write_long_artifacts(config, contexts, paths, output)
        statistics = build_statistics(case, config, contexts, output)
        write_json(paths["statistics"], statistics)
        stats_hash = sha256_file(paths["statistics"])
        manifest = build_figure_manifest(statistics, paths, output)
        write_json(paths["figure_manifest"], manifest)
        write_text(paths["report"], generate_report(statistics, stats_hash, manifest))
        limitations = [
            "Only endpoint-specific pairwise Holm correction is implemented; no cross-endpoint correction or global adjusted p-values are available.",
            "Study-unit independence is not machine-verified; no pairing, repeated measures, clustering, or causal structure is inferred.",
            "Aggregate row totals are endpoint-row bookkeeping, not unique-specimen counts or pooled inference.",
            "Complete-case screening is endpoint-specific; no imputation, outlier deletion, deduplication, or source-truth adjudication is performed.",
        ]
        quality = {
            "schema_version": SCHEMA,
            "case_id": case["case_id"],
            "status": "success",
            "input_sources": sources,
            "checks": {
                "explicit_group_and_at_least_two_value_columns": True,
                "all_endpoint_analyze_seal_verify_returned_success": True,
                "aggregate_long_data_and_exclusions_concatenated": True,
                "figure_links_hashed": True,
                "report_machine_backfilled": True,
                "cross_endpoint_multiplicity_adjusted": False,
                "global_adjusted_p_available": False,
                "independence_machine_verified": False,
            },
            "row_accounting": copy.deepcopy(statistics["aggregate"]),
            "software": {"python": platform.python_version(), "renderer": "Agg"},
            "limitations": limitations,
            "errors": [],
        }
        write_json(paths["quality"], quality)
        run_log["status"] = "success"
        run_log["stages"].extend([
            {"stage": "aggregate_long_data_statistics_figures_report_quality", "status": "completed"},
            {"stage": "aggregate_seal", "status": "completed"},
            {"stage": "aggregate_verify", "status": "deferred", "command": "Run multivariate_workflow.py verify; its exit code is authoritative"},
        ])
        write_json(paths["run_log"], run_log)
        result.update({
            "status": "success",
            "summary": result_summary(statistics, paths, output),
            "sources": sources,
            "uncertainty": limitations,
            "limitations": limitations,
            "change_records": [
                {
                    "stage": "endpoints",
                    "change": f"Executed analyze/seal/verify for {len(contexts)} explicit endpoints; retained independent artifacts under endpoints/.",
                },
                {
                    "stage": "aggregate_rows",
                    "change": f"Concatenated {statistics['aggregate']['n_used']} analyzed endpoint rows and {statistics['aggregate']['n_excluded']} exclusions with endpoint labels.",
                },
                {"stage": "multiplicity", "change": "Declared endpoint_specific family; no cross-endpoint adjusted p-values were invented."},
                {"stage": "report", "change": "Backfilled aggregate report metrics from statistics.json and actual figure hashes."},
            ],
            "errors": [],
        })
        save_result(result, paths, output, case)
        if result.get("status") != "success":
            raise WorkflowError("Aggregate result could not populate every original output_contract field")
        missing_contract = [
            declared for declared in contract_declared_paths(case["output_contract"])
            if safe_output_path(output, declared).resolve() != paths["seal"].resolve()
            and not safe_output_path(output, declared).is_file()
        ]
        if missing_contract:
            raise WorkflowError("Declared output_contract files were not produced: " + ", ".join(missing_contract))
        seal_output(case, output, paths)
        print(json.dumps({
            "status": "success", "case_id": case["case_id"], "output": str(output),
            "endpoints": config["value_columns"], "multiplicity_family": "endpoint_specific",
            "cross_endpoint_adjustment": "not_performed",
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        if not output_claimed:
            print(json.dumps({
                "status": "partial", "case_id": case.get("case_id", "UNKNOWN"), "error": message,
                "output_modified": False, "cross_endpoint_adjustment": "not_performed",
            }, ensure_ascii=False), file=sys.stderr)
            return 1
        result["status"] = "partial"
        result.setdefault("errors", []).append(message)
        result.setdefault("uncertainty", []).append(message)
        result.setdefault("limitations", []).append(
            "Aggregate run is incomplete; absent outputs are not negative findings and no cross-endpoint correction was performed."
        )
        run_log["status"] = "partial"
        run_log.setdefault("errors", []).append(message)
        try:
            if config is not None:
                sources = input_sources(case_path, task_path, config["data_path"], Path(__file__).resolve(), script_path)
                result["sources"] = sources
            else:
                try:
                    original_analysis = case.get("analysis", {})
                    original_data = resolve_input_path(original_analysis.get("data"), case_path.parent)
                    sources = input_sources(
                        case_path, task_path, original_data, Path(__file__).resolve(), script_path,
                    )
                    result["sources"] = sources
                except Exception:
                    sources = result.get("sources", [])
            write_json(paths["quality"], {
                "schema_version": SCHEMA, "case_id": case.get("case_id", "UNKNOWN"), "status": "partial",
                "input_sources": sources,
                "checks": {"cross_endpoint_multiplicity_adjusted": False, "independence_machine_verified": False},
                "limitations": result["limitations"], "errors": result["errors"],
            })
            write_json(paths["run_log"], run_log)
            save_result(result, paths, output, case)
            seal_output(case, output, paths)
        except Exception as nested:
            print(json.dumps({
                "status": "partial", "error": message, "partial_write_error": f"{type(nested).__name__}: {nested}",
            }, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps({
            "status": "partial", "case_id": case.get("case_id", "UNKNOWN"), "error": message,
            "cross_endpoint_adjustment": "not_performed",
        }, ensure_ascii=False), file=sys.stderr)
        return 1


def run_verify(args: argparse.Namespace) -> int:
    case_path = Path(args.case).resolve()
    try:
        outcome = verify_output(
            case_path, Path(args.task).resolve(), Path(args.work).resolve(),
            Path(args.output).resolve(), Path(args.script).resolve(),
        )
    except Exception as exc:
        case_id: Any = "UNKNOWN"
        try:
            case_id = load_case(case_path).get("case_id", "UNKNOWN")
        except Exception:
            pass
        outcome = {
            "status": "invalid", "case_id": case_id, "result_status": None,
            "checks": [], "endpoints": [], "failures": [f"{type(exc).__name__}: {exc}"],
        }
    stream = sys.stdout if outcome["status"] == "valid" else sys.stderr
    print(json.dumps(outcome, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False), file=stream)
    return 0 if outcome["status"] == "valid" else 1


def parser() -> argparse.ArgumentParser:
    default_script = Path(__file__).resolve().with_name("artifact_consistency.py")
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--version", action="version", version=f"multivariate-workflow {VERSION}")
    commands = root.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Run, seal, and verify every endpoint, then aggregate and seal")
    run.add_argument("--case", default="/input/case.json")
    run.add_argument("--task", default="/input/task.md")
    run.add_argument("--work", default="/app/work")
    run.add_argument("--output", default="/app/output")
    run.add_argument("--script", default=str(default_script), help="Path to primary artifact_consistency.py")
    run.set_defaults(function=run_workflow)
    verify = commands.add_parser("verify", help="Re-run every endpoint verifier and verify the aggregate without modifying output")
    verify.add_argument("--case", default="/input/case.json")
    verify.add_argument("--task", default="/input/task.md")
    verify.add_argument("--work", default="/app/work")
    verify.add_argument("--output", default="/app/output")
    verify.add_argument("--script", default=str(default_script), help="Path to primary artifact_consistency.py")
    verify.set_defaults(function=run_verify)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return int(args.function(args))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    sys.dont_write_bytecode = True
    raise SystemExit(main())
