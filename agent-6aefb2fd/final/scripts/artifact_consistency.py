#!/usr/bin/env python3
"""Deterministic grouped analysis with sealed, machine-verifiable artifacts.

This tool deliberately does not adjudicate source truth, infer independent study
units, or make causal claims. It analyzes one explicitly declared numeric variable
across explicitly declared between-subject groups and traces every delivered value.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import html
import importlib
import json
import math
import os
from pathlib import Path
import platform
import re
import sqlite3
import sys
from typing import Any, Iterable

VERSION = "2.0.0"
SCHEMA = "artifact-consistency/2.0"
DEFAULT_ARTIFACTS = {
    "analysis_data": "analysis_data.csv",
    "exclusions": "excluded_rows.csv",
    "statistics": "statistics.json",
    "figure": "group_summary.png",
    "figure_manifest": "figure_manifest.json",
    "report": "report.md",
    "quality": "quality.json",
    "run_log": "run_log.json",
    "cleaning_log": "cleaning_log.json",
    "outlier_flags": "outlier_flags.csv",
    "exceptions_file": "exceptions.json",
    "result": "result.json",
    "seal": "seal.json",
}
CONTRACT_ALIASES = {
    "analysis_data": "analysis_data",
    "cleaned_data": "analysis_data",
    "cleaned_table": "analysis_data",
    "analysis_table": "analysis_data",
    "exclusions": "exclusions",
    "excluded_rows": "exclusions",
    "exceptions": "exceptions_file",
    "statistics": "statistics",
    "stats": "statistics",
    "statistical_results": "statistics",
    "figure": "figure",
    "figures": "figure",
    "plot": "figure",
    "figure_manifest": "figure_manifest",
    "figures_manifest": "figure_manifest",
    "plot_manifest": "figure_manifest",
    "report": "report",
    "quality": "quality",
    "quality_evidence": "quality",
    "cleaning_log": "cleaning_log",
    "outlier_flags": "outlier_flags",
    "run_log": "run_log",
    "exceptions": "exclusions",
    "log": "run_log",
    "result": "result",
    "seal": "seal",
}
PATH_SUFFIXES = {".csv", ".tsv", ".json", ".md", ".txt", ".png", ".svg"}
RESERVED_RESULT_KEYS = {"case_id", "status", "output_contract"}
METRIC_RE = re.compile(
    r'<span data-ac-key="([^"]+)" data-ac-value="([^"]*)">(.*?)</span>',
    flags=re.DOTALL,
)
STATS_HASH_RE = re.compile(r"<!-- artifact-consistency statistics-sha256: ([0-9a-f]{64}) -->")


class ConsistencyError(RuntimeError):
    """An input, analysis, or consistency failure suitable for a partial result."""


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConsistencyError(f"Missing JSON file: {path}") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ConsistencyError(f"Invalid UTF-8 JSON file {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def assert_finite_tree(value: Any, location: str = "root") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            assert_finite_tree(child, f"{location}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            assert_finite_tree(child, f"{location}[{index}]")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ConsistencyError(f"Non-finite number cannot be delivered at {location}")


def relative_posix(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def safe_output_path(root: Path, declared: str) -> Path:
    if not isinstance(declared, str) or not declared.strip():
        raise ConsistencyError(f"Output path must be a nonempty string, got {declared!r}")
    candidate = Path(declared)
    root_resolved = root.resolve()
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ConsistencyError(f"Declared output path escapes output directory: {declared}") from exc
    return resolved


def contract_declared_paths(contract: Any) -> list[str]:
    """Extract file-looking contract values; prose and numeric requirements are not paths."""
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


def contract_field_specs(contract: Any) -> list[dict[str, Any]]:
    """Normalize flat and nested field contracts without discarding the original object."""
    if not isinstance(contract, dict):
        raise ConsistencyError("case.json output_contract must be an object")
    if "fields" not in contract:
        return [{"name": key, "declared": value} for key, value in contract.items()]
    entries = contract["fields"]
    if not isinstance(entries, list):
        raise ConsistencyError("output_contract.fields must be an array")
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
            raise ConsistencyError(f"Contract field {position} needs a nonempty name/field/key")
        specs.append({"name": name, "declared": declared})
    names = [spec["name"] for spec in specs]
    if len(set(names)) != len(names):
        raise ConsistencyError("output_contract field names contain duplicates")
    return specs


def artifact_paths(output: Path, case: dict[str, Any]) -> dict[str, Path]:
    analysis = case.get("analysis", {})
    configured = analysis.get("artifacts", {}) if isinstance(analysis, dict) else {}
    names = dict(DEFAULT_ARTIFACTS)
    if configured:
        if not isinstance(configured, dict):
            raise ConsistencyError("analysis.artifacts must be an object")
        for role, value in configured.items():
            if role not in DEFAULT_ARTIFACTS:
                raise ConsistencyError(f"Unknown analysis.artifacts role: {role}")
            if not isinstance(value, str):
                raise ConsistencyError(f"Artifact path for {role} must be a string")
            names[role] = value
    contract = case.get("output_contract", {})
    for spec in contract_field_specs(contract):
        role = CONTRACT_ALIASES.get(spec["name"])
        declared = spec["declared"]
        if (role and isinstance(declared, str) and declared.strip()
                and Path(declared.strip()).suffix.lower() in PATH_SUFFIXES and "\n" not in declared):
            names[role] = declared
    paths = {role: safe_output_path(output, value) for role, value in names.items()}
    reverse: dict[str, str] = {}
    for role, path in paths.items():
        relative = relative_posix(path, output)
        if relative in reverse:
            raise ConsistencyError(f"Artifact roles {reverse[relative]} and {role} share path {relative}")
        reverse[relative] = role
    return paths


def attach_output_contract(result: dict[str, Any], case: dict[str, Any]) -> None:
    """Retain the contract verbatim; actual field values are populated at save time."""
    contract = copy.deepcopy(case.get("output_contract", {}))
    contract_field_specs(contract)
    result["output_contract"] = contract


def populate_output_contract(result: dict[str, Any], case: dict[str, Any], paths: dict[str, Path], output: Path) -> None:
    for spec in contract_field_specs(case.get("output_contract", {})):
        name, declared = spec["name"], spec["declared"]
        if name in RESERVED_RESULT_KEYS:
            continue
        role = CONTRACT_ALIASES.get(name)
        existing = result.get(name)
        if name == "figures" and role:
            result[name] = [relative_posix(paths[role], output)]
        elif name == "quality_evidence" and role:
            result[name] = [relative_posix(paths[item], output) for item in ("quality", "cleaning_log", "outlier_flags", "figure_manifest", "run_log")]
        elif name == "exceptions":
            if isinstance(declared, str) and Path(declared.strip()).suffix.lower() in PATH_SUFFIXES:
                result[name] = declared
            else:
                result[name] = copy.deepcopy(result.get("exceptions", []))
        elif role:
            if isinstance(declared, str) and Path(declared.strip()).suffix.lower() in PATH_SUFFIXES:
                result[name] = declared
            else:
                result[name] = relative_posix(paths[role], output)
        elif name == "code":
            result[name] = "scripts/artifact_consistency.py"
        elif existing is None or (isinstance(existing, str) and existing == declared):
            # Descriptions and type labels are requirements, not actual results.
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


def initial_result(case: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema_version": SCHEMA,
        "case_id": case.get("case_id", "UNKNOWN"),
        "status": "partial",
        "summary": {},
        "artifacts": [],
        "sources": [],
        "uncertainty": ["Analysis has not completed; no inferential result is available yet."],
        "change_records": [{"stage": "initialization", "change": "Wrote honest partial result before analysis."}],
        "limitations": [],
        "errors": [],
    }
    attach_output_contract(result, case)
    return result


def load_case(path: Path) -> dict[str, Any]:
    case = read_json(path)
    if not isinstance(case, dict):
        raise ConsistencyError("case.json must contain a JSON object")
    if "case_id" not in case or not isinstance(case["case_id"], (str, int)):
        raise ConsistencyError("case.json requires a string or integer case_id")
    if "output_contract" not in case:
        case["output_contract"] = {}
    if not isinstance(case["output_contract"], dict):
        raise ConsistencyError("case.json output_contract must be an object")
    return case


def apply_cli_configuration(case: dict[str, Any], args: argparse.Namespace, case_path: Path) -> tuple[dict[str, Any], Path | None]:
    configured = copy.deepcopy(case)
    config_path: Path | None = None
    if getattr(args, "config", None):
        config_path = Path(args.config).resolve()
        overlay = read_json(config_path)
        if not isinstance(overlay, dict):
            raise ConsistencyError("--config must contain a JSON object")
        for key in ("case_id", "output_contract"):
            if key in overlay and overlay[key] != case.get(key):
                raise ConsistencyError(f"--config may not replace original {key}")
        for key in ("analysis", "figure"):
            if key in overlay:
                configured[key] = copy.deepcopy(overlay[key])
    analysis = configured.setdefault("analysis", {})
    if not isinstance(analysis, dict):
        raise ConsistencyError("analysis must be an object")
    overrides = {
        "data": getattr(args, "data", None),
        "group_column": getattr(args, "group_column", None),
        "value_column": getattr(args, "value_column", None),
    }
    for key, value in overrides.items():
        if value is not None:
            analysis[key] = value
    if getattr(args, "design", None):
        analysis["design"] = {"structure": args.design, "independence": "unverified"}
    return configured, config_path


def resolve_input_path(value: Any, base: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConsistencyError("analysis.data must be a nonempty path string")
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def import_scientific_stack() -> dict[str, Any]:
    modules: dict[str, Any] = {}
    missing: list[str] = []
    for name in ("numpy", "pandas", "scipy", "matplotlib"):
        try:
            modules[name] = importlib.import_module(name)
        except (ImportError, OSError) as exc:
            missing.append(f"{name}: {exc}")
    if missing:
        raise ConsistencyError("Required scientific software unavailable; no statistics were invented: " + " | ".join(missing))
    modules["matplotlib"].use("Agg")
    try:
        modules["pyplot"] = importlib.import_module("matplotlib.pyplot")
    except (ImportError, OSError) as exc:
        raise ConsistencyError(f"Matplotlib Agg renderer unavailable: {exc}") from exc
    return modules


def _looks_like_header(rows: list[list[str]]) -> bool:
    """Conservative header detection for delimited data.

    A header is likely when the first row is systematically less numeric than later
    rows. Fully numeric first rows (for example headerless Iris/Wine snapshots) are
    retained as data. Explicit ``header`` configuration always overrides this guess.
    """
    if not rows:
        return True
    width = max((len(row) for row in rows), default=0)
    if width == 0:
        return True

    def numeric_flags(row: list[str]) -> list[bool]:
        flags: list[bool] = []
        for value in row[:width]:
            text = value.strip()
            try:
                number = float(text)
                flags.append(math.isfinite(number))
            except ValueError:
                flags.append(False)
        return flags + [False] * (width - len(flags))

    first = numeric_flags(rows[0])
    later = [numeric_flags(row) for row in rows[1:]]
    if not later:
        return any(not flag for flag in first)
    first_rate = sum(first) / width
    later_rate = sum(sum(flags) for flags in later) / (width * len(later))
    if later_rate - first_rate >= 0.25:
        return True
    if first_rate >= 0.99:
        return False
    # Mixed first rows are ambiguous. A row containing recognizable field names is
    # treated as a header; otherwise preserve the first record as data.
    named = sum(bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_. -]*", value.strip())) for value in rows[0])
    return named >= max(2, (width + 1) // 2)


def read_table(data_path: Path, pd: Any, analysis: dict[str, Any] | None = None) -> Any:
    if not data_path.is_file():
        raise ConsistencyError(f"Input data file does not exist: {data_path}")
    analysis = analysis or {}
    suffix = data_path.suffix.lower()
    try:
        if suffix in {".sqlite", ".sqlite3", ".db"}:
            table = analysis.get("table")
            if not isinstance(table, str) or not table.strip():
                raise ConsistencyError("SQLite input requires explicit analysis.table")
            quoted = '"' + table.replace('"', '""') + '"'
            with sqlite3.connect(data_path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
                connection.execute("PRAGMA query_only = ON")
                found = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name = ?",
                    (table,),
                ).fetchone()
                if not found:
                    raise ConsistencyError(f"SQLite table/view does not exist: {table}")
                return pd.read_sql_query(f"SELECT * FROM {quoted}", connection)
        if suffix == ".csv":
            delimiter = analysis.get("delimiter", ",")
            encoding = analysis.get("encoding", "utf-8-sig")
        elif suffix in {".tsv", ".tab"}:
            delimiter = analysis.get("delimiter", "\t")
            encoding = analysis.get("encoding", "utf-8-sig")
        elif suffix == ".json":
            return pd.read_json(data_path, orient="records")
        else:
            raise ConsistencyError(f"Unsupported data extension {suffix}; use CSV, TSV, JSON records, or SQLite")
        if not isinstance(delimiter, str) or len(delimiter) != 1:
            raise ConsistencyError("analysis.delimiter must be one character")
        header_setting = analysis.get("header", "auto")
        if header_setting is True or header_setting == "true":
            return pd.read_csv(data_path, sep=delimiter, encoding=encoding, header=0)
        names = analysis.get("column_names")
        if header_setting is False or header_setting == "false":
            if names is not None and (not isinstance(names, list) or not all(isinstance(name, str) and name for name in names)):
                raise ConsistencyError("analysis.column_names must be a list of nonempty strings")
            return pd.read_csv(data_path, sep=delimiter, encoding=encoding, header=None, names=names)
        if header_setting not in {"auto", None}:
            raise ConsistencyError("analysis.header must be true, false, or 'auto'")
        # Read a bounded sample without consuming the first record as a header.
        sample = pd.read_csv(data_path, sep=delimiter, encoding=encoding, header=None, nrows=25, dtype=str)
        rows = sample.fillna("").values.tolist()
        has_header = _looks_like_header(rows)
        if has_header:
            return pd.read_csv(data_path, sep=delimiter, encoding=encoding, header=0)
        if names is not None:
            if not isinstance(names, list) or not all(isinstance(name, str) and name for name in names):
                raise ConsistencyError("analysis.column_names must be a list of nonempty strings")
        else:
            names = [f"column_{index + 1}" for index in range(sample.shape[1])]
        return pd.read_csv(data_path, sep=delimiter, encoding=encoding, header=None, names=names)
    except ConsistencyError:
        raise
    except Exception as exc:
        raise ConsistencyError(f"Could not parse {data_path}: {type(exc).__name__}: {exc}") from exc


def json_value(value: Any) -> Any:
    """Convert numpy/pandas scalars without allowing NaN into JSON."""
    if value is None:
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def prepare_analysis_data(frame: Any, group_column: str, value_column: str, pd: Any, np: Any, analysis: dict[str, Any] | None = None) -> tuple[Any, list[dict[str, Any]], dict[str, int]]:
    analysis = analysis or {}
    if group_column not in frame.columns:
        raise ConsistencyError(f"Explicit group column is absent: {group_column}")
    if value_column not in frame.columns:
        raise ConsistencyError(f"Explicit numeric column is absent: {value_column}")
    if group_column == value_column:
        raise ConsistencyError("group_column and value_column must differ")
    if len(frame) == 0:
        raise ConsistencyError("Input table has no rows")

    group_raw = frame[group_column]
    value_raw = frame[value_column]
    group_missing = group_raw.isna() | group_raw.astype(str).str.strip().eq("")
    numeric = pd.to_numeric(value_raw, errors="coerce")
    value_missing = value_raw.isna() | value_raw.astype(str).str.strip().eq("")
    nonnumeric = numeric.isna() & ~value_missing
    infinite = numeric.notna() & ~np.isfinite(numeric.astype(float))

    duplicate_policy = analysis.get("duplicate_policy", "keep")
    if duplicate_policy not in {"keep", "drop"}:
        raise ConsistencyError("analysis.duplicate_policy must be 'keep' or 'drop'")
    duplicate_mask = frame.duplicated(keep="first")
    first_for_duplicate: dict[int, int] = {}
    if bool(duplicate_mask.any()):
        seen: dict[tuple[Any, ...], int] = {}
        for position, row in enumerate(frame.itertuples(index=False, name=None)):
            key = tuple("" if pd.isna(value) else value for value in row)
            if key in seen:
                first_for_duplicate[position] = seen[key]
            else:
                seen[key] = position

    exclusions: list[dict[str, Any]] = []
    reasons: dict[str, int] = {}
    keep: list[bool] = []
    for index in range(len(frame)):
        reason = None
        if duplicate_policy == "drop" and bool(duplicate_mask.iloc[index]):
            reason = "duplicate_row"
        elif bool(group_missing.iloc[index]):
            reason = "missing_or_blank_group"
        elif bool(value_missing.iloc[index]):
            reason = "missing_or_blank_value"
        elif bool(nonnumeric.iloc[index]):
            reason = "nonnumeric_value"
        elif bool(infinite.iloc[index]):
            reason = "infinite_value"
        keep.append(reason is None)
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
            record = {
                "source_row": index + 1,
                "group_raw": "" if bool(group_missing.iloc[index]) else str(group_raw.iloc[index]),
                "value_raw": "" if pd.isna(value_raw.iloc[index]) else str(value_raw.iloc[index]),
                "reason": reason,
            }
            if reason == "duplicate_row":
                record["duplicate_of"] = first_for_duplicate[index] + 1
            exclusions.append(record)

    used = frame.loc[keep].copy()
    used.insert(0, "source_row", [int(index) + 1 for index in frame.index[keep]])
    used[group_column] = used[group_column].astype(str).str.strip()
    used[value_column] = pd.to_numeric(used[value_column], errors="raise").astype(float)
    used = used[["source_row", group_column, value_column]]
    if used.empty:
        raise ConsistencyError("No complete numeric rows remain; exclusions are recorded but inference is impossible")
    duplicate_of: dict[int, int] = {}
    if duplicate_policy == "keep" and first_for_duplicate:
        for position, first in first_for_duplicate.items():
            if keep[position]:
                duplicate_of[position + 1] = first + 1
    if duplicate_of:
        used["__duplicate_of"] = [duplicate_of.get(int(row)) for row in used["source_row"]]

    outlier_policy = analysis.get("outliers", "none")
    if outlier_policy not in {"flag", "none"}:
        raise ConsistencyError("analysis.outliers must be 'flag' or 'none'; automatic deletion is not supported")
    outlier_rows: list[dict[str, Any]] = []
    if outlier_policy == "flag":
        values = used[value_column].to_numpy(dtype=float)
        q1, q3 = (float(value) for value in np.quantile(values, [0.25, 0.75], method="linear"))
        iqr = q3 - q1
        flags: list[bool] = []
        for source_row, value in zip(used["source_row"].tolist(), values.tolist()):
            flagged = iqr > 0.0 and (value < q1 - 1.5 * iqr or value > q3 + 1.5 * iqr)
            flags.append(bool(flagged))
            if flagged:
                outlier_rows.append({"source_row": int(source_row), "column": value_column, "value": value, "action": "flag_only"})
        used["__iqr_flag"] = flags

    counts = {
        "n_total": int(len(frame)),
        "n_used": int(len(used)),
        "n_excluded": int(len(exclusions)),
        "n_duplicate_rows_detected": int(len(first_for_duplicate)),
        "n_duplicate_rows_dropped": int(sum(1 for row in exclusions if row["reason"] == "duplicate_row")),
        "n_outlier_cells_flagged": int(len(outlier_rows)),
    }
    return used, exclusions, counts


def write_exclusions(path: Path, exclusions: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["source_row", "group_raw", "value_raw", "reason", "duplicate_of"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(exclusions)


def write_outlier_flags(path: Path, used: Any, value_column: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["source_row", "column", "value", "action"], lineterminator="\n")
        writer.writeheader()
        if used is not None and "__iqr_flag" in used.columns:
            for _, row in used.loc[used["__iqr_flag"].astype(bool)].iterrows():
                writer.writerow({"source_row": int(row["source_row"]), "column": value_column, "value": row[value_column], "action": "flag_only"})


def ordered_groups(used: Any, group_column: str, requested: Any) -> list[str]:
    observed = set(str(value) for value in used[group_column].unique())
    if requested is None:
        return sorted(observed)
    if not isinstance(requested, list) or not all(isinstance(value, str) for value in requested):
        raise ConsistencyError("analysis.group_order must be a list of strings")
    if len(requested) != len(set(requested)):
        raise ConsistencyError("analysis.group_order contains duplicates")
    if set(requested) != observed:
        raise ConsistencyError(f"group_order mismatch: requested={sorted(requested)}, observed={sorted(observed)}")
    return list(requested)


def descriptive_rows(used: Any, group_column: str, value_column: str, groups: list[str], np: Any, stats: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for group in groups:
        values = used.loc[used[group_column] == group, value_column].to_numpy(dtype=float)
        n = int(values.size)
        if n < 2:
            raise ConsistencyError(f"Group {group!r} has fewer than two usable rows; supported inference requires n >= 2 per group")
        mean = float(np.mean(values))
        sd = float(np.std(values, ddof=1))
        sem = sd / math.sqrt(n)
        critical = float(stats.t.ppf(0.975, n - 1))
        rows.append({
            "group": group,
            "n": n,
            "mean": mean,
            "sd": sd,
            "sem": float(sem),
            "mean_ci95_low": float(mean - critical * sem),
            "mean_ci95_high": float(mean + critical * sem),
            "median": float(np.median(values)),
            "q1": float(np.quantile(values, 0.25, method="linear")),
            "q3": float(np.quantile(values, 0.75, method="linear")),
            "min": float(np.min(values)),
            "max": float(np.max(values)),
        })
    return rows


def shapiro_record(values: Any, stats: Any, np: Any) -> dict[str, Any]:
    n = int(values.size)
    record: dict[str, Any] = {"n": n, "statistic": None, "p_value": None, "status": "not_run"}
    if n < 3:
        record["reason"] = "Shapiro-Wilk requires at least three observations"
    elif n > 5000:
        record["reason"] = "Shapiro-Wilk is restricted here to n <= 5000"
    elif bool(np.all(values == values[0])):
        record["reason"] = "Constant values make the normality diagnostic undefined"
    else:
        result = stats.shapiro(values)
        record.update({"statistic": float(result.statistic), "p_value": float(result.pvalue), "status": "computed", "reason": None})
    return record


def diagnostic_block(arrays: list[Any], groups: list[str], descriptives: list[dict[str, Any]], np: Any, stats: Any) -> dict[str, Any]:
    residuals = np.concatenate([values - np.mean(values) for values in arrays])
    per_group = {group: shapiro_record(values, stats, np) for group, values in zip(groups, arrays)}
    residual = shapiro_record(residuals, stats, np)
    try:
        levene = stats.levene(*arrays, center="median")
        levene_statistic = float(levene.statistic)
        levene_p = float(levene.pvalue)
        levene_record = {
            "center": "median",
            "statistic": levene_statistic if math.isfinite(levene_statistic) else None,
            "p_value": levene_p if math.isfinite(levene_p) else None,
            "status": "computed" if math.isfinite(levene_p) else "undefined",
        }
    except Exception as exc:
        levene_record = {"center": "median", "statistic": None, "p_value": None, "status": "undefined", "reason": str(exc)}
    zero_variance = [row["group"] for row in descriptives if row["sd"] == 0.0]
    return {
        "residual_normality_shapiro": residual,
        "group_normality_shapiro": per_group,
        "variance_levene": levene_record,
        "zero_variance_groups": zero_variance,
        "interpretation_caution": "A nonsignificant diagnostic does not prove normality or equal variances; diagnostics do not establish independent sampling.",
        "auto_selection_rule": "Kruskal-Wallis if residual or any group Shapiro p<0.01, any group n<3, or any zero within-group variance; otherwise Welch ANOVA if Levene p<0.05; otherwise classical one-way ANOVA. Undefined diagnostics trigger Kruskal-Wallis in auto mode.",
    }


def choose_test(requested: str, diagnostics: dict[str, Any]) -> str:
    if requested not in {"auto", "anova", "welch", "kruskal"}:
        raise ConsistencyError("analysis.test must be one of auto, anova, welch, kruskal")
    if requested != "auto":
        return requested
    residual_p = diagnostics["residual_normality_shapiro"]["p_value"]
    group_records = diagnostics["group_normality_shapiro"].values()
    group_small_or_nonnormal = any(record["p_value"] is None or record["p_value"] < 0.01 for record in group_records)
    levene_p = diagnostics["variance_levene"]["p_value"]
    if residual_p is None or residual_p < 0.01 or group_small_or_nonnormal or diagnostics["zero_variance_groups"]:
        return "kruskal"
    if levene_p is None:
        return "kruskal"
    if levene_p < 0.05:
        return "welch"
    return "anova"


def descriptive_eta_squared(arrays: list[Any], np: Any) -> float:
    all_values = np.concatenate(arrays)
    grand = float(np.mean(all_values))
    ss_between = float(sum(values.size * (float(np.mean(values)) - grand) ** 2 for values in arrays))
    ss_total = float(np.sum((all_values - grand) ** 2))
    if ss_total == 0.0:
        raise ConsistencyError("All analysis values are identical; omnibus inference and eta squared are undefined")
    return ss_between / ss_total


def run_omnibus(method: str, arrays: list[Any], groups: list[str], np: Any, stats: Any) -> dict[str, Any]:
    k = len(arrays)
    n_total = int(sum(values.size for values in arrays))
    if k < 2:
        raise ConsistencyError("At least two groups are required")
    result: dict[str, Any] = {"test": method, "groups": groups, "n_total": n_total}
    if method == "anova":
        test = stats.f_oneway(*arrays)
        statistic, p_value = float(test.statistic), float(test.pvalue)
        all_values = np.concatenate(arrays)
        grand = float(np.mean(all_values))
        ss_between = float(sum(values.size * (float(np.mean(values)) - grand) ** 2 for values in arrays))
        ss_within = float(sum(np.sum((values - np.mean(values)) ** 2) for values in arrays))
        ss_total = ss_between + ss_within
        if ss_total == 0.0 or ss_within == 0.0:
            raise ConsistencyError("Classical ANOVA is undefined with zero total or within-group sum of squares")
        ms_within = ss_within / (n_total - k)
        eta = ss_between / ss_total
        omega = (ss_between - (k - 1) * ms_within) / (ss_total + ms_within)
        result.update({
            "statistic_name": "F", "statistic": statistic, "df1": k - 1, "df2": n_total - k,
            "p_value": p_value,
            "effect_size": {"name": "eta_squared", "value": eta, "formula": "SS_between / SS_total"},
            "additional_effect_sizes": [{"name": "omega_squared", "value": omega, "formula": "(SS_between-(k-1)*MS_within)/(SS_total+MS_within)"}],
        })
    elif method == "welch":
        if any(float(np.var(values, ddof=1)) == 0.0 for values in arrays):
            raise ConsistencyError("Welch ANOVA is undefined when a group has zero within-group variance")
        ns = np.array([values.size for values in arrays], dtype=float)
        means = np.array([np.mean(values) for values in arrays], dtype=float)
        variances = np.array([np.var(values, ddof=1) for values in arrays], dtype=float)
        weights = ns / variances
        weight_sum = float(np.sum(weights))
        weighted_mean = float(np.sum(weights * means) / weight_sum)
        correction_sum = float(np.sum((1.0 - weights / weight_sum) ** 2 / (ns - 1.0)))
        if correction_sum == 0.0:
            raise ConsistencyError("Welch ANOVA degrees of freedom are undefined")
        numerator = float(np.sum(weights * (means - weighted_mean) ** 2) / (k - 1))
        denominator = 1.0 + 2.0 * (k - 2) / (k * k - 1) * correction_sum
        statistic = numerator / denominator
        df2 = (k * k - 1) / (3.0 * correction_sum)
        p_value = float(stats.f.sf(statistic, k - 1, df2))
        result.update({
            "statistic_name": "Welch F", "statistic": statistic, "df1": k - 1, "df2": df2,
            "p_value": p_value,
            "effect_size": {"name": "descriptive_eta_squared", "value": descriptive_eta_squared(arrays, np), "formula": "Unweighted observed SS_between / SS_total; descriptive, not a Welch-specific explained-variance estimate"},
        })
    else:
        test = stats.kruskal(*arrays, nan_policy="raise")
        statistic, p_value = float(test.statistic), float(test.pvalue)
        if not math.isfinite(statistic) or not math.isfinite(p_value):
            raise ConsistencyError("Kruskal-Wallis returned an undefined result")
        epsilon = (statistic - k + 1) / (n_total - k) if n_total > k else None
        result.update({
            "statistic_name": "H", "statistic": statistic, "df1": k - 1, "df2": None,
            "p_value": p_value,
            "effect_size": {"name": "epsilon_squared", "value": epsilon, "formula": "(H-k+1)/(N-k)"},
        })
    if not finite_number(result["statistic"]) or not finite_number(result["p_value"]):
        raise ConsistencyError("Omnibus test returned a non-finite statistic or p-value")
    return result


def hedges_g(x: Any, y: Any, np: Any) -> float | None:
    nx, ny = x.size, y.size
    pooled_df = nx + ny - 2
    pooled_variance = ((nx - 1) * np.var(x, ddof=1) + (ny - 1) * np.var(y, ddof=1)) / pooled_df
    difference = float(np.mean(x) - np.mean(y))
    if pooled_variance == 0:
        return 0.0 if difference == 0 else None
    correction = 1.0 - 3.0 / (4.0 * pooled_df - 1.0)
    return float(correction * difference / math.sqrt(pooled_variance))


def holm_adjust(comparisons: list[dict[str, Any]]) -> None:
    m = len(comparisons)
    valid = sorted([(index, item["p_unadjusted"]) for index, item in enumerate(comparisons) if item["p_unadjusted"] is not None], key=lambda pair: (pair[1], pair[0]))
    running = 0.0
    for rank, (index, p_value) in enumerate(valid):
        adjusted = min(1.0, (m - rank) * p_value)
        running = max(running, adjusted)
        comparisons[index]["p_adjusted"] = float(running)


def pairwise_tests(method: str, arrays: list[Any], groups: list[str], np: Any, stats: Any) -> dict[str, Any]:
    comparisons: list[dict[str, Any]] = []
    warnings: list[str] = []
    for left in range(len(groups)):
        for right in range(left + 1, len(groups)):
            x, y = arrays[left], arrays[right]
            mean_difference = float(np.mean(x) - np.mean(y))
            if method == "kruskal":
                test = stats.mannwhitneyu(x, y, alternative="two-sided", method="auto")
                p_value = float(test.pvalue)
                u_value = float(test.statistic)
                effect = {"name": "rank_biserial", "value": 2.0 * u_value / (x.size * y.size) - 1.0}
                test_name = "Mann-Whitney U (two-sided)"
                statistic = u_value
            else:
                equal_var = method == "anova"
                test = stats.ttest_ind(x, y, equal_var=equal_var)
                statistic = float(test.statistic)
                p_value = float(test.pvalue)
                effect = {"name": "hedges_g", "value": hedges_g(x, y, np)}
                test_name = "Student t (two-sided, pooled variance)" if equal_var else "Welch t (two-sided)"
            if not math.isfinite(p_value):
                p_out = None
                warnings.append(f"Undefined pairwise p-value for {groups[left]} vs {groups[right]}; Holm adjustment is unavailable for this pair")
            else:
                p_out = p_value
            comparisons.append({
                "group_1": groups[left], "group_2": groups[right], "test": test_name,
                "statistic": statistic if math.isfinite(statistic) else None,
                "mean_difference_group1_minus_group2": mean_difference,
                "p_unadjusted": p_out, "p_adjusted": None, "effect_size": effect,
            })
    holm_adjust(comparisons)
    return {"correction": "Holm-Bonferroni", "family_size": len(comparisons), "comparisons": comparisons, "warnings": warnings}


def metric(key: str, value: Any, display: str | None = None) -> str:
    encoded = html.escape(json.dumps(value, ensure_ascii=False, allow_nan=False), quote=True)
    if display is None:
        if value is None:
            display = "NA"
        elif isinstance(value, float):
            display = f"{value:.6g}"
        else:
            display = str(value)
    return f'<span data-ac-key="{html.escape(key, quote=True)}" data-ac-value="{encoded}">{html.escape(display)}</span>'


def generate_report(case: dict[str, Any], statistics: dict[str, Any], stats_hash: str, paths: dict[str, Path], output: Path) -> str:
    analysis = statistics["analysis"]
    omnibus = statistics["omnibus"]
    pairwise = statistics["pairwise"]
    synthetic = bool(case.get("synthetic", False))
    title = "SYNTHETIC / 合成示例：分组数值分析" if synthetic else "分组数值分析与一致性证据"
    lines = [
        f"# {title}",
        "",
        "<!-- This report is generated by artifact_consistency.py; numeric spans are machine-backfilled. -->",
        f"<!-- artifact-consistency statistics-sha256: {stats_hash} -->",
        "",
        f"- Case ID: `{case['case_id']}`",
        f"- Group variable: `{analysis['group_column']}`; numeric variable: `{analysis['value_column']}`.",
        f"- Rows: total {metric('analysis.n_total', analysis['n_total'])}, analyzed {metric('analysis.n_used', analysis['n_used'])}, excluded from this analysis {metric('analysis.n_excluded', analysis['n_excluded'])}.",
        f"- Exclusions are complete-case exclusions for these two variables plus any explicitly configured exact-duplicate drop. Duplicate policy: `{analysis['duplicate_policy']}`; outlier policy: `{analysis['outlier_policy']}`. No imputation, outlier deletion, or source-truth adjudication was performed.",
        "",
        "## Descriptive statistics",
        "",
        "SD uses denominator n−1. Mean CI uses the t distribution and is descriptive, not proof of independent sampling.",
        "",
        "| Group | n | Mean | SD | Median | Min | Max |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for index, row in enumerate(statistics["descriptives"]):
        prefix = f"descriptives.{index}"
        lines.append(
            f"| {row['group']} | {metric(prefix + '.n', row['n'])} | {metric(prefix + '.mean', row['mean'])} | "
            f"{metric(prefix + '.sd', row['sd'])} | {metric(prefix + '.median', row['median'])} | "
            f"{metric(prefix + '.min', row['min'])} | {metric(prefix + '.max', row['max'])} |"
        )
    effect = omnibus["effect_size"]
    df_text = f"df1={metric('omnibus.df1', omnibus['df1'])}, df2={metric('omnibus.df2', omnibus['df2'])}"
    lines.extend([
        "",
        "## Omnibus inference",
        "",
        f"Selected test: {metric('omnibus.test', omnibus['test'])}; statistic {metric('omnibus.statistic', omnibus['statistic'])}; {df_text}; p={metric('omnibus.p_value', omnibus['p_value'])}.",
        "",
        f"Primary effect size: {metric('omnibus.effect_size.name', effect['name'])} = {metric('omnibus.effect_size.value', effect['value'])}. Formula: {effect['formula']}.",
        "",
        "The automatic choice is a declared diagnostic rule, not a guarantee that model assumptions hold. Independence is not machine-verified; no causal interpretation is made.",
        "",
        "## Pairwise comparisons",
        "",
        f"Family-wise adjustment: {metric('pairwise.correction', pairwise['correction'])} across all pairwise comparisons.",
        "",
        "| Group 1 − Group 2 | Mean difference | Unadjusted p | Holm-adjusted p | Effect |",
        "|---|---:|---:|---:|---:|",
    ])
    for index, row in enumerate(pairwise["comparisons"]):
        prefix = f"pairwise.comparisons.{index}"
        pair_effect = row["effect_size"]
        lines.append(
            f"| {row['group_1']} − {row['group_2']} | {metric(prefix + '.mean_difference_group1_minus_group2', row['mean_difference_group1_minus_group2'])} | "
            f"{metric(prefix + '.p_unadjusted', row['p_unadjusted'])} | {metric(prefix + '.p_adjusted', row['p_adjusted'])} | "
            f"{metric(prefix + '.effect_size.name', pair_effect['name'])}={metric(prefix + '.effect_size.value', pair_effect['value'])} |"
        )
    lines.extend([
        "",
        "## Figure lineage and artifacts",
        "",
        f"The figure plots source rows and group means ±1 SD from `{relative_posix(paths['analysis_data'], output)}`. Its group/value columns, source-row membership, aggregations, and source hash are recorded in `{relative_posix(paths['figure_manifest'], output)}`.",
        "",
        "PNG error bars are SD, not standard errors or confidence intervals. Axis labels and aggregation level must be interpreted accordingly.",
        "",
        "## Limits",
        "",
        "- The declared between-subjects structure is a user input. Repeated measures, clustering, pairing, and unit-of-analysis errors are not automatically detected.",
        "- A significant result is not evidence of causality. Diagnostic p-values are not binary proofs of assumptions.",
        "- Missing, blank, nonnumeric, and infinite values in the two analysis columns are excluded and listed. Exact duplicates and IQR flags are recorded according to the declared policies; other data-quality issues remain the user's responsibility.",
    ])
    if synthetic:
        lines.extend(["", "**SYNTHETIC / 合成示例：玩具数据，不是正式案例、真实实验或基准答案。**"])
    return "\n".join(lines) + "\n"


def generate_figure(used: Any, groups: list[str], descriptives: list[dict[str, Any]], analysis: dict[str, Any], figure_config: dict[str, Any], case: dict[str, Any], figure_path: Path, np: Any, plt: Any) -> None:
    group_column, value_column = analysis["group_column"], analysis["value_column"]
    fig, ax = plt.subplots(figsize=(8.0, 5.2), dpi=140)
    for index, (group, summary) in enumerate(zip(groups, descriptives)):
        values = used.loc[used[group_column] == group, value_column].to_numpy(dtype=float)
        offsets = np.linspace(-0.12, 0.12, values.size) if values.size > 1 else np.array([0.0])
        ax.scatter(np.full(values.size, index) + offsets, values, s=25, alpha=0.72, color="#3973ac", edgecolors="white", linewidths=0.35, zorder=2)
        ax.errorbar([index], [summary["mean"]], yerr=[summary["sd"]], fmt="D", markersize=7, color="#b33b32", ecolor="#b33b32", capsize=5, linewidth=1.5, zorder=3)
    ax.set_xticks(range(len(groups)), groups)
    ax.set_xlabel(str(figure_config.get("x_label", group_column)))
    ax.set_ylabel(str(figure_config.get("y_label", value_column)))
    title = str(figure_config.get("title", "Observed values and group means ±1 SD"))
    if case.get("synthetic"):
        title = "SYNTHETIC EXAMPLE\n" + title
    ax.set_title(title)
    ax.grid(axis="y", alpha=0.22, linewidth=0.7)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    figure_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(figure_path, format="png", metadata={"Software": f"artifact-consistency {VERSION}"})
    plt.close(fig)


def software_versions(modules: dict[str, Any]) -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "numpy": modules["numpy"].__version__,
        "pandas": modules["pandas"].__version__,
        "scipy": modules["scipy"].__version__,
        "matplotlib": modules["matplotlib"].__version__,
        "renderer": "Agg",
    }


def artifact_records(paths: dict[str, Path], output: Path, roles: Iterable[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for role in roles:
        path = paths[role]
        if path.is_file():
            records.append({"role": role, "path": relative_posix(path, output), "sha256": sha256_file(path), "bytes": path.stat().st_size})
    return records


def save_result(result: dict[str, Any], paths: dict[str, Path], output: Path, case: dict[str, Any]) -> None:
    result["artifacts"] = artifact_records(paths, output, [role for role in DEFAULT_ARTIFACTS if role not in {"result", "seal"}])
    populate_output_contract(result, case, paths, output)
    if result.get("status") == "success" and result.get("unpopulated_contract_fields"):
        result["status"] = "partial"
        result.setdefault("errors", []).append(
            "Unpopulated output_contract fields: " + ", ".join(result["unpopulated_contract_fields"])
        )
    assert_finite_tree(result)
    write_json(paths["result"], result)


def run_analysis(args: argparse.Namespace) -> int:
    case_path = Path(args.case).resolve()
    task_path = Path(args.task).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    case: dict[str, Any] = {"case_id": "UNKNOWN", "output_contract": {}}
    paths = {role: output / name for role, name in DEFAULT_ARTIFACTS.items()}
    result = initial_result(case)
    try:
        case = load_case(case_path)
        if not task_path.is_file():
            raise ConsistencyError(f"Task file does not exist: {task_path}")
        configured, config_path = apply_cli_configuration(case, args, case_path)
        paths = artifact_paths(output, configured)
        result = initial_result(case)
        save_result(result, paths, output, case)  # honest partial exists before imports or inference

        analysis = configured.get("analysis", {})
        if not isinstance(analysis, dict):
            raise ConsistencyError("analysis must be an object")
        group_column = analysis.get("group_column")
        value_column = analysis.get("value_column")
        if not isinstance(group_column, str) or not group_column:
            raise ConsistencyError("Explicit analysis.group_column is required; no column guessing is performed")
        if not isinstance(value_column, str) or not value_column:
            raise ConsistencyError("Explicit analysis.value_column is required; no column guessing is performed")
        design = analysis.get("design")
        if isinstance(design, str):
            design = {"structure": design, "independence": "unverified"}
        if not isinstance(design, dict) or design.get("structure") != "between_subjects":
            raise ConsistencyError("Only explicitly declared design.structure='between_subjects' is supported; paired, repeated, clustered, and unknown designs require another method")
        independence = design.get("independence", "unverified")
        if independence not in {"unverified", "declared_by_user"}:
            raise ConsistencyError("design.independence must be 'unverified' or 'declared_by_user'; this tool cannot verify independence")
        data_path = resolve_input_path(analysis.get("data"), case_path.parent)
        alpha = analysis.get("alpha", 0.05)
        if not finite_number(alpha) or not 0 < float(alpha) < 1:
            raise ConsistencyError("analysis.alpha must be finite and strictly between 0 and 1")
        requested_test = analysis.get("test", "auto")

        modules = import_scientific_stack()
        np, pd, stats, plt = modules["numpy"], modules["pandas"], modules["scipy"].stats, modules["pyplot"]
        frame = read_table(data_path, pd, analysis)
        used, exclusions, counts = prepare_analysis_data(frame, group_column, value_column, pd, np, analysis)
        groups = ordered_groups(used, group_column, analysis.get("group_order"))
        arrays = [used.loc[used[group_column] == group, value_column].to_numpy(dtype=float) for group in groups]
        descriptives = descriptive_rows(used, group_column, value_column, groups, np, stats)
        diagnostics = diagnostic_block(arrays, groups, descriptives, np, stats)
        method = choose_test(requested_test, diagnostics)
        omnibus = run_omnibus(method, arrays, groups, np, stats)
        pairwise = pairwise_tests(method, arrays, groups, np, stats)

        paths["analysis_data"].parent.mkdir(parents=True, exist_ok=True)
        used.to_csv(paths["analysis_data"], index=False, float_format="%.17g", lineterminator="\n")
        write_exclusions(paths["exclusions"], exclusions)
        write_outlier_flags(paths["outlier_flags"], used, value_column)
        write_json(paths["cleaning_log"], {
            "schema_version": SCHEMA, "case_id": case["case_id"], "counts": counts,
            "duplicate_policy": analysis.get("duplicate_policy", "keep"),
            "outlier_policy": analysis.get("outliers", "none"),
            "exclusion_reasons": reasons_dict(exclusions),
            "rules": ["explicit complete-case screening", "optional exact-duplicate drop", "optional IQR flag-only review"],
        })
        write_json(paths["exceptions_file"], [])
        statistics = {
            "schema_version": SCHEMA,
            "case_id": case["case_id"],
            "analysis": {
                **counts,
                "group_column": group_column,
                "value_column": value_column,
                "group_order": groups,
                "alpha": float(alpha),
                "requested_test": requested_test,
                "complete_case_rule": "Retain rows with nonblank group and finite numeric value; every exclusion is listed separately.",
                "duplicate_policy": analysis.get("duplicate_policy", "keep"),
                "outlier_policy": analysis.get("outliers", "none"),
                "n_duplicate_rows_detected": counts["n_duplicate_rows_detected"],
                "n_duplicate_rows_dropped": counts["n_duplicate_rows_dropped"],
                "n_outlier_cells_flagged": counts["n_outlier_cells_flagged"],
            },
            "design": {"structure": "between_subjects", "independence": independence, "independence_machine_verified": False},
            "descriptives": descriptives,
            "diagnostics": diagnostics,
            "omnibus": omnibus,
            "pairwise": pairwise,
        }
        assert_finite_tree(statistics)
        write_json(paths["statistics"], statistics)
        stats_hash = sha256_file(paths["statistics"])

        figure_config = configured.get("figure", {})
        if not isinstance(figure_config, dict):
            raise ConsistencyError("figure must be an object")
        generate_figure(used, groups, descriptives, analysis, figure_config, case, paths["figure"], np, plt)
        source_rows = {
            group: [int(value) for value in used.loc[used[group_column] == group, "source_row"].tolist()]
            for group in groups
        }
        manifest = {
            "schema_version": SCHEMA,
            "case_id": case["case_id"],
            "source_data": {
                "path": relative_posix(paths["analysis_data"], output),
                "sha256": sha256_file(paths["analysis_data"]),
                "group_column": group_column,
                "value_column": value_column,
                "row_identifier": "source_row",
                "row_identifier_base": "1-based input record position, excluding any header",
                "filter": analysis["complete_case_rule"] if "complete_case_rule" in analysis else statistics["analysis"]["complete_case_rule"],
                "upstream_source": {"path": str(data_path), "sha256": sha256_file(data_path)},
            },
            "rendered_figure": {"path": relative_posix(paths["figure"], output), "format": "PNG"},
            "series": [
                {"role": "raw_points", "x": group_column, "y": value_column, "rows_by_group": source_rows, "aggregation": "none"},
                {"role": "group_mean", "x": group_column, "y": value_column, "aggregation": "arithmetic_mean", "groups": groups},
                {"role": "error_bar", "x": group_column, "y": value_column, "aggregation": "sample_standard_deviation", "ddof": 1, "multiplier": 1.0, "center": "arithmetic_mean", "groups": groups},
            ],
            "summaries": [{"group": row["group"], "n": row["n"], "mean": row["mean"], "sd": row["sd"]} for row in descriptives],
            "axis": {"x_label": str(figure_config.get("x_label", group_column)), "y_label": str(figure_config.get("y_label", value_column))},
            "visual_scope": "Points and means ±1 SD only; the image does not encode p-values or causal effects.",
        }
        write_json(paths["figure_manifest"], manifest)
        report_text = generate_report(case, statistics, stats_hash, paths, output)
        write_text(paths["report"], report_text)

        limitations = [
            "Study-unit independence cannot be established from these columns; inference is conditional on the declared between-subjects design.",
            "No causal claim is supported by this one-way group comparison alone.",
            "Automatic test selection is a deterministic heuristic, not proof that all assumptions hold.",
            "Only the two declared analysis columns were screened for complete cases. Exact duplicates and IQR flags follow the declared policies; no source-truth adjudication, imputation, or outlier deletion was performed.",
        ] + pairwise["warnings"]
        input_sources = [
            {"role": "case", "path": str(case_path), "sha256": sha256_file(case_path)},
            {"role": "task", "path": str(task_path), "sha256": sha256_file(task_path)},
            {"role": "input_data", "path": str(data_path), "sha256": sha256_file(data_path)},
        ]
        if config_path:
            input_sources.append({"role": "analysis_config", "path": str(config_path), "sha256": sha256_file(config_path)})
        quality = {
            "schema_version": SCHEMA,
            "case_id": case["case_id"],
            "status": "success",
            "input_sources": input_sources,
            "row_accounting": {**counts, "exclusion_reasons": reasons_dict(exclusions)},
            "checks": {
                "explicit_columns_present": True,
                "all_delivered_numbers_finite_or_null": True,
                "figure_source_data_hash": manifest["source_data"]["sha256"],
                "statistics_sha256": stats_hash,
                "independence_machine_verified": False,
            },
            "software": software_versions(modules),
            "limitations": limitations,
        }
        write_json(paths["quality"], quality)
        run_log = {
            "schema_version": SCHEMA,
            "case_id": case["case_id"],
            "tool_version": VERSION,
            "stages": [
                {"stage": "partial_checkpoint", "status": "completed"},
                {"stage": "input_and_design_validation", "status": "completed"},
                {"stage": "descriptives_diagnostics_omnibus_effect_pairwise", "status": "completed"},
                {"stage": "analysis_data_and_exclusion_ledger", "status": "completed"},
                {"stage": "figure_and_manifest", "status": "completed"},
                {"stage": "machine_backfilled_report", "status": "completed"},
                {"stage": "seal_and_verify", "status": "deferred", "command": "Run separate seal and verify subcommands; their exit codes are authoritative"},
            ],
            "software": software_versions(modules),
        }
        write_json(paths["run_log"], run_log)
        result.update({
            "status": "success",
            "summary": {
                "n_used": counts["n_used"],
                "n_excluded": counts["n_excluded"],
                "omnibus_test": method,
                "omnibus_p_value": omnibus["p_value"],
                "effect_size": copy.deepcopy(omnibus["effect_size"]),
                "figure": relative_posix(paths["figure"], output),
                "report": relative_posix(paths["report"], output),
            },
            "sources": input_sources,
            "uncertainty": limitations,
            "limitations": limitations,
            "change_records": [
                {"stage": "analysis_rows", "change": f"Retained {counts['n_used']} of {counts['n_total']} rows; excluded {counts['n_excluded']} with row-level reasons."},
                {"stage": "test_selection", "change": f"Requested {requested_test}; executed {method} using the recorded diagnostic rule."},
                {"stage": "report", "change": "Generated all report metrics from statistics.json; no manual numeric backfill."},
            ],
            "cleaning": {"counts": counts, "duplicate_policy": analysis.get("duplicate_policy", "keep"), "outlier_policy": analysis.get("outliers", "none"), "exclusion_reasons": reasons_dict(exclusions)},
            "descriptive": descriptives,
            "hypothesis_test": omnibus,
            "effect_size": copy.deepcopy(omnibus["effect_size"]),
            "confidence_interval": [{"group": row["group"], "mean_ci95_low": row["mean_ci95_low"], "mean_ci95_high": row["mean_ci95_high"]} for row in descriptives],
            "interpretation": {"omnibus_test": method, "omnibus_p_value": omnibus["p_value"], "causal_claim": "not_supported", "independence_machine_verified": False},
            "exceptions": [],
            "errors": [],
        })
        attach_output_contract(result, case)
        save_result(result, paths, output, case)

        if result.get("unpopulated_contract_fields"):
            raise ConsistencyError(
                "Declared output_contract fields lack actual values: "
                + ", ".join(result["unpopulated_contract_fields"])
            )
        missing_contract = [
            value for value in contract_declared_paths(case["output_contract"])
            if safe_output_path(output, value).resolve() != paths["seal"].resolve()
            and not safe_output_path(output, value).is_file()
        ]
        if missing_contract:
            raise ConsistencyError("Declared output_contract files were not produced: " + ", ".join(missing_contract))
        print(json.dumps({"status": "success", "case_id": case["case_id"], "output": str(output), "omnibus_test": method}, ensure_ascii=False))
        return 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            paths = artifact_paths(output, case)
        except Exception:
            paths = {role: safe_output_path(output, name) for role, name in DEFAULT_ARTIFACTS.items()}
        result = result if result.get("case_id") == case.get("case_id") else initial_result(case)
        result["status"] = "partial"
        result.setdefault("errors", []).append(message)
        result.setdefault("limitations", []).append("Analysis did not complete; absent artifacts and unavailable checks must not be interpreted as negative scientific findings.")
        result["uncertainty"] = result.get("uncertainty", []) + [message]
        try:
            if not paths["quality"].exists():
                write_json(paths["quality"], {"schema_version": SCHEMA, "case_id": case.get("case_id", "UNKNOWN"), "status": "partial", "errors": [message], "limitations": result["limitations"]})
            if not paths["run_log"].exists():
                write_json(paths["run_log"], {"schema_version": SCHEMA, "case_id": case.get("case_id", "UNKNOWN"), "status": "partial", "errors": [message], "tool_version": VERSION})
            if not paths["cleaning_log"].exists():
                write_json(paths["cleaning_log"], {"schema_version": SCHEMA, "case_id": case.get("case_id", "UNKNOWN"), "status": "partial", "errors": [message]})
            if not paths["outlier_flags"].exists():
                write_outlier_flags(paths["outlier_flags"], used if 'used' in locals() else None, str(case.get("analysis", {}).get("value_column", "value")) if isinstance(case.get("analysis"), dict) else "value")
            if not paths["exceptions_file"].exists():
                write_json(paths["exceptions_file"], [{"type": type(exc).__name__, "message": str(exc)}])
            attach_output_contract(result, case)
            save_result(result, paths, output, case)
            seal_output(case, output, paths)
        except Exception as nested:
            print(json.dumps({"status": "partial", "error": message, "partial_write_error": str(nested)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps({"status": "partial", "case_id": case.get("case_id", "UNKNOWN"), "error": message}, ensure_ascii=False), file=sys.stderr)
        return 1


def reasons_dict(exclusions: list[dict[str, Any]]) -> dict[str, int]:
    reasons: dict[str, int] = {}
    for row in exclusions:
        reason = row["reason"]
        reasons[reason] = reasons.get(reason, 0) + 1
    return dict(sorted(reasons.items()))


def seal_output(case: dict[str, Any], output: Path, paths: dict[str, Path]) -> dict[str, Any]:
    result = read_json(paths["result"])
    entries: dict[str, dict[str, Any]] = {}
    for record in result.get("artifacts", []):
        if isinstance(record, dict) and isinstance(record.get("path"), str):
            path = safe_output_path(output, record["path"])
            if path.is_file():
                entries[relative_posix(path, output)] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
    for declared in contract_declared_paths(case.get("output_contract", {})):
        path = safe_output_path(output, declared)
        if path.resolve() == paths["seal"].resolve():
            continue  # A seal cannot contain its own hash.
        if path.is_file():
            entries[relative_posix(path, output)] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
    result_path = paths["result"]
    entries[relative_posix(result_path, output)] = {"sha256": sha256_file(result_path), "bytes": result_path.stat().st_size}
    seal = {
        "schema_version": SCHEMA,
        "case_id": case.get("case_id", "UNKNOWN"),
        "status": result.get("status", "partial"),
        "hash_algorithm": "sha256",
        "files": [{"path": path, **entries[path]} for path in sorted(entries)],
    }
    write_json(paths["seal"], seal)
    return seal


def run_seal(args: argparse.Namespace) -> int:
    try:
        case_path = Path(args.case).resolve()
        case = load_case(case_path)
        configured, _ = apply_cli_configuration(case, args, case_path)
        output = Path(args.output).resolve()
        paths = artifact_paths(output, configured)
        seal = seal_output(case, output, paths)
        print(json.dumps({"status": "sealed", "case_id": case["case_id"], "files": len(seal["files"]), "seal": str(paths["seal"])}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 1


def nested_value(root: Any, dotted: str) -> Any:
    value = root
    for component in dotted.split("."):
        if isinstance(value, dict):
            if component not in value:
                raise ConsistencyError(f"Report metric key absent from statistics: {dotted}")
            value = value[component]
        elif isinstance(value, list):
            try:
                value = value[int(component)]
            except (ValueError, IndexError) as exc:
                raise ConsistencyError(f"Invalid report list index in key: {dotted}") from exc
        else:
            raise ConsistencyError(f"Cannot resolve report metric key: {dotted}")
    return value


def values_match(actual: Any, expected: Any) -> bool:
    if isinstance(actual, (int, float)) and not isinstance(actual, bool) and isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not finite_number(actual) or not finite_number(expected):
            return actual is None and expected is None
        return math.isclose(float(actual), float(expected), rel_tol=1e-12, abs_tol=1e-12)
    return actual == expected


def required_metric_keys(statistics: dict[str, Any]) -> set[str]:
    required = {
        "analysis.n_total", "analysis.n_used", "analysis.n_excluded",
        "omnibus.test", "omnibus.statistic", "omnibus.df1", "omnibus.df2", "omnibus.p_value",
        "omnibus.effect_size.name", "omnibus.effect_size.value", "pairwise.correction",
    }
    for index, _ in enumerate(statistics["descriptives"]):
        for field in ("n", "mean", "sd", "median", "min", "max"):
            required.add(f"descriptives.{index}.{field}")
    for index, _ in enumerate(statistics["pairwise"]["comparisons"]):
        for field in ("mean_difference_group1_minus_group2", "p_unadjusted", "p_adjusted", "effect_size.name", "effect_size.value"):
            required.add(f"pairwise.comparisons.{index}.{field}")
    return required


def verify_report(report_path: Path, statistics: dict[str, Any], stats_hash: str, failures: list[str]) -> None:
    text = report_path.read_text(encoding="utf-8")
    hash_match = STATS_HASH_RE.search(text)
    if not hash_match or hash_match.group(1) != stats_hash:
        failures.append("Report does not carry the current statistics.json SHA-256")
    matches = METRIC_RE.findall(text)
    actual_keys = [html.unescape(match[0]) for match in matches]
    required = required_metric_keys(statistics)
    if set(actual_keys) != required or len(actual_keys) != len(required):
        missing = sorted(required - set(actual_keys))
        extra = sorted(set(actual_keys) - required)
        failures.append(f"Report metric coverage mismatch; missing={missing}, extra={extra}, occurrences={len(actual_keys)}, required={len(required)}")
    for raw_key, raw_value, _display in matches:
        key = html.unescape(raw_key)
        try:
            reported = json.loads(html.unescape(raw_value))
            expected = nested_value(statistics, key)
            if not values_match(reported, expected):
                failures.append(f"Report metric {key} is {reported!r}, statistics value is {expected!r}")
        except Exception as exc:
            failures.append(f"Cannot verify report metric {key}: {exc}")


def verify_descriptives_and_figure(paths: dict[str, Path], output: Path, statistics: dict[str, Any], np: Any, pd: Any, failures: list[str]) -> None:
    manifest = read_json(paths["figure_manifest"])
    source = manifest["source_data"]
    source_path = safe_output_path(output, source["path"])
    if source_path.resolve() != paths["analysis_data"].resolve():
        failures.append("Figure manifest does not point to the delivered analysis_data artifact")
    if not source_path.is_file():
        failures.append("Figure source data is missing")
        return
    actual_hash = sha256_file(source_path)
    if source.get("sha256") != actual_hash:
        failures.append("Figure source data hash does not match figure_manifest")
    frame = pd.read_csv(source_path)
    group_column = statistics["analysis"]["group_column"]
    value_column = statistics["analysis"]["value_column"]
    if source.get("group_column") != group_column or source.get("value_column") != value_column:
        failures.append("Figure source columns differ from statistics")
    if group_column not in frame or value_column not in frame:
        failures.append("Figure source group/value columns are absent")
        return
    frame[group_column] = frame[group_column].astype(str)
    summaries = {row["group"]: row for row in manifest.get("summaries", [])}
    stats_rows = {row["group"]: row for row in statistics["descriptives"]}
    expected_groups = statistics["analysis"]["group_order"]
    if list(summaries) and set(summaries) != set(expected_groups):
        failures.append("Figure summary groups differ from statistics group order")
    raw_series = next((series for series in manifest.get("series", []) if series.get("role") == "raw_points"), None)
    if not raw_series:
        failures.append("Figure manifest lacks raw_points lineage")
    for group in expected_groups:
        values = frame.loc[frame[group_column] == group, value_column].to_numpy(dtype=float)
        expected = {"n": int(values.size), "mean": float(np.mean(values)), "sd": float(np.std(values, ddof=1))}
        actual = summaries.get(group)
        if actual is None:
            failures.append(f"Figure manifest lacks group {group}")
            continue
        for field, expected_value in expected.items():
            if not values_match(actual.get(field), expected_value):
                failures.append(f"Figure aggregation {group}.{field} differs from source data")
        stats_row = stats_rows.get(group)
        if stats_row is None:
            failures.append(f"Statistics lack group {group}")
            continue
        for field, expected_value in expected.items():
            if not values_match(stats_row.get(field), expected_value):
                failures.append(f"Statistics aggregation {group}.{field} differs from analysis data")
        if raw_series:
            actual_rows = raw_series.get("rows_by_group", {}).get(group)
            expected_rows = [int(value) for value in frame.loc[frame[group_column] == group, "source_row"].tolist()]
            if actual_rows != expected_rows:
                failures.append(f"Figure raw-point row lineage differs for group {group}")
    figure_path = safe_output_path(output, manifest["rendered_figure"]["path"])
    if figure_path.resolve() != paths["figure"].resolve():
        failures.append("Manifest rendered_figure path differs from the delivered figure")
    with paths["figure"].open("rb") as handle:
        if handle.read(8) != b"\x89PNG\r\n\x1a\n":
            failures.append("Declared figure is not a PNG")


def verify_output(case_path: Path, task_path: Path, output: Path, config_path: Path | None = None) -> dict[str, Any]:
    failures: list[str] = []
    checks: list[str] = []
    case = load_case(case_path)
    if config_path:
        overlay_args = argparse.Namespace(config=str(config_path), data=None, group_column=None, value_column=None, design=None)
        configured, _ = apply_cli_configuration(case, overlay_args, case_path)
    else:
        configured = case
    paths = artifact_paths(output, configured)
    result = read_json(paths["result"])
    if result.get("case_id") != case["case_id"]:
        failures.append(f"case_id mismatch: result={result.get('case_id')!r}, case={case['case_id']!r}")
    else:
        checks.append("case_id exact match")
    if result.get("output_contract") != case["output_contract"]:
        failures.append("result.output_contract is not a verbatim copy")
    else:
        checks.append("output_contract verbatim nested copy")
    for spec in contract_field_specs(case["output_contract"]):
        key = spec["name"]
        if key in RESERVED_RESULT_KEYS:
            continue
        if key not in result:
            failures.append(f"Top-level output_contract field {key!r} missing")
        elif result.get("status") == "success" and result[key] is None:
            failures.append(f"Successful result has null output_contract field {key!r}")
    if result.get("status") not in {"success", "partial", "failed"}:
        failures.append("Result status must be success, partial, or failed")
    for declared in contract_declared_paths(case["output_contract"]):
        path = safe_output_path(output, declared)
        if not path.is_file():
            failures.append(f"Contract-declared path missing: {declared}")
        elif path.is_symlink():
            failures.append(f"Contract-declared path is a symlink: {declared}")
    if not task_path.is_file():
        failures.append(f"task.md missing: {task_path}")

    seal = read_json(paths["seal"])
    if seal.get("case_id") != case["case_id"] or seal.get("hash_algorithm") != "sha256":
        failures.append("Seal case_id or hash algorithm mismatch")
    if seal.get("status") != result.get("status"):
        failures.append("Seal status differs from result status")
    sealed_paths: set[str] = set()
    sealed_records: dict[str, dict[str, Any]] = {}
    for record in seal.get("files", []):
        relative = record.get("path")
        if not isinstance(relative, str):
            failures.append("Seal contains a non-string path")
            continue
        if relative in sealed_paths:
            failures.append(f"Seal contains duplicate path: {relative}")
        sealed_paths.add(relative)
        sealed_records[relative] = record
        path = safe_output_path(output, relative)
        if path.is_symlink():
            failures.append(f"Sealed file is a symlink: {relative}")
        if not path.is_file():
            failures.append(f"Sealed file missing: {relative}")
            continue
        if sha256_file(path) != record.get("sha256") or path.stat().st_size != record.get("bytes"):
            failures.append(f"Hash or byte-size mismatch: {relative}")
    if relative_posix(paths["result"], output) not in sealed_paths:
        failures.append("result.json is not sealed")
    for record in result.get("artifacts", []):
        relative = record.get("path")
        if relative not in sealed_paths:
            failures.append(f"Result artifact is absent from seal: {relative}")
        else:
            sealed = sealed_records[relative]
            if record.get("sha256") != sealed.get("sha256") or record.get("bytes") != sealed.get("bytes"):
                failures.append(f"Result artifact hash/size is stale relative to seal: {relative}")
    checks.append("seal paths, SHA-256 hashes, and sizes examined")

    if result.get("status") == "success":
        required_roles = ["analysis_data", "exclusions", "statistics", "figure", "figure_manifest", "report", "quality", "run_log", "cleaning_log", "outlier_flags", "exceptions_file"]
        for role in required_roles:
            if not paths[role].is_file():
                failures.append(f"Success result lacks required artifact: {role}")
        if all(paths[role].is_file() for role in ("statistics", "figure", "figure_manifest", "report", "analysis_data", "quality")):
            statistics = read_json(paths["statistics"])
            if statistics.get("case_id") != case["case_id"]:
                failures.append("statistics.json case_id mismatch")
            stats_hash = sha256_file(paths["statistics"])
            verify_report(paths["report"], statistics, stats_hash, failures)
            try:
                modules = import_scientific_stack()
                verify_descriptives_and_figure(paths, output, statistics, modules["numpy"], modules["pandas"], failures)
                original_analysis = configured.get("analysis", {})
                original_data_path = resolve_input_path(original_analysis.get("data"), case_path.parent)
                original_frame = read_table(original_data_path, modules["pandas"], original_analysis)
                expected_used, expected_exclusions, expected_counts = prepare_analysis_data(
                    original_frame,
                    statistics["analysis"]["group_column"],
                    statistics["analysis"]["value_column"],
                    modules["pandas"], modules["numpy"], original_analysis,
                )
                for key, expected_value in expected_counts.items():
                    if statistics["analysis"].get(key) != expected_value:
                        failures.append(f"Cleaning count {key} differs from recomputation")
                delivered_analysis = modules["pandas"].read_csv(paths["analysis_data"])
                if delivered_analysis["source_row"].tolist() != expected_used["source_row"].tolist():
                    failures.append("Analysis data source-row membership differs from cleaning recomputation")
                delivered_exclusions = modules["pandas"].read_csv(paths["exclusions"])
                if delivered_exclusions["source_row"].tolist() != [row["source_row"] for row in expected_exclusions]:
                    failures.append("Exclusion source-row membership differs from cleaning recomputation")
                if delivered_exclusions["reason"].tolist() != [row["reason"] for row in expected_exclusions]:
                    failures.append("Exclusion reasons differ from cleaning recomputation")
                if "duplicate_of" in delivered_exclusions:
                    actual_duplicates = [None if modules["pandas"].isna(value) else int(value) for value in delivered_exclusions["duplicate_of"].tolist()]
                    expected_duplicates = [row.get("duplicate_of") for row in expected_exclusions]
                    if actual_duplicates != expected_duplicates:
                        failures.append("Duplicate lineage differs from cleaning recomputation")
                if "__iqr_flag" in expected_used:
                    if "__iqr_flag" not in delivered_analysis or delivered_analysis["__iqr_flag"].astype(bool).tolist() != expected_used["__iqr_flag"].astype(bool).tolist():
                        failures.append("IQR flags differ from cleaning recomputation")
            except Exception as exc:
                failures.append(f"Cleaning/figure/source recomputation could not run: {type(exc).__name__}: {exc}")
            if result.get("summary", {}).get("omnibus_p_value") != statistics.get("omnibus", {}).get("p_value"):
                failures.append("result summary p-value differs from statistics")
            quality = read_json(paths["quality"])
            sources = {source.get("role"): source for source in quality.get("input_sources", [])}
            for role, actual_path in (("case", case_path), ("task", task_path)):
                source = sources.get(role)
                if not source or source.get("sha256") != sha256_file(actual_path):
                    failures.append(f"Quality input hash mismatch for {role}")
            if config_path:
                source = sources.get("analysis_config")
                if not config_path.is_file() or not source or source.get("sha256") != sha256_file(config_path):
                    failures.append("Quality input hash mismatch for analysis_config")
            data_source = sources.get("input_data")
            if not data_source:
                failures.append("Quality lacks input_data provenance")
            else:
                data_path = Path(data_source.get("path", ""))
                if not data_path.is_file():
                    failures.append("Original input data is unavailable for verification")
                elif sha256_file(data_path) != data_source.get("sha256"):
                    failures.append("Original input data hash changed")
                manifest = read_json(paths["figure_manifest"])
                upstream = manifest.get("source_data", {}).get("upstream_source")
                if not upstream or upstream.get("path") != data_source.get("path") or upstream.get("sha256") != data_source.get("sha256"):
                    failures.append("Figure manifest upstream source differs from quality input_data provenance")
            if quality.get("checks", {}).get("independence_machine_verified") is not False:
                failures.append("Quality must explicitly state independence_machine_verified=false")
            checks.append("report backfill, figure aggregation, source hashes, and summary consistency examined")
    return {
        "status": "valid" if not failures else "invalid",
        "case_id": case.get("case_id"),
        "result_status": result.get("status"),
        "checks": checks,
        "failures": failures,
    }


def run_verify(args: argparse.Namespace) -> int:
    try:
        outcome = verify_output(
            Path(args.case).resolve(), Path(args.task).resolve(), Path(args.output).resolve(),
            Path(args.config).resolve() if args.config else None,
        )
    except Exception as exc:
        outcome = {"status": "invalid", "checks": [], "failures": [f"{type(exc).__name__}: {exc}"]}
    stream = sys.stdout if outcome["status"] == "valid" else sys.stderr
    print(json.dumps(outcome, ensure_ascii=False, indent=2, sort_keys=True), file=stream)
    return 0 if outcome["status"] == "valid" else 1


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--version", action="version", version=f"artifact-consistency {VERSION}")
    commands = root.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser("analyze", help="Run explicit grouped analysis and write an honest result")
    analyze.add_argument("--case", default="/input/case.json")
    analyze.add_argument("--task", default="/input/task.md")
    analyze.add_argument("--work", default="/app/work")
    analyze.add_argument("--output", default="/app/output")
    analyze.add_argument("--config", help="Optional JSON overlay containing only analysis/figure; original case_id and output_contract are immutable")
    analyze.add_argument("--data", help="Explicit CSV/TSV/JSON-records path; overrides analysis.data")
    analyze.add_argument("--group-column", help="Explicit categorical group column")
    analyze.add_argument("--value-column", help="Explicit numeric value column")
    analyze.add_argument("--design", choices=["between_subjects"], help="Declare supported design; independence remains unverified")
    analyze.set_defaults(function=run_analysis)
    seal = commands.add_parser("seal", help="Seal result and declared artifacts with SHA-256")
    seal.add_argument("--case", default="/input/case.json")
    seal.add_argument("--output", default="/app/output")
    seal.add_argument("--config", help="Use the same analysis/figure overlay as analyze, including custom artifact paths")
    seal.set_defaults(function=run_seal)
    verify = commands.add_parser("verify", help="Verify contract, hashes, figure lineage, and report/statistics consistency")
    verify.add_argument("--case", default="/input/case.json")
    verify.add_argument("--task", default="/input/task.md")
    verify.add_argument("--output", default="/app/output")
    verify.add_argument("--config", help="Use the same analysis/figure overlay as analyze and verify its recorded hash")
    verify.set_defaults(function=run_verify)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return int(args.function(args))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    sys.dont_write_bytecode = True
    raise SystemExit(main())
