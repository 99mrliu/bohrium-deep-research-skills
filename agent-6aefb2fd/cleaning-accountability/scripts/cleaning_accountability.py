#!/usr/bin/env python3
"""Deterministic, reversible, row-accountable cleaning for CSV/TSV/SQLite."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import statistics as statistics_lib
import sys
import unicodedata
from urllib.parse import quote

VERSION = "1.0.0"
ROW_ID_WIDTH = 8
CORE_RELATIVE_FILES = (
    "cleaned.csv",
    "statistics.json",
    "cleaning_impact.svg",
    "audit/row_fate.csv",
    "audit/cell_changes.csv",
    "audit/rule_summary.csv",
    "audit/row_states.jsonl",
)
MUTATING_ACTIONS = {"drop", "impute", "clip", "set_null"}


class CleaningError(Exception):
    def __init__(self, code, message, exit_code=65, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}


def canonical_json(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def pretty_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result


def reject_json_constant(value):
    raise ValueError("non-finite JSON number: " + value)


def load_json(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        return json.loads(
            text, object_pairs_hook=no_duplicate_keys, parse_constant=reject_json_constant
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise CleaningError(
            "JSON_READ_ERROR", "Cannot read valid UTF-8 JSON: %s (%s)" % (path, exc), 65
        ) from exc


def atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8", newline="")
        os.replace(temporary, path)
    except OSError as exc:
        raise CleaningError("OUTPUT_WRITE_ERROR", "Cannot write %s: %s" % (path, exc), 73) from exc


def write_json(path, value):
    atomic_write_text(path, pretty_json(value))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def value_hash(value):
    return sha256_bytes(canonical_json(value).encode("utf-8"))


def row_hash(row):
    return value_hash(row)


def display_path(path):
    path = Path(path).resolve()
    try:
        return str(path.relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def resolve_path(value, base_dir):
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(base_dir) / path
    return path.resolve()


def require_list_of_strings(value, label, allow_empty=False):
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise CleaningError("CONFIG_SCHEMA_ERROR", label + " must be a list of strings", 65)
    if not allow_empty and not value:
        raise CleaningError("CONFIG_SCHEMA_ERROR", label + " must not be empty", 65)
    if len(set(value)) != len(value):
        raise CleaningError("CONFIG_SCHEMA_ERROR", label + " contains duplicates", 65)
    return value


def check_provenance(rule):
    destructive = rule.get("action") in MUTATING_ACTIONS
    destructive = destructive or rule.get("type") == "normalize"
    destructive = destructive or rule.get("on_non_numeric") in {"drop", "set_null"}
    if destructive:
        justification = rule.get("justification")
        source = rule.get("source")
        if not isinstance(justification, str) or not justification.strip():
            raise CleaningError(
                "RULE_PROVENANCE_REQUIRED",
                "Mutating rule %s requires a non-empty justification" % rule["id"],
                65,
            )
        if not isinstance(source, str) or not source.strip():
            raise CleaningError(
                "RULE_PROVENANCE_REQUIRED",
                "Mutating rule %s requires a task/data-dictionary source locator" % rule["id"],
                65,
            )


def normalize_rules(config):
    require_list_of_strings(config.get("missing_tokens", []), "missing_tokens", allow_empty=True)
    if not isinstance(config.get("trim_for_matching", False), bool):
        raise CleaningError("CONFIG_SCHEMA_ERROR", "trim_for_matching must be boolean", 65)
    if "rules" not in config:
        rules = [
            {"type": "duplicates", "id": "default_duplicates_flag", "action": "flag"},
            {"type": "missing", "id": "default_missing_flag", "action": "flag", "columns": ["*"]},
        ]
    else:
        rules = config["rules"]
        if not isinstance(rules, list):
            raise CleaningError("CONFIG_SCHEMA_ERROR", "rules must be a list", 65)
    normalized = []
    seen_ids = set()
    for index, original in enumerate(rules, 1):
        if not isinstance(original, dict):
            raise CleaningError("CONFIG_SCHEMA_ERROR", "Each rule must be an object", 65)
        rule = dict(original)
        rule_type = rule.get("type")
        if rule_type not in {"normalize", "type", "duplicates", "missing", "outliers"}:
            raise CleaningError(
                "CONFIG_SCHEMA_ERROR", "Unsupported rule type at position %d: %r" % (index, rule_type), 65
            )
        rule_id = rule.get("id", "r%02d_%s" % (index, rule_type))
        if not isinstance(rule_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", rule_id):
            raise CleaningError("CONFIG_SCHEMA_ERROR", "Invalid rule id: %r" % rule_id, 65)
        if rule_id in seen_ids:
            raise CleaningError("CONFIG_SCHEMA_ERROR", "Duplicate rule id: " + rule_id, 65)
        seen_ids.add(rule_id)
        rule["id"] = rule_id
        if rule_type == "normalize":
            columns = require_list_of_strings(rule.get("columns"), rule_id + ".columns")
            if "*" in columns:
                raise CleaningError("CONFIG_SCHEMA_ERROR", "normalize does not accept columns=['*']", 65)
            operations = rule.get("operations")
            if not isinstance(operations, list) or not operations:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".operations must be non-empty", 65)
            allowed = {"trim", "collapse_whitespace", "casefold", "unicode_nfkc"}
            if any(operation not in allowed for operation in operations):
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + " has an unsupported operation", 65)
            if rule.get("on_non_string", "ignore") not in {"ignore", "flag"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".on_non_string is invalid", 65)
        elif rule_type == "type":
            types = rule.get("types")
            if not isinstance(types, dict) or not types:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".types must be a non-empty object", 65)
            for column, expected in types.items():
                if not isinstance(column, str) or expected not in {"integer", "number", "text"}:
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + " has an invalid type declaration", 65)
            if rule.get("action", "flag") not in {"flag", "drop", "set_null"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".action is invalid", 65)
            rule["action"] = rule.get("action", "flag")
        elif rule_type == "duplicates":
            keys = rule.get("keys", ["*"])
            require_list_of_strings(keys, rule_id + ".keys")
            if rule.get("action", "flag") not in {"flag", "drop"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".action must be flag or drop", 65)
            if rule.get("keep", "first") not in {"first", "last", "none"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".keep must be first, last, or none", 65)
            rule["action"] = rule.get("action", "flag")
            rule["keep"] = rule.get("keep", "first")
        elif rule_type == "missing":
            columns = require_list_of_strings(rule.get("columns"), rule_id + ".columns")
            action = rule.get("action", "flag")
            if action not in {"flag", "drop", "set_null", "impute"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".action is invalid", 65)
            rule["action"] = action
            if action == "drop" and "*" in columns:
                raise CleaningError(
                    "CONFIG_SCHEMA_ERROR", "A missing/drop rule must name explicit columns", 65
                )
            if action == "impute":
                strategy = rule.get("strategy")
                if strategy not in {"constant", "mean", "median", "mode"}:
                    raise CleaningError(
                        "CONFIG_SCHEMA_ERROR", rule_id + " needs strategy constant, mean, median, or mode", 65
                    )
                if strategy == "constant":
                    if "value" not in rule and "values" not in rule:
                        raise CleaningError(
                            "CONFIG_SCHEMA_ERROR", rule_id + " constant imputation needs value or values", 65
                        )
                    if "values" in rule and not isinstance(rule["values"], dict):
                        raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".values must be an object", 65)
        elif rule_type == "outliers":
            require_list_of_strings(rule.get("columns"), rule_id + ".columns")
            method = rule.get("method")
            if method not in {"bounds", "iqr", "zscore"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".method must be bounds, iqr, or zscore", 65)
            action = rule.get("action", "flag")
            if action not in {"flag", "drop", "clip", "set_null"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".action is invalid", 65)
            rule["action"] = action
            if rule.get("on_non_numeric", "flag") not in {"flag", "drop", "set_null"}:
                raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".on_non_numeric is invalid", 65)
            if method == "bounds":
                if "min" not in rule and "max" not in rule:
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + " bounds needs min and/or max", 65)
                for side in ("min", "max"):
                    if side in rule and not finite_number(rule[side]):
                        raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + "." + side + " must be finite", 65)
                if "min" in rule and "max" in rule and float(rule["min"]) > float(rule["max"]):
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + " has min > max", 65)
            elif method == "iqr":
                if not finite_number(rule.get("k", 1.5)) or float(rule.get("k", 1.5)) <= 0:
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".k must be positive", 65)
            else:
                if not finite_number(rule.get("threshold", 3.0)) or float(rule.get("threshold", 3.0)) <= 0:
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".threshold must be positive", 65)
                if rule.get("ddof", 0) not in {0, 1}:
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule_id + ".ddof must be 0 or 1", 65)
        check_provenance(rule)
        normalized.append(rule)
    return normalized


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def parse_number(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def is_missing(value, tokens, trim_for_matching=False):
    if value is None:
        return True
    if isinstance(value, str):
        candidate = value.strip() if trim_for_matching else value
        if candidate == "":
            return True
        return any(isinstance(token, str) and candidate == (token.strip() if trim_for_matching else token) for token in tokens)
    return False


def expand_columns(requested, columns):
    if requested == ["*"]:
        return list(columns)
    missing = [column for column in requested if column not in columns]
    if missing:
        raise CleaningError(
            "COLUMN_NOT_FOUND", "Configured columns are absent: %s" % ", ".join(missing), 65,
            {"columns": missing},
        )
    return list(requested)


def read_csv_source(path, spec):
    encoding = spec.get("encoding", "utf-8-sig")
    suffix = path.suffix.lower()
    delimiter = spec.get("delimiter")
    if delimiter is None:
        delimiter = "\t" if suffix in {".tsv", ".tab"} else ","
    if delimiter == "tab":
        delimiter = "\t"
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise CleaningError("CSV_DIALECT_ERROR", "delimiter must be one character or 'tab'", 65)
    try:
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            try:
                columns = next(reader)
            except StopIteration as exc:
                raise CleaningError("EMPTY_INPUT", "Input has no header row", 65) from exc
            validate_columns(columns)
            rows = []
            for line_number, values in enumerate(reader, 2):
                if len(values) != len(columns):
                    raise CleaningError(
                        "ROW_WIDTH_ERROR",
                        "Row at physical record %d has %d fields; expected %d"
                        % (line_number, len(values), len(columns)),
                        65,
                    )
                rows.append(dict(zip(columns, values)))
    except CleaningError:
        raise
    except (OSError, UnicodeError, csv.Error) as exc:
        raise CleaningError("CSV_READ_ERROR", "Cannot parse %s: %s" % (path, exc), 65) from exc
    if not rows:
        raise CleaningError("EMPTY_INPUT", "Input has a header but zero data rows", 65)
    return columns, rows, {"encoding": encoding, "delimiter": delimiter}


def quote_identifier(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def read_sqlite_source(path, spec):
    table = spec.get("table")
    uri = "file:" + quote(str(path), safe="/") + "?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.execute("PRAGMA query_only = ON")
        available = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        if table is None:
            if len(available) != 1:
                raise CleaningError(
                    "SQLITE_TABLE_REQUIRED",
                    "SQLite input has %d tables/views; set input.table explicitly" % len(available),
                    65,
                    {"available": available},
                )
            table = available[0]
        if not isinstance(table, str) or table not in available:
            raise CleaningError(
                "SQLITE_TABLE_NOT_FOUND", "Unknown SQLite table/view: %r" % table, 65,
                {"available": available},
            )
        quoted_table = quote_identifier(table)
        try:
            cursor = connection.execute(
                "SELECT * FROM %s ORDER BY rowid" % quoted_table
            )
        except sqlite3.OperationalError as exc:
            if "no such column: rowid" not in str(exc).lower():
                raise
            probe = connection.execute("SELECT * FROM %s LIMIT 0" % quoted_table)
            projected = [item[0] for item in probe.description]
            if not projected:
                raise CleaningError("SQLITE_SCHEMA_ERROR", "SQLite relation has no columns", 65)
            order = ",".join(quote_identifier(column) for column in projected)
            cursor = connection.execute("SELECT * FROM %s ORDER BY %s" % (quoted_table, order))
        columns = [item[0] for item in cursor.description]
        validate_columns(columns)
        rows = []
        for values in cursor:
            row = {}
            for column, value in zip(columns, values):
                if isinstance(value, bytes):
                    raise CleaningError(
                        "SQLITE_UNSUPPORTED_VALUE", "BLOB values are not supported; export them explicitly", 65
                    )
                if isinstance(value, float) and not math.isfinite(value):
                    raise CleaningError(
                        "SQLITE_UNSUPPORTED_VALUE", "Non-finite SQLite floats require explicit pre-processing", 65
                    )
                row[column] = value
            rows.append(row)
        connection.close()
    except CleaningError:
        raise
    except sqlite3.Error as exc:
        raise CleaningError("SQLITE_READ_ERROR", "Cannot read SQLite input %s: %s" % (path, exc), 65) from exc
    if not rows:
        raise CleaningError("EMPTY_INPUT", "SQLite relation has zero rows", 65)
    return columns, rows, {"table": table, "mode": "read_only"}


def validate_columns(columns):
    if not columns or any(not isinstance(column, str) or not column.strip() for column in columns):
        raise CleaningError("SCHEMA_ERROR", "Every input column must have a non-empty name", 65)
    if len(set(columns)) != len(columns):
        raise CleaningError("SCHEMA_ERROR", "Duplicate input column names are ambiguous", 65)


def read_source(spec, base_dir):
    if not isinstance(spec, dict):
        raise CleaningError("CONFIG_SCHEMA_ERROR", "input must be an object", 65)
    if "path" not in spec or not isinstance(spec["path"], str):
        raise CleaningError("INPUT_REQUIRED", "input.path must be a string", 66)
    path = resolve_path(spec["path"], base_dir)
    if not path.is_file():
        raise CleaningError("INPUT_NOT_FOUND", "Input file does not exist: %s" % path, 66)
    try:
        with path.open("rb") as handle:
            magic = handle.read(16)
    except OSError as exc:
        raise CleaningError("INPUT_READ_ERROR", "Cannot read input %s: %s" % (path, exc), 66) from exc
    input_format = spec.get("format")
    if input_format is None:
        input_format = "sqlite" if magic == b"SQLite format 3\x00" else "delimited"
    if input_format not in {"delimited", "sqlite"}:
        raise CleaningError("INPUT_FORMAT_ERROR", "input.format must be delimited or sqlite", 65)
    if input_format == "sqlite":
        columns, rows, details = read_sqlite_source(path, spec)
    else:
        columns, rows, details = read_csv_source(path, spec)
    return path, columns, rows, details


def discover_source(case, case_path, config, config_base):
    if "input" in config:
        return config, config_base
    config = dict(config)
    for key in ("input_path", "data_path", "file_path"):
        if isinstance(case.get(key), str):
            config["input"] = {"path": str(resolve_path(case[key], case_path.parent))}
            return config, config_base
    supported = {".csv", ".tsv", ".tab", ".sqlite", ".sqlite3", ".db"}
    candidates = sorted(
        path for path in case_path.parent.rglob("*")
        if path.is_file() and path.suffix.lower() in supported and path.resolve() != case_path.resolve()
    )
    if len(candidates) == 1:
        config["input"] = {"path": str(candidates[0].resolve())}
        return config, config_base
    raise CleaningError(
        "INPUT_DISCOVERY_AMBIGUOUS",
        "Provide input.path; discovered %d supported data files" % len(candidates),
        66 if not candidates else 65,
        {"candidates": [str(path) for path in candidates]},
    )


def make_rows(columns, input_rows):
    rows = []
    for index, values in enumerate(input_rows, 1):
        rows.append({
            "row_id": "r%0*d" % (ROW_ID_WIDTH, index),
            "source_row": index,
            "original": dict(values),
            "state": dict(values),
            "active": True,
            "fate": "kept",
            "terminal_rule": None,
            "flags": [],
            "trace": [],
            "changes": [],
        })
    return rows


def add_change(row, rule_id, column, new_value, reason, changes):
    old_value = row["state"][column]
    if canonical_json(old_value) == canonical_json(new_value):
        return False
    change = {
        "sequence": len(changes) + 1,
        "row_id": row["row_id"],
        "source_row": row["source_row"],
        "rule_id": rule_id,
        "column": column,
        "old_value": old_value,
        "new_value": new_value,
        "reason": reason,
    }
    changes.append(change)
    row["changes"].append(change)
    row["state"][column] = new_value
    return True


def finish_rule(rows, rule, active_rows, matched, details, changes, change_start):
    matched_ids = {row["row_id"] for row in matched}
    active_ids = {row["row_id"] for row in active_rows}
    for row in rows:
        if row["row_id"] not in active_ids:
            row["trace"].append({"rule_id": rule["id"], "status": "skipped_inactive"})
        elif row["row_id"] not in matched_ids:
            row["trace"].append({"rule_id": rule["id"], "status": "no_match"})
    dropped = sum(1 for row in active_rows if not row["active"])
    rows_in = len(active_rows)
    rows_out = sum(1 for row in rows if row["active"])
    summary = {
        "id": rule["id"],
        "type": rule["type"],
        "action": rule.get("action", "mutate" if rule["type"] == "normalize" else "flag"),
        "rows_in": rows_in,
        "rows_out": rows_out,
        "affected": len(matched_ids),
        "dropped": dropped,
        "cells_changed": len(changes) - change_start,
        "details": details,
    }
    if rows_out != rows_in - dropped:
        raise CleaningError("INTERNAL_ACCOUNTING_ERROR", "Row accounting failed for " + rule["id"], 70)
    return summary


def mark_match(row, rule, detail):
    row["flags"].append(rule["id"])
    row["trace"].append({
        "rule_id": rule["id"], "status": "matched", "action": rule.get("action", "mutate"),
        "detail": detail,
    })


def drop_row(row, rule):
    row["active"] = False
    row["fate"] = "dropped"
    row["terminal_rule"] = rule["id"]


def apply_type(rule, rows, columns, changes, change_start):
    types = rule["types"]
    expand_columns(list(types), columns)
    active = [row for row in rows if row["active"]]
    matched = []
    invalid_counts = {column: 0 for column in types}
    for row in active:
        invalid = []
        for column, expected in types.items():
            value = row["state"][column]
            if value is None or value == "":
                continue
            if expected == "text":
                valid = isinstance(value, str)
            elif expected == "integer":
                if isinstance(value, int) and not isinstance(value, bool):
                    valid = True
                elif isinstance(value, float):
                    valid = math.isfinite(value) and value.is_integer()
                else:
                    valid = isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()) is not None
            else:
                valid = parse_number(value) is not None
            if not valid:
                invalid.append(column)
                invalid_counts[column] += 1
        if not invalid:
            continue
        matched.append(row)
        mark_match(row, rule, {"invalid_columns": invalid})
        if rule["action"] == "drop":
            drop_row(row, rule)
        elif rule["action"] == "set_null":
            for column in invalid:
                add_change(row, rule["id"], column, None, "invalid " + types[column], changes)
    return finish_rule(rows, rule, active, matched, {"invalid_counts": invalid_counts}, changes, change_start)


def apply_duplicates(rule, rows, columns, changes, change_start):
    keys = expand_columns(rule.get("keys", ["*"]), columns)
    active = [row for row in rows if row["active"]]
    groups = {}
    for row in active:
        key = canonical_json([row["state"][column] for column in keys])
        groups.setdefault(key, []).append(row)
    matched = []
    for group in groups.values():
        if len(group) < 2:
            continue
        if rule["keep"] == "first":
            victims, survivor = group[1:], group[0]
        elif rule["keep"] == "last":
            victims, survivor = group[:-1], group[-1]
        else:
            victims, survivor = group, None
        for row in victims:
            matched.append(row)
            mark_match(row, rule, {
                "keys": keys, "group_size": len(group),
                "duplicate_of": survivor["row_id"] if survivor else None,
            })
            if rule["action"] == "drop":
                drop_row(row, rule)
    return finish_rule(rows, rule, active, matched, {
        "keys": keys, "duplicate_groups": sum(1 for group in groups.values() if len(group) > 1)
    }, changes, change_start)


def fit_imputation(rule, active, selected, tokens, trim):
    strategy = rule["strategy"]
    fills = {}
    fit_details = {}
    for column in selected:
        values = [row["state"][column] for row in active if not is_missing(row["state"][column], tokens, trim)]
        if strategy == "constant":
            if "values" in rule:
                if column not in rule["values"]:
                    raise CleaningError("CONFIG_SCHEMA_ERROR", rule["id"] + ".values lacks " + column, 65)
                fills[column] = rule["values"][column]
            else:
                fills[column] = rule["value"]
            fit_details[column] = {"non_missing_rows": len(values)}
            continue
        if not values:
            raise CleaningError("IMPUTATION_FIT_ERROR", "No non-missing values to fit " + column, 65)
        if strategy == "mode":
            counts = {}
            representatives = {}
            for value in values:
                key = canonical_json(value)
                counts[key] = counts.get(key, 0) + 1
                representatives[key] = value
            selected_key = sorted(counts, key=lambda key: (-counts[key], key))[0]
            fills[column] = representatives[selected_key]
            fit_details[column] = {"non_missing_rows": len(values), "mode_count": counts[selected_key]}
        else:
            numbers = [parse_number(value) for value in values]
            valid = [number for number in numbers if number is not None]
            if not valid:
                raise CleaningError("IMPUTATION_FIT_ERROR", "No valid numeric values to fit " + column, 65)
            if len(valid) != len(values):
                fit_details[column] = {"invalid_numeric_excluded": len(values) - len(valid)}
            if strategy == "mean":
                fills[column] = math.fsum(valid) / len(valid)
            else:
                fills[column] = float(statistics_lib.median(valid))
            fit_details[column] = {
                "non_missing_rows": len(values), "numeric_fit_rows": len(valid),
                "fill_value": fills[column], **fit_details.get(column, {}),
            }
    return fills, fit_details


def apply_missing(rule, rows, columns, changes, change_start, config):
    selected = expand_columns(rule["columns"], columns)
    active = [row for row in rows if row["active"]]
    tokens = rule.get("missing_tokens", config.get("missing_tokens", []))
    require_list_of_strings(tokens, rule["id"] + ".missing_tokens", allow_empty=True)
    trim = rule.get("trim_for_matching", config.get("trim_for_matching", False))
    if not isinstance(trim, bool):
        raise CleaningError("CONFIG_SCHEMA_ERROR", "trim_for_matching must be boolean", 65)
    fills, fit_details = ({}, {})
    if rule["action"] == "impute":
        fills, fit_details = fit_imputation(rule, active, selected, tokens, trim)
    matched = []
    for row in active:
        missing_columns = [
            column for column in selected if is_missing(row["state"][column], tokens, trim)
        ]
        if not missing_columns:
            continue
        matched.append(row)
        mark_match(row, rule, {"missing_columns": missing_columns})
        if rule["action"] == "drop":
            drop_row(row, rule)
        elif rule["action"] == "set_null":
            for column in missing_columns:
                add_change(row, rule["id"], column, None, "canonical missing value", changes)
        elif rule["action"] == "impute":
            for column in missing_columns:
                add_change(row, rule["id"], column, fills[column], "explicit " + rule["strategy"] + " imputation", changes)
    return finish_rule(rows, rule, active, matched, {
        "columns": selected, "missing_tokens": tokens, "trim_for_matching": trim,
        "fit": fit_details,
    }, changes, change_start)


def percentile_linear(values, probability):
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def outlier_parameters(rule, active, selected, tokens, trim):
    parameters = {}
    for column in selected:
        values = []
        for row in active:
            value = row["state"][column]
            if is_missing(value, tokens, trim):
                continue
            number = parse_number(value)
            if number is not None:
                values.append(number)
        if rule["method"] == "bounds":
            lower = float(rule["min"]) if "min" in rule else None
            upper = float(rule["max"]) if "max" in rule else None
            parameters[column] = {"lower": lower, "upper": upper, "fit_rows": len(values)}
        elif not values:
            parameters[column] = {"lower": None, "upper": None, "fit_rows": 0, "not_fitted": True}
        elif rule["method"] == "iqr":
            q1 = percentile_linear(values, 0.25)
            q3 = percentile_linear(values, 0.75)
            spread = q3 - q1
            k = float(rule.get("k", 1.5))
            parameters[column] = {
                "q1": q1, "q3": q3, "iqr": spread, "k": k,
                "lower": q1 - k * spread, "upper": q3 + k * spread, "fit_rows": len(values),
            }
        else:
            ddof = rule.get("ddof", 0)
            if len(values) <= ddof:
                parameters[column] = {"lower": None, "upper": None, "fit_rows": len(values), "not_fitted": True}
            else:
                mean = math.fsum(values) / len(values)
                variance = math.fsum((value - mean) ** 2 for value in values) / (len(values) - ddof)
                standard_deviation = math.sqrt(max(0.0, variance))
                threshold = float(rule.get("threshold", 3.0))
                parameters[column] = {
                    "mean": mean, "standard_deviation": standard_deviation, "ddof": ddof,
                    "threshold": threshold, "lower": mean - threshold * standard_deviation,
                    "upper": mean + threshold * standard_deviation, "fit_rows": len(values),
                }
    return parameters


def apply_outliers(rule, rows, columns, changes, change_start, config):
    selected = expand_columns(rule["columns"], columns)
    active = [row for row in rows if row["active"]]
    tokens = rule.get("missing_tokens", config.get("missing_tokens", []))
    require_list_of_strings(tokens, rule["id"] + ".missing_tokens", allow_empty=True)
    trim = rule.get("trim_for_matching", config.get("trim_for_matching", False))
    parameters = outlier_parameters(rule, active, selected, tokens, trim)
    matched = []
    for row in active:
        details = {}
        proposed = []
        non_numeric_found = False
        outlier_found = False
        for column in selected:
            value = row["state"][column]
            if is_missing(value, tokens, trim):
                continue
            number = parse_number(value)
            if number is None:
                non_numeric_found = True
                details[column] = {"non_numeric": True}
                if rule.get("on_non_numeric", "flag") == "set_null":
                    proposed.append((column, None, "non-numeric value"))
                continue
            parameter = parameters[column]
            lower, upper = parameter.get("lower"), parameter.get("upper")
            if parameter.get("not_fitted"):
                continue
            is_outlier = (lower is not None and number < lower) or (upper is not None and number > upper)
            if not is_outlier:
                continue
            outlier_found = True
            details[column] = {"value": number, "lower": lower, "upper": upper}
            if rule["action"] == "clip":
                replacement = number
                if lower is not None and number < lower:
                    replacement = lower
                elif upper is not None and number > upper:
                    replacement = upper
                proposed.append((column, replacement, "explicit outlier clipping"))
            elif rule["action"] == "set_null":
                proposed.append((column, None, "explicit outlier nulling"))
        if not details:
            continue
        matched.append(row)
        mark_match(row, rule, details)
        if (rule["action"] == "drop" and outlier_found) or (
            rule.get("on_non_numeric") == "drop" and non_numeric_found
        ):
            drop_row(row, rule)
        else:
            for column, replacement, reason in proposed:
                add_change(row, rule["id"], column, replacement, reason, changes)
    return finish_rule(rows, rule, active, matched, {
        "method": rule["method"], "parameters": parameters,
    }, changes, change_start)


def process_rules(rows, columns, rules, config):
    changes = []
    summaries = []
    tokens = config.get("missing_tokens", [])
    require_list_of_strings(tokens, "missing_tokens", allow_empty=True)
    for rule in rules:
        change_start = len(changes)
        if rule["type"] == "normalize":
            # Normalize needs the common start offset just like every other rule.
            active = [row for row in rows if row["active"]]
            selected = expand_columns(rule["columns"], columns)
            matched = []
            non_string_counts = {column: 0 for column in selected}
            for row in active:
                details = {}
                for column in selected:
                    value = row["state"][column]
                    if not isinstance(value, str):
                        if value is not None:
                            non_string_counts[column] += 1
                            if rule.get("on_non_string", "ignore") == "flag":
                                details[column] = "non_string"
                        continue
                    new_value = value
                    for operation in rule["operations"]:
                        if operation == "trim":
                            new_value = new_value.strip()
                        elif operation == "collapse_whitespace":
                            new_value = " ".join(new_value.split())
                        elif operation == "casefold":
                            new_value = new_value.casefold()
                        elif operation == "unicode_nfkc":
                            new_value = unicodedata.normalize("NFKC", new_value)
                    if add_change(row, rule["id"], column, new_value, "explicit normalization", changes):
                        details[column] = "normalized"
                if details:
                    matched.append(row)
                    mark_match(row, rule, details)
            summary = finish_rule(rows, rule, active, matched, {"non_string_counts": non_string_counts}, changes, change_start)
        elif rule["type"] == "type":
            summary = apply_type(rule, rows, columns, changes, change_start)
        elif rule["type"] == "duplicates":
            summary = apply_duplicates(rule, rows, columns, changes, change_start)
        elif rule["type"] == "missing":
            summary = apply_missing(rule, rows, columns, changes, change_start, config)
        else:
            summary = apply_outliers(rule, rows, columns, changes, change_start, config)
        summaries.append(summary)
    return changes, summaries


def to_text(value):
    if value is None:
        return ""
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def csv_text(columns, records):
    import io
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for record in records:
        writer.writerow([to_text(record.get(column)) for column in columns])
    return buffer.getvalue()


def csv_from_fieldnames(fieldnames, records):
    return csv_text(fieldnames, records)


def restore_rows(row_states, changes, row_fate):
    changes_by_row = {}
    for change in changes:
        changes_by_row.setdefault(change["row_id"], []).append(change)
    expected_hashes = {row["row_id"]: row["original_row_sha256"] for row in row_fate}
    restored = []
    for item in sorted(row_states, key=lambda value: value["source_row"]):
        row_id = item["row_id"]
        state = dict(item["state"])
        for change in sorted(changes_by_row.get(row_id, []), key=lambda value: value["sequence"], reverse=True):
            column = change["column"]
            if column not in state or canonical_json(state[column]) != canonical_json(change["new_value"]):
                raise CleaningError(
                    "REVERSIBILITY_ERROR", "Reverse patch new_value mismatch at %s/%s" % (row_id, column), 65
                )
            state[column] = change["old_value"]
        digest = row_hash(state)
        if row_id not in expected_hashes or digest != expected_hashes[row_id]:
            raise CleaningError(
                "REVERSIBILITY_ERROR", "Restored original hash mismatch for " + row_id, 65
            )
        restored.append(state)
    return restored


def build_statistics(rows, columns, config, rule_summaries):
    tokens = config.get("missing_tokens", [])
    trim = config.get("trim_for_matching", False)
    kept = [row for row in rows if row["active"]]
    expected_rows_in = len(rows)
    chain_holds = True
    for rule in rule_summaries:
        chain_holds = chain_holds and rule["rows_in"] == expected_rows_in
        expected_rows_in = rule["rows_out"]
    chain_holds = chain_holds and expected_rows_in == len(kept)
    column_stats = {}
    for column in columns:
        before_values = [row["original"][column] for row in rows]
        after_values = [row["state"][column] for row in kept]
        after_non_missing = [value for value in after_values if not is_missing(value, tokens, trim)]
        numbers = [parse_number(value) for value in after_non_missing]
        numbers = [number for number in numbers if number is not None]
        column_stats[column] = {
            "missing_before": sum(is_missing(value, tokens, trim) for value in before_values),
            "missing_after": sum(is_missing(value, tokens, trim) for value in after_values),
            "distinct_non_missing_before": len({
                canonical_json(value) for value in before_values if not is_missing(value, tokens, trim)
            }),
            "distinct_non_missing_after": len({canonical_json(value) for value in after_non_missing}),
            "numeric_count_after": len(numbers),
            "numeric_min_after": min(numbers) if numbers else None,
            "numeric_max_after": max(numbers) if numbers else None,
            "numeric_mean_after": math.fsum(numbers) / len(numbers) if numbers else None,
        }
    return {
        "input_rows": len(rows),
        "kept_rows": len(kept),
        "dropped_rows": len(rows) - len(kept),
        "columns": columns,
        "column_statistics": column_stats,
        "rules": rule_summaries,
        "row_accounting": {
            "input_equals_kept_plus_dropped": len(rows) == len(kept) + (len(rows) - len(kept)),
            "identity": "input_rows = kept_rows + dropped_rows",
            "per_rule_identity": "rows_out = rows_in - dropped; affected counts matched rows, not cells",
            "all_rule_identities_hold": all(
                item["rows_out"] == item["rows_in"] - item["dropped"] for item in rule_summaries
            ),
            "rule_chain_holds": chain_holds,
        },
    }


def make_svg(stats):
    entries = [("input", stats["input_rows"], "input")]
    entries.extend((item["id"], item["rows_out"], "rows_out") for item in stats["rules"])
    entries.append(("kept", stats["kept_rows"], "kept"))
    width = 760
    row_height = 34
    height = 100 + row_height * len(entries)
    maximum = max(1, stats["input_rows"])
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (width, height, width, height),
        '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (width, height),
        '<text x="24" y="30" font-family="sans-serif" font-size="18" font-weight="bold" fill="#17202a">Cleaning row accounting</text>',
        '<text x="24" y="52" font-family="sans-serif" font-size="12" fill="#566573">Bars show rows remaining after each ordered rule; counts are row counts.</text>',
    ]
    for index, (label, count, role) in enumerate(entries):
        y = 76 + index * row_height
        bar_width = int(round(480 * count / maximum))
        color = "#2874a6" if role == "rows_out" else ("#1e8449" if role == "kept" else "#707b7c")
        parts.append('<text x="24" y="%d" font-family="monospace" font-size="12" fill="#17202a">%s</text>' % (y + 14, html.escape(label)))
        parts.append('<rect x="240" y="%d" width="%d" height="18" fill="%s"/>' % (y, bar_width, color))
        parts.append('<text x="%d" y="%d" font-family="monospace" font-size="12" fill="#17202a">%d</text>' % (726, y + 14, count))
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def contract_keys(contract):
    """Return actual deliverable field names for both supported contract layouts."""
    if contract is None:
        return []
    if isinstance(contract, list):
        entries = contract
    elif isinstance(contract, dict):
        if any(not isinstance(key, str) for key in contract):
            raise CleaningError("CONTRACT_ERROR", "output_contract keys must be strings", 65)
        if "fields" not in contract:
            return list(contract)
        entries = contract["fields"]
        if not isinstance(entries, list):
            raise CleaningError("CONTRACT_ERROR", "output_contract.fields must be an array", 65)
    else:
        raise CleaningError("CONTRACT_ERROR", "output_contract must be an object or array", 65)
    names = []
    for position, entry in enumerate(entries, 1):
        if isinstance(entry, str):
            name = entry
        elif isinstance(entry, dict):
            name = next((entry[key] for key in ("name", "field", "key") if key in entry), None)
        else:
            name = None
        if not isinstance(name, str) or not name.strip():
            raise CleaningError(
                "CONTRACT_ERROR", "Contract field %d needs a nonempty name/field/key" % position, 65
            )
        names.append(name)
    if len(set(names)) != len(names):
        raise CleaningError("CONTRACT_ERROR", "output_contract field names contain duplicates", 65)
    return names


def source_descriptor(role, path):
    path = Path(path)
    return {"role": role, "path": display_path(path), "sha256": sha256_file(path)}


def available_files(output_dir):
    files = {}
    for relative in CORE_RELATIVE_FILES + ("audit/audit.json", "report.md"):
        path = output_dir / relative
        if path.is_file():
            files[relative] = {"path": relative, "sha256": sha256_file(path)}
    return files


def recognized_contract_value(key, context):
    normalized = key.lower()
    outputs = context.get("outputs", {})
    stats = context.get("statistics")
    exact = {
        "case_id": context.get("case_id"),
        "status": context.get("status"),
        "run_status": context.get("status"),
        "cleaned_table": outputs.get("cleaned.csv"),
        "cleaned_csv": outputs.get("cleaned.csv"),
        "cleaned_data": outputs.get("cleaned.csv"),
        "row_fate": outputs.get("audit/row_fate.csv"),
        "cell_changes": outputs.get("audit/cell_changes.csv"),
        "change_records": outputs.get("audit/cell_changes.csv"),
        "audit": outputs.get("audit/audit.json"),
        "audit_json": outputs.get("audit/audit.json"),
        "statistics": outputs.get("statistics.json"),
        "stats": outputs.get("statistics.json"),
        "plot": outputs.get("cleaning_impact.svg"),
        "figure": outputs.get("cleaning_impact.svg"),
        "figures": [outputs["cleaning_impact.svg"]] if outputs.get("cleaning_impact.svg") else [],
        "chart": outputs.get("cleaning_impact.svg"),
        "report": outputs.get("report.md"),
        "report_md": outputs.get("report.md"),
        "quality_evidence": [outputs[key] for key in (
            "audit/audit.json", "audit/row_fate.csv", "audit/cell_changes.csv", "audit/rule_summary.csv"
        ) if outputs.get(key)],
        "exceptions": context.get("error") or context.get("uncertainty", []),
        "code": "scripts/cleaning_accountability.py",
        "log": outputs.get("audit/audit.json"),
        "sources": context.get("sources", []),
        "uncertainty": context.get("uncertainty", []),
        "limitations": context.get("uncertainty", []),
        "warnings": context.get("uncertainty", []),
        "outputs": outputs,
        "artifacts": outputs,
        "files": context.get("files", []),
        "rules": stats.get("rules", []) if stats else [],
        "error": context.get("error"),
    }
    if key in exact:
        return exact[key]
    if "clean" in normalized and ("path" in normalized or "file" in normalized or "table" in normalized):
        return outputs.get("cleaned.csv")
    if "report" in normalized:
        return outputs.get("report.md")
    if "audit" in normalized:
        return outputs.get("audit/audit.json")
    if "fate" in normalized:
        return outputs.get("audit/row_fate.csv")
    if "stat" in normalized:
        return outputs.get("statistics.json")
    if "plot" in normalized or "figure" in normalized or "chart" in normalized:
        return outputs.get("cleaning_impact.svg")
    if "uncertain" in normalized or "limitation" in normalized:
        return context.get("uncertainty", [])
    if normalized == "summary" and stats:
        return "Input %(input_rows)d rows; kept %(kept_rows)d; dropped %(dropped_rows)d." % stats
    return None


def build_result(case_id, contract, status, context=None, overrides=None):
    context = dict(context or {})
    context.update({"case_id": case_id, "status": status})
    overrides = overrides or {}
    keys = contract_keys(contract)
    result = {key: None for key in keys}
    result["case_id"] = case_id
    result["output_contract"] = contract
    for key in keys:
        if key in {"case_id", "output_contract"}:
            continue
        value = recognized_contract_value(key, context)
        if key in overrides:
            value = overrides[key]
        result[key] = value
    result["status"] = status
    result["cleaning_skill_version"] = VERSION
    result["sources"] = context.get("sources", [])
    result["uncertainty"] = context.get("uncertainty", [])
    result["outputs"] = context.get("outputs", {})
    result["files"] = context.get("files", [])
    change_records = context.get("change_records")
    if change_records is None:
        change_records = [
            {"stage": "initialization", "change": "Persisted an honest partial result before reading data."}
        ]
        if context.get("outputs"):
            change_records.append({
                "stage": "cleaning",
                "change": "Recorded available ordered row fates and typed cell old/new values; see audit outputs.",
            })
        if context.get("error"):
            change_records.append({"stage": "finalization", "change": "Recorded the actual failure and incomplete contract coverage."})
        elif context.get("outputs"):
            change_records.append({"stage": "finalization", "change": "Set status from actual artifact and output_contract coverage."})
    result["change_records"] = change_records
    result["error"] = context.get("error")
    unmapped = [key for key in keys if key != "output_contract" and result.get(key) is None and key not in {"error"}]
    result["unpopulated_contract_fields"] = unmapped
    return result


def write_report(output_dir, case_id, audit, stats):
    lines = [
        "# Cleaning accountability report",
        "",
        "- Case ID: `%s`" % case_id,
        "- Cleaning status: **%s**" % ("success" if audit["reversibility"]["verified"] else "failed"),
        "- Input rows: **%d**" % stats["input_rows"],
        "- Kept rows: **%d**" % stats["kept_rows"],
        "- Dropped rows: **%d**" % stats["dropped_rows"],
        "- Cell changes: **%d**" % audit["cell_changes"],
        "",
        "## Input and configuration evidence",
        "",
        "| Role | Path | SHA-256 |",
        "|---|---|---|",
    ]
    for source in audit["sources"]:
        lines.append("| %s | `%s` | `%s` |" % (source["role"], source["path"].replace("|", "\\|"), source["sha256"]))
    lines.extend([
        "",
        "The rule list is the execution priority. Every mutating rule carries a user-supplied",
        "task/data-dictionary source locator and justification; the engine does not infer those.",
        "",
        "## Ordered rules and row accounting",
        "",
        "| Position | Rule | Type | Action | rows_in | rows_out | affected | dropped | cells_changed |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for position, rule in enumerate(stats["rules"], 1):
        lines.append("| %d | `%s` | %s | %s | %d | %d | %d | %d | %d |" % (
            position, rule["id"], rule["type"], rule["action"], rule["rows_in"], rule["rows_out"],
            rule["affected"], rule["dropped"], rule["cells_changed"],
        ))
    lines.extend([
        "",
        "For every rule: `rows_out = rows_in - dropped`. `affected` is the number of",
        "matched rows (including non-destructive flags), not the number of changed cells.",
        "Globally: `input_rows = kept_rows + dropped_rows`, or `%d = %d + %d`." % (
            stats["input_rows"], stats["kept_rows"], stats["dropped_rows"]
        ),
        "",
        "## Missingness by column",
        "",
        "| Column | Missing before | Missing after | Numeric count after |",
        "|---|---:|---:|---:|",
    ])
    for column, item in stats["column_statistics"].items():
        lines.append("| `%s` | %d | %d | %d |" % (
            column, item["missing_before"], item["missing_after"], item["numeric_count_after"]
        ))
    lines.extend([
        "",
        "## Reversibility and verification",
        "",
        "`audit/cell_changes.csv` stores type-preserving JSON old/new values. The engine reversed",
        "every change in reverse sequence order and compared each restored row with its original",
        "row hash. Verified rows: **%d**." % audit["reversibility"]["restored_rows"],
        "",
        "Run `python3 cleaning_accountability.py verify --run-dir <output>` to recheck core file",
        "hashes and reverse replay, or `restore --run-dir <output> --output restored.csv` to write",
        "the logically restored source table. SQLite restoration is a typed logical table, not a",
        "recreated database file; NULL and empty strings can look identical in CSV.",
        "",
        "## Outputs and limits",
        "",
        "- `cleaned.csv`: surviving rows, original column schema and order.",
        "- `audit/row_fate.csv`: every input row, terminal fate, output position and full rule trace.",
        "- `audit/row_states.jsonl`: typed final/drop-time states needed for reverse replay.",
        "- `statistics.json`: before/after missingness and numeric summaries from the same rows.",
        "- `cleaning_impact.svg`: row counts after each rule; not a distributional scientific plot.",
        "",
    ])
    if audit["uncertainty"]:
        lines.append("Limitations and unresolved items:")
        lines.extend("- " + item for item in audit["uncertainty"])
    else:
        lines.append("No additional engine-level uncertainty was recorded.")
    lines.extend([
        "",
        "This report covers cleaning accountability only; it does not establish source truth,",
        "perform inferential tests, or justify scientific conclusions.",
        "",
    ])
    atomic_write_text(output_dir / "report.md", "\n".join(lines))


def prepare_output_directory(path, overwrite):
    try:
        path.mkdir(parents=True, exist_ok=True)
        existing = [item for item in path.iterdir() if not item.name.endswith(".tmp")]
    except OSError as exc:
        raise CleaningError("OUTPUT_CREATE_ERROR", "Cannot initialize output %s: %s" % (path, exc), 73) from exc
    if existing and not overwrite:
        raise CleaningError(
            "OUTPUT_NOT_EMPTY", "Output directory is not empty; use a new directory or --overwrite", 73,
            {"path": str(path)},
        )


def run_pipeline(args):
    case_path = Path(args.case).expanduser().resolve()
    task_path = Path(args.task).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    work_root = Path(args.work_dir).expanduser().resolve()
    case_id = None
    contract = {}
    output_ready = False
    context = {"sources": [], "uncertainty": [], "outputs": {}, "files": []}
    try:
        if not case_path.is_file():
            raise CleaningError("CASE_NOT_FOUND", "case.json does not exist: %s" % case_path, 66)
        case = load_json(case_path)
        if not isinstance(case, dict) or "case_id" not in case:
            raise CleaningError("CASE_SCHEMA_ERROR", "case.json must be an object containing case_id", 65)
        case_id = case["case_id"]
        if isinstance(case_id, (dict, list)):
            raise CleaningError("CASE_SCHEMA_ERROR", "case_id must be a JSON scalar", 65)
        contract = case.get("output_contract", {})
        contract_keys(contract)
        prepare_output_directory(output_dir, args.overwrite)
        output_ready = True
        # Honest partial is persisted before configuration, source reading, or cleaning.
        write_json(output_dir / "result.json", build_result(
            case_id, contract, "partial", {**context, "uncertainty": ["Run initialized; cleaning has not completed."]}
        ))
        try:
            task_text = task_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise CleaningError("TASK_READ_ERROR", "Cannot read task.md: %s" % exc, 66) from exc
        if not task_text.strip():
            raise CleaningError("TASK_READ_ERROR", "task.md is empty", 65)
        config_base = case_path.parent
        if args.config:
            config_path = Path(args.config).expanduser().resolve()
            config = load_json(config_path)
            config_base = config_path.parent
        elif isinstance(case.get("cleaning_config"), str):
            config_path = resolve_path(case["cleaning_config"], case_path.parent)
            config = load_json(config_path)
            config_base = config_path.parent
        elif isinstance(case.get("cleaning_config"), dict):
            config_path = None
            config = case["cleaning_config"]
        elif isinstance(case.get("cleaning"), dict):
            config_path = None
            config = case["cleaning"]
        else:
            config_path = None
            config = {}
        if not isinstance(config, dict):
            raise CleaningError("CONFIG_SCHEMA_ERROR", "Cleaning configuration must be an object", 65)
        config = dict(config)
        if args.input:
            config["input"] = {"path": str(resolve_path(args.input, Path.cwd()))}
        if args.table:
            if "input" not in config:
                raise CleaningError("CONFIG_SCHEMA_ERROR", "--table also requires an input", 65)
            config["input"] = dict(config["input"])
            config["input"]["table"] = args.table
        rules = normalize_rules(config)
        config["rules"] = rules
        config, config_base = discover_source(case, case_path, config, config_base)
        input_path, columns, input_rows, source_details = read_source(config["input"], config_base)
        work_dir = work_root / "cleaning_accountability"
        work_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = work_dir / ("source_snapshot" + input_path.suffix.lower())
        shutil.copyfile(input_path, snapshot_path)
        atomic_write_text(work_dir / "case_snapshot.json", pretty_json(case))
        atomic_write_text(work_dir / "task_snapshot.md", task_path.read_text(encoding="utf-8-sig"))
        write_json(work_dir / "resolved_config.json", config)
        atomic_write_text(work_dir / "run.log", "initialized\ncase_task_config_read\ninput_read\nsnapshot_written\n")
        input_hash = sha256_file(input_path)
        rows = make_rows(columns, input_rows)
        changes, rule_summaries = process_rules(rows, columns, rules, config)
        stats = build_statistics(rows, columns, config, rule_summaries)
        if not (
            stats["row_accounting"]["all_rule_identities_hold"]
            and stats["row_accounting"]["rule_chain_holds"]
            and stats["row_accounting"]["input_equals_kept_plus_dropped"]
        ):
            raise CleaningError("INTERNAL_ACCOUNTING_ERROR", "A row accounting identity failed", 70)
        (output_dir / "audit").mkdir(parents=True, exist_ok=True)
        kept_states = [row["state"] for row in rows if row["active"]]
        atomic_write_text(output_dir / "cleaned.csv", csv_text(columns, kept_states))
        output_positions = {}
        position = 0
        for row in rows:
            if row["active"]:
                position += 1
                output_positions[row["row_id"]] = position
        fate_records = []
        state_records = []
        for row in rows:
            fate_records.append({
                "row_id": row["row_id"],
                "source_row": row["source_row"],
                "final_fate": row["fate"],
                "terminal_rule": row["terminal_rule"] or "",
                "output_row": output_positions.get(row["row_id"], ""),
                "flags": json.dumps(row["flags"], ensure_ascii=False, separators=(",", ":")),
                "original_row_sha256": row_hash(row["original"]),
                "final_state_sha256": row_hash(row["state"]),
                "rule_trace_json": json.dumps(row["trace"], ensure_ascii=False, separators=(",", ":")),
            })
            state_records.append({
                "row_id": row["row_id"], "source_row": row["source_row"],
                "final_fate": row["fate"], "state": row["state"],
            })
        change_records = []
        for change in changes:
            change_records.append({
                "sequence": change["sequence"], "row_id": change["row_id"],
                "source_row": change["source_row"], "rule_id": change["rule_id"],
                "column": change["column"],
                "old_value_json": canonical_json(change["old_value"]),
                "new_value_json": canonical_json(change["new_value"]),
                "old_value_sha256": value_hash(change["old_value"]),
                "new_value_sha256": value_hash(change["new_value"]),
                "reason": change["reason"],
            })
        atomic_write_text(output_dir / "audit/row_fate.csv", csv_from_fieldnames(list(fate_records[0]), fate_records))
        change_fields = [
            "sequence", "row_id", "source_row", "rule_id", "column", "old_value_json",
            "new_value_json", "old_value_sha256", "new_value_sha256", "reason",
        ]
        atomic_write_text(output_dir / "audit/cell_changes.csv", csv_from_fieldnames(change_fields, change_records))
        atomic_write_text(output_dir / "audit/rule_summary.csv", csv_from_fieldnames([
            "position", "id", "type", "action", "rows_in", "rows_out", "affected", "dropped",
            "cells_changed", "details_json",
        ], [{
            "position": index, "id": rule["id"], "type": rule["type"], "action": rule["action"],
            "rows_in": rule["rows_in"], "rows_out": rule["rows_out"], "affected": rule["affected"],
            "dropped": rule["dropped"], "cells_changed": rule["cells_changed"],
            "details_json": canonical_json(rule["details"]),
        } for index, rule in enumerate(rule_summaries, 1)]))
        atomic_write_text(output_dir / "audit/row_states.jsonl", "".join(
            canonical_json(record) + "\n" for record in state_records
        ))
        # In-memory reverse replay is mandatory before success can be reported.
        restored = restore_rows(state_records, changes, fate_records)
        if len(restored) != len(input_rows) or any(
            canonical_json(restored[index]) != canonical_json(input_rows[index])
            for index in range(len(input_rows))
        ):
            raise CleaningError("REVERSIBILITY_ERROR", "Restored rows differ from source rows", 70)
        write_json(output_dir / "statistics.json", stats)
        atomic_write_text(output_dir / "cleaning_impact.svg", make_svg(stats))
        sources = []
        for role, path in (("case", case_path), ("task", task_path), ("input", input_path)):
            sources.append(source_descriptor(role, path))
        if config_path:
            sources.append(source_descriptor("config", config_path))
        uncertainty = []
        if not any(rule["type"] == "outliers" for rule in rules):
            uncertainty.append("No outlier rule was configured; outliers were not assessed by this run.")
        if not any(rule["type"] == "missing" for rule in rules):
            uncertainty.append("No missing-value rule was configured.")
        for rule in rule_summaries:
            for column, parameter in rule.get("details", {}).get("parameters", {}).items():
                if parameter.get("not_fitted"):
                    uncertainty.append("%s: %s had insufficient numeric data to fit thresholds." % (rule["id"], column))
        if source_details.get("table"):
            uncertainty.append("SQLite recovery is a logical typed table, not byte-level database recovery.")
        output_hashes = {
            relative: sha256_file(output_dir / relative) for relative in CORE_RELATIVE_FILES
        }
        audit = {
            "skill": "cleaning-accountability", "version": VERSION,
            "case_id": case_id, "python_version": platform_python_version(),
            "sources": sources,
            "input": {
                "path": config["input"]["path"], "format": config["input"].get("format", "auto"),
                "sha256": input_hash, "rows": len(rows), "columns": columns,
                "details": source_details, "work_snapshot_name": snapshot_path.name,
            },
            "resolved_config_sha256": value_hash(config),
            "rules": rule_summaries,
            "row_accounting": stats["row_accounting"],
            "input_rows": len(rows), "kept_rows": stats["kept_rows"],
            "dropped_rows": stats["dropped_rows"], "cell_changes": len(changes),
            "reversibility": {
                "verified": True, "restored_rows": len(restored),
                "method": "typed final/drop-time states plus reverse-ordered old/new cell changes",
            },
            "output_hashes": output_hashes,
            "uncertainty": uncertainty,
        }
        write_json(output_dir / "audit/audit.json", audit)
        write_report(output_dir, case_id, audit, stats)
        outputs = {relative: relative for relative in CORE_RELATIVE_FILES + ("audit/audit.json", "report.md")}
        files = [
            {"path": relative, "sha256": sha256_file(output_dir / relative)}
            for relative in CORE_RELATIVE_FILES + ("audit/audit.json", "report.md")
        ]
        overrides = load_json(args.result_fields) if args.result_fields else {}
        if not isinstance(overrides, dict):
            raise CleaningError("CONTRACT_ERROR", "--result-fields must contain a JSON object", 65)
        unknown_override = sorted(set(overrides) - set(contract_keys(contract)))
        if unknown_override:
            raise CleaningError(
                "CONTRACT_ERROR", "result-fields keys absent from output_contract: %s" % ", ".join(unknown_override), 65
            )
        provisional = build_result(case_id, contract, "success", {
            "sources": sources, "uncertainty": uncertainty, "outputs": outputs,
            "files": files, "statistics": stats,
        }, overrides)
        final_status = "partial" if provisional["unpopulated_contract_fields"] else "success"
        if provisional["unpopulated_contract_fields"]:
            uncertainty = uncertainty + ["Some output_contract fields need task-specific values; see unpopulated_contract_fields."]
            provisional = build_result(case_id, contract, final_status, {
                "sources": sources, "uncertainty": uncertainty, "outputs": outputs,
                "files": files, "statistics": stats,
            }, overrides)
        write_json(output_dir / "result.json", provisional)
        with (work_dir / "run.log").open("a", encoding="utf-8", newline="") as handle:
            handle.write("rules_applied\nreverse_replay_verified\noutputs_written\nstatus_" + final_status + "\n")
        print(canonical_json({"status": final_status, "output_dir": str(output_dir), "rows": stats["input_rows"], "kept": stats["kept_rows"]}))
        return 0
    except CleaningError as exc:
        return handle_run_failure(output_dir, output_ready, case_id, contract, context, exc)
    except Exception as exc:
        wrapped = CleaningError("UNEXPECTED_INTERNAL_ERROR", "%s: %s" % (type(exc).__name__, exc), 70)
        return handle_run_failure(output_dir, output_ready, case_id, contract, context, wrapped)


def platform_python_version():
    return "%d.%d.%d" % sys.version_info[:3]


def handle_run_failure(output_dir, output_ready, case_id, contract, context, error):
    if output_ready:
        files = available_files(output_dir)
        outputs = {relative: relative for relative in files}
        partial_artifacts = "cleaned.csv" in files
        status = "partial" if partial_artifacts else "failed"
        error_object = {"code": error.code, "message": error.message, "details": error.details}
        try:
            write_json(output_dir / "error.json", error_object)
            result = build_result(case_id, contract, status, {
                **context, "outputs": outputs, "files": list(files.values()), "error": error_object,
                "uncertainty": context.get("uncertainty", []) + ["Run did not complete: " + error.message],
            })
            write_json(output_dir / "result.json", result)
        except Exception as write_error:
            print("failed to write error result: %s" % write_error, file=sys.stderr)
    print(canonical_json({"status": "failed", "error_code": error.code, "message": error.message}), file=sys.stderr)
    return error.exit_code


def read_csv_dicts(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    except (OSError, UnicodeError, csv.Error) as exc:
        raise CleaningError("AUDIT_READ_ERROR", "Cannot read %s: %s" % (path, exc), 65) from exc


def load_recovery(run_dir, verify_hashes=True):
    run_dir = Path(run_dir).expanduser().resolve()
    audit = load_json(run_dir / "audit/audit.json")
    if verify_hashes:
        for relative, expected in audit.get("output_hashes", {}).items():
            path = run_dir / relative
            if not path.is_file() or sha256_file(path) != expected:
                raise CleaningError("OUTPUT_HASH_MISMATCH", "Core output hash mismatch: " + relative, 65)
    state_records = []
    try:
        with (run_dir / "audit/row_states.jsonl").open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                state_records.append(json.loads(line, object_pairs_hook=no_duplicate_keys, parse_constant=reject_json_constant))
    except (OSError, UnicodeError, ValueError) as exc:
        raise CleaningError("AUDIT_READ_ERROR", "Cannot read row states: %s" % exc, 65) from exc
    change_rows = read_csv_dicts(run_dir / "audit/cell_changes.csv")
    changes = []
    for row in change_rows:
        try:
            changes.append({
                "sequence": int(row["sequence"]), "row_id": row["row_id"],
                "column": row["column"], "old_value": json.loads(row["old_value_json"]),
                "new_value": json.loads(row["new_value_json"]),
            })
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            raise CleaningError("AUDIT_READ_ERROR", "Invalid cell change record: %s" % exc, 65) from exc
    fate = read_csv_dicts(run_dir / "audit/row_fate.csv")
    restored = restore_rows(state_records, changes, fate)
    return audit, restored


def command_verify(args):
    try:
        audit, restored = load_recovery(args.run_dir, verify_hashes=True)
        print(canonical_json({
            "status": "success", "core_hashes_verified": True,
            "reversibility_verified": True, "restored_rows": len(restored),
            "case_id": audit.get("case_id"),
        }))
        return 0
    except CleaningError as exc:
        print(canonical_json({"status": "failed", "error_code": exc.code, "message": exc.message}), file=sys.stderr)
        return exc.exit_code


def command_restore(args):
    try:
        audit, restored = load_recovery(args.run_dir, verify_hashes=True)
        output = Path(args.output).expanduser().resolve()
        if output.exists() and not args.overwrite:
            raise CleaningError("OUTPUT_EXISTS", "Refusing to overwrite restore output without --overwrite", 73)
        columns = audit["input"]["columns"]
        atomic_write_text(output, csv_text(columns, restored))
        print(canonical_json({
            "status": "success", "restored_rows": len(restored), "output": str(output),
            "logical_rows_verified": True,
        }))
        return 0
    except CleaningError as exc:
        print(canonical_json({"status": "failed", "error_code": exc.code, "message": exc.message}), file=sys.stderr)
        return exc.exit_code


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run", help="clean a source and write an accountable run")
    run.add_argument("--case", default="/input/case.json")
    run.add_argument("--task", default="/input/task.md")
    run.add_argument("--work-dir", default="/app/work")
    run.add_argument("--output-dir", default="/app/output")
    run.add_argument("--config", help="explicit cleaning JSON; otherwise case cleaning_config/cleaning or safe defaults")
    run.add_argument("--input", help="input path override")
    run.add_argument("--table", help="SQLite table/view override")
    run.add_argument("--result-fields", help="JSON object supplying task-specific output_contract values")
    run.add_argument("--overwrite", action="store_true", help="allow generated files to overwrite a prior run")
    verify = subparsers.add_parser("verify", help="verify core hashes and reverse replay")
    verify.add_argument("--run-dir", required=True)
    restore = subparsers.add_parser("restore", help="write a logically restored CSV")
    restore.add_argument("--run-dir", required=True)
    restore.add_argument("--output", required=True)
    restore.add_argument("--overwrite", action="store_true")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "run":
        return run_pipeline(args)
    if args.command == "verify":
        return command_verify(args)
    return command_restore(args)


if __name__ == "__main__":
    sys.exit(main())
