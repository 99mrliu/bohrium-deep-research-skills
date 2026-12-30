#!/usr/bin/env python3
"""Transactional standardized renderer for structured literature extraction rows.

Python 3 standard library only. No network, no PDF extraction, no row deletion.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any

VERSION = "2.2.0"
REQUIRED_GATES = [
    "row_conservation",
    "raw_immutable",
    "conversion_recompute",
    "no_cross_context_merge",
    "csv_json_consistency",
    "output_contract_coverage",
    "rulebook_integrity",
    "source_coverage",
    "artifact_hash",
]
CORE_ARTIFACTS = [
    "cleaned_rows.csv",
    "cleaned_rows.json",
    "change_records.json",
    "review_queue.json",
]
ALL_ARTIFACTS = CORE_ARTIFACTS + ["quality_gates.json", "quality_report.md"]
CSV_COLUMNS = [
    "row_id", "input_index", "input_row_id", "source_name", "source_path",
    "source_locator", "source_id", "source_identity", "duplicate_locator", "entity", "property_raw", "property",
    "value_raw", "unit_raw", "value", "value_exact", "value_min",
    "value_min_exact", "value_max", "value_max_exact", "unit",
    "numeric_status", "context", "temperature", "pressure", "method",
    "experiment_id", "sample_id", "replicate", "note",
    "missing_fields", "anomaly_flags", "unmapped_fields", "core_key",
    "context_key", "exact_key", "duplicate_group", "duplicate_of",
    "duplicate_status", "duplicate_flags", "raw_sha256", "raw_input",
    "value_text", "data_type", "qualifier", "verified",
    "mapped_fields",
]
NUMBER = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
SINGLE_RE = re.compile(r"^\s*(" + NUMBER + r")\s*(.*?)\s*$")
INTERVAL_RE = re.compile(
    r"^\s*(" + NUMBER + r")\s*(?:–|—|\.\.|~|\bto\b|-)\s*(" + NUMBER + r")\s*(.*?)\s*$",
    re.IGNORECASE,
)
BRACKET_INTERVAL_RE = re.compile(
    r"^\s*[\[\(]\s*(" + NUMBER + r")\s*,\s*(" + NUMBER + r")\s*[\]\)]\s*(.*?)\s*$"
)


class FatalInputError(Exception):
    pass


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def pretty_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def write_json(path: Path, value: Any) -> None:
    write_text(path, pretty_json(value))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def normalize_name(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    text = text.replace("_", " ").replace("-", " ")
    return " ".join(text.split())


def normalize_unit(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    text = text.translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-"))
    text = text.replace("μ", "µ")
    return " ".join(text.replace("–", "-").replace("—", "-").replace("−", "-").split())


def is_missing(value: Any, tokens: set[str]) -> bool:
    return value is None or (isinstance(value, str) and value.strip().casefold() in tokens)


def display_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return canonical_json(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def text_value(value: Any) -> str | None:
    if value is None:
        return None
    value = display_value(value)
    if value is None:
        return None
    return str(value).strip()


def decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def quantize_decimal(value: Decimal, places: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 80
        quantum = Decimal(1).scaleb(-places)
        try:
            return value.quantize(quantum, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise FatalInputError(f"Decimal cannot be represented at {places} fractional places: {value}")


def decimal_number(value: Decimal) -> int | float:
    text = decimal_text(value)
    if "." not in text:
        try:
            return int(text)
        except ValueError:
            pass
    result = float(text)
    if not math.isfinite(result):
        raise FatalInputError(f"Non-finite JSON number after conversion: {text}")
    return result


def parse_decimal(text: str) -> Decimal:
    compact = text.replace(",", "")
    try:
        value = Decimal(compact)
    except InvalidOperation:
        raise ValueError(f"invalid decimal: {text}")
    if not value.is_finite():
        raise ValueError(f"non-finite decimal: {text}")
    return value


def parse_numeric(raw: Any) -> dict[str, Any]:
    if isinstance(raw, bool) or raw is None:
        return {"ok": False, "error": "not a numeric scalar"}
    if isinstance(raw, int):
        return {"ok": True, "interval": False, "numbers": [Decimal(raw)], "suffix": "", "qualifier": ""}
    if isinstance(raw, float):
        if not math.isfinite(raw):
            return {"ok": False, "error": "non-finite number"}
        return {"ok": True, "interval": False, "numbers": [Decimal(str(raw))], "suffix": "", "qualifier": ""}
    if not isinstance(raw, str):
        return {"ok": False, "error": "nested value is not a numeric scalar"}
    raw = unicodedata.normalize("NFKC", raw).replace("−", "-").replace("–", "-").replace("—", "-")
    qualifier = ""
    qualifier_match = re.match(r"^\s*(≈|~|<=|>=|<|>|≤)\s*(.*)$", raw)
    if qualifier_match:
        qualifier, raw = qualifier_match.groups()
    match = BRACKET_INTERVAL_RE.fullmatch(raw)
    if match:
        return {
            "ok": True, "interval": True,
            "numbers": [parse_decimal(match.group(1)), parse_decimal(match.group(2))],
            "suffix": match.group(3).strip(), "qualifier": qualifier,
        }
    match = INTERVAL_RE.fullmatch(raw)
    if match:
        return {
            "ok": True, "interval": True,
            "numbers": [parse_decimal(match.group(1)), parse_decimal(match.group(2))],
            "suffix": match.group(3).strip(), "qualifier": qualifier,
        }
    match = SINGLE_RE.fullmatch(raw)
    if match:
        return {
            "ok": True, "interval": False, "numbers": [parse_decimal(match.group(1))],
            "suffix": match.group(2).strip(), "qualifier": qualifier,
        }
    return {"ok": False, "error": "no supported number or endpoint pair"}


def normalize_typed_value(raw: Any, prop: dict[str, Any] | None) -> tuple[Any, str, str | None]:
    """Return (standardized text/bool, data type, error code)."""
    kind = prop.get("value_type", "number") if prop else "text"
    if kind == "boolean":
        token = normalize_name(raw)
        if token in {"true", "yes", "y", "1", "present", "positive"}:
            return True, kind, None
        if token in {"false", "no", "n", "0", "absent", "negative"}:
            return False, kind, None
        return None, kind, "INVALID_BOOLEAN"
    if kind == "categorical":
        token = normalize_name(raw)
        for canonical, aliases in prop.get("allowed_values", {}).items():
            accepted = {normalize_name(canonical)}
            accepted.update(normalize_name(alias) for alias in (aliases if isinstance(aliases, list) else [aliases]))
            if token in accepted:
                return canonical, kind, None
        return None, kind, "INVALID_ALLOWED_VALUE"
    return text_value(raw), kind, None


def normalize_boolean_field(raw: Any) -> tuple[bool | None, str | None]:
    if raw is None:
        return None, None
    if isinstance(raw, bool):
        return raw, None
    token = normalize_name(raw)
    if token in {"true", "yes", "y", "1", "present", "positive"}:
        return True, None
    if token in {"false", "no", "n", "0", "absent", "negative"}:
        return False, None
    return None, "INVALID_BOOLEAN"


def load_json(path: Path) -> Any:
    notices = []
    text, encoding = read_text_auto(path, notices)
    def no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise FatalInputError(f"duplicate JSON key {key!r} in {path}")
            result[key] = value
        return result

    def reject_constant(token: str) -> None:
        raise ValueError(f"non-finite JSON constant is forbidden: {token}")
    return json.loads(
        text,
        parse_constant=reject_constant,
        object_pairs_hook=no_duplicate_keys,
    )


def read_text_auto(path: Path, notices: list[dict[str, Any]] | None = None) -> tuple[str, str]:
    """Decode strict UTF-8 first, then explicit BOM/legacy fallbacks.

    Every fallback is surfaced as an encoding-recovery notice; bytes are never
    dropped with errors='ignore' or replaced with a lossy replacement glyph.
    """
    data = path.read_bytes()
    candidates = ["utf-8-sig"]
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates.insert(0, "utf-16")
    candidates.extend(["gb18030", "cp1252"])
    for encoding in candidates:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if encoding != "utf-8-sig" and notices is not None:
            notices.append({"kind": "encoding_recovery", "path": str(path.resolve()),
                            "encoding": encoding, "bytes": len(data),
                            "message": f"UTF-8 decoding failed; recovered losslessly using {encoding}."})
        return text, encoding
    raise ValueError("cannot decode as UTF-8, UTF-16 BOM, GB18030, or CP1252")


def delimited_format(path: Path) -> tuple[str, str]:
    """Return (delimiter, label) for supported text tables.

    CSV always uses a comma. A .txt table must have a comma or tab in its
    header; plain prose is retained as a source but never promoted to rows.
    """
    if path.suffix.casefold() == ".csv":
        return ",", "comma"
    notices: list[dict[str, Any]] = []
    text, _encoding = read_text_auto(path, notices)
    header = next((line for line in text.splitlines() if line.strip()), "")
    if not header:
        raise ValueError("table has no header")
    if "\t" in header and header.count("\t") >= header.count(","):
        return "\t", "tab"
    if "," in header:
        return ",", "comma"
    return "", "non_tabular"


RECORD_KEYS = {
    "rows", "records", "data", "entries", "measurements", "observations",
    "extracted_data", "extracted_records", "literature_records", "items", "tables",
}
EXCLUDED_JSON_KEYS = {"output_contract", "input_contract", "schema", "json_schema", "rules", "cleaning_rules"}


def discover_json_groups(
    value: Any, path: str = "$", root: bool = True
) -> list[tuple[str, list[Any], list[str] | None]]:
    """Discover record tables without confusing metadata arrays with measurements."""
    if isinstance(value, list):
        return [(path, value, None)] if root else []
    if not isinstance(value, dict):
        return []
    groups: list[tuple[str, list[Any], list[str] | None]] = []
    for key, child in value.items():
        if key in EXCLUDED_JSON_KEYS:
            continue
        child_path = f"{path}.{key}"
        if isinstance(child, dict):
            groups.extend(discover_json_groups(child, child_path, False))
        elif isinstance(child, list) and key in RECORD_KEYS:
            columns = next((value[name] for name in ("columns", "headers", "fields")
                            if isinstance(value.get(name), list)), None)
            wrappers = [item for item in child if isinstance(item, dict)
                        and any(record_key in item for record_key in RECORD_KEYS)]
            if columns is None and wrappers and len(wrappers) == len(child):
                for position, item in enumerate(child):
                    groups.extend(discover_json_groups(item, f"{child_path}[{position}]", False))
            else:
                normalized_columns = [str(column) for column in columns] if columns is not None else None
                groups.append((child_path, child, normalized_columns))
    return groups


def load_rules(path: Path) -> dict[str, Any]:
    rules = load_json(path)
    validate_rules(rules)
    return rules


def merge_case_rules(case: Any, rules: dict[str, Any]) -> dict[str, Any]:
    """Merge explicit case rules by stable ID; no case-specific auto guessing."""
    merged = copy.deepcopy(rules)
    override = None
    if isinstance(case, dict):
        override = case.get("rules", case.get("cleaning_rules"))
    if override is None:
        return merged
    if not isinstance(override, dict):
        raise FatalInputError("case rules/cleaning_rules must be an object")
    allowed = {"field_rules", "property_rules", "unit_rules", "missing_tokens", "duplicate_rules"}
    unknown = sorted(set(override) - allowed)
    if unknown:
        raise FatalInputError(f"unsupported case rule sections: {unknown}")
    for collection in ("field_rules", "property_rules", "unit_rules"):
        by_id = {rule["id"]: rule for rule in merged[collection]}
        additions = override.get(collection, [])
        if not isinstance(additions, list):
            raise FatalInputError(f"case rules {collection} must be a list")
        for rule in additions:
            if not isinstance(rule, dict) or not rule.get("id"):
                raise FatalInputError(f"invalid case rule in {collection}")
            by_id[rule["id"]] = copy.deepcopy(rule)
        merged[collection] = sorted(by_id.values(), key=lambda r: (int(r.get("priority", 9999)), r["id"]))
    if "missing_tokens" in override:
        if not isinstance(override["missing_tokens"], list):
            raise FatalInputError("case missing_tokens must be a list")
        merged["missing_tokens"] = list(dict.fromkeys(
            [str(v) for v in merged["missing_tokens"]] + [str(v) for v in override["missing_tokens"]]
        ))
    if "duplicate_rules" in override:
        if not isinstance(override["duplicate_rules"], dict):
            raise FatalInputError("case duplicate_rules must be an object")
        merged["duplicate_rules"].update(copy.deepcopy(override["duplicate_rules"]))
    validate_rules(merged)
    merged["case_override_applied"] = True
    return merged


def validate_rules(rules: dict[str, Any]) -> None:
    if not isinstance(rules, dict):
        raise FatalInputError("rules.json must be an object")
    for key in ("field_rules", "property_rules", "unit_rules", "missing_tokens", "duplicate_rules"):
        if key not in rules:
            raise FatalInputError(f"rules.json missing {key}")
    ids = set()
    for collection, alias_key in (
        ("field_rules", "aliases"), ("property_rules", "aliases"), ("unit_rules", "aliases")
    ):
        if not isinstance(rules[collection], list):
            raise FatalInputError(f"rules.json {collection} must be a list")
        seen: dict[Any, str] = {}
        for rule in rules[collection]:
            if not isinstance(rule, dict) or not rule.get("id"):
                raise FatalInputError(f"invalid rule in {collection}")
            if rule["id"] in ids:
                raise FatalInputError(f"duplicate rule id {rule['id']}")
            ids.add(rule["id"])
            if not rule.get("canonical"):
                raise FatalInputError(f"rule {rule['id']} has no canonical value")
            for alias in [rule["canonical"]] + list(rule.get(alias_key, [])):
                normalizer = normalize_unit if collection == "unit_rules" else normalize_name
                token = normalizer(alias)
                scoped = (rule.get("dimension", ""), token) if collection == "unit_rules" else token
                if scoped in seen and seen[scoped] != rule["id"]:
                    raise FatalInputError(
                        f"ambiguous alias {alias!r}: {seen[scoped]} versus {rule['id']}"
                    )
                seen[scoped] = rule["id"]
    targets = {normalize_unit(rule["canonical"]): rule for rule in rules["unit_rules"]}
    for rule in rules["unit_rules"]:
        for key in ("scale", "offset"):
            value = Decimal(str(rule[key]))
            if not value.is_finite():
                raise FatalInputError(f"unit rule {rule['id']} has non-finite {key}")
        if not rule.get("dimension") or not rule.get("formula"):
            raise FatalInputError(f"unit rule {rule['id']} needs dimension and formula")
    for rule in rules["property_rules"]:
        if rule.get("value_type", "number") not in ("number", "categorical", "boolean", "text"):
            raise FatalInputError(f"property rule {rule['id']} has unsupported value_type")
        if int(rule.get("decimal_places", 12)) < 0:
            raise FatalInputError(f"property rule {rule['id']} decimal_places must be nonnegative")
        if not isinstance(rule.get("allowed_values", {}), dict):
            raise FatalInputError(f"property rule {rule['id']} allowed_values must be an object")
        if rule.get("value_type", "number") != "number":
            continue
        target = targets.get(normalize_unit(rule.get("target_unit", "")))
        if target is None:
            raise FatalInputError(f"property rule {rule['id']} target_unit is not defined: {rule.get('target_unit')}")
        if target["dimension"] != rule.get("dimension", target["dimension"]):
            raise FatalInputError(f"property rule {rule['id']} target_unit dimension mismatch")
    duplicate = rules["duplicate_rules"]
    for key in ("core_fields", "context_fields", "exact_id", "context_id", "formula_exact", "formula_context"):
        if key not in duplicate:
            raise FatalInputError(f"duplicate_rules missing {key}")


def rule_indexes(rules: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    fields = sorted(rules["field_rules"], key=lambda r: (int(r.get("priority", 9999)), r["id"]))
    field_aliases = {}
    for rule in fields:
        for alias in [rule["canonical"]] + list(rule.get("aliases", [])):
            field_aliases[normalize_name(alias)] = rule
    property_aliases = {}
    for rule in sorted(rules["property_rules"], key=lambda r: (int(r.get("priority", 9999)), r["id"])):
        for alias in [rule["canonical"]] + list(rule.get("aliases", [])):
            property_aliases[normalize_name(alias)] = rule
    unit_aliases: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rule in rules["unit_rules"]:
        for alias in [rule["canonical"]] + list(rule.get("aliases", [])):
            unit_aliases[normalize_unit(alias)].append(rule)
    return field_aliases, property_aliases, unit_aliases


def find_unit(aliases: dict[str, list[dict[str, Any]]], text: str, dimension: str) -> dict[str, Any] | None:
    return next((rule for rule in aliases.get(normalize_unit(text), []) if rule["dimension"] == dimension), None)


def equivalent_units(
    aliases: dict[str, list[dict[str, Any]]], left: str, right: str, dimension: str | None = None
) -> bool:
    if normalize_unit(left) == normalize_unit(right):
        return True
    left_rules = aliases.get(normalize_unit(left), [])
    right_rules = aliases.get(normalize_unit(right), [])
    if dimension is not None:
        left_rules = [rule for rule in left_rules if rule["dimension"] == dimension]
        right_rules = [rule for rule in right_rules if rule["dimension"] == dimension]
    return bool({rule["id"] for rule in left_rules} & {rule["id"] for rule in right_rules})


def add_change(changes: list[dict[str, Any]], **entry: Any) -> None:
    entry = {"change_id": f"C{len(changes) + 1:06d}", **entry}
    changes.append(entry)


def add_review(reviews: list[dict[str, Any]], **entry: Any) -> None:
    entry = {
        "review_id": f"Q{len(reviews) + 1:06d}",
        "status": "unresolved",
        **entry,
    }
    reviews.append(entry)


def source_pointer(record: dict[str, Any], row_id: str | None = None) -> dict[str, Any]:
    return {
        "row_id": row_id,
        "input_index": record["input_index"],
        "source_name": record["source_name"],
        "source_path": record["source_path"],
        "json_path": record.get("json_path"),
        "source_locator": record.get("default_locator"),
    }


def discover_records(
    case: Any, case_path: Path, material_dir: Path | None,
    excluded_dirs: tuple[Path, ...] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    records: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    errors: list[str] = []

    def append(raw: Any, source_name: str, source_path: str, json_path: str | None,
               locator: str | None, columns: list[str] | None = None) -> None:
        field_source = raw
        if columns is not None and isinstance(raw, list):
            field_source = {column: raw[position] if position < len(raw) else None
                            for position, column in enumerate(columns)}
            if len(raw) > len(columns):
                field_source["_extra_cells"] = raw[len(columns):]
        records.append({
            "raw": raw,
            "fields": field_source,
            "input_index": len(records),
            "source_name": source_name,
            "source_path": source_path,
            "json_path": json_path,
            "default_locator": locator,
        })

    groups = discover_json_groups(case)
    for group_path, rows, columns in groups:
        for position, raw in enumerate(rows):
            append(raw, case_path.name, str(case_path.resolve()),
                   f"{group_path}[{position}]", group_path, columns)
    sources.append({
        "kind": "case_json", "path": str(case_path.resolve()),
        "sha256": sha256_file(case_path),
        "row_groups": [{"path": path, "rows": len(rows), "columnar": columns is not None}
                       for path, rows, columns in groups],
    })

    if material_dir is not None and material_dir.exists():
        if not material_dir.is_dir():
            errors.append(f"Material directory is not a directory: {material_dir}")
        else:
            files = sorted(
                (p for p in material_dir.rglob("*")
                 if p.is_file() and p.suffix.casefold() in (".csv", ".txt", ".json")
                 and p.name.casefold() != "case.json"
                 and not any(p.resolve() == d.resolve() or d.resolve() in p.resolve().parents for d in excluded_dirs)),
                key=lambda p: str(p.resolve()),
            )
            for path in files:
                try:
                    if path.suffix.casefold() == ".json":
                        payload = load_json(path)
                        material_groups = discover_json_groups(payload)
                        for group_path, group_rows, columns in material_groups:
                            for position, raw in enumerate(group_rows):
                                append(raw, path.name, str(path.resolve()),
                                       f"{group_path}[{position}]", group_path, columns)
                        sources.append({
                            "kind": "json_material", "path": str(path.resolve()),
                            "sha256": sha256_file(path),
                            "row_groups": [{"path": group_path, "rows": len(group_rows),
                                            "columnar": columns is not None}
                                           for group_path, group_rows, columns in material_groups],
                        })
                        continue
                    delimiter, delimiter_label = delimited_format(path)
                    import io
                    notices = []
                    text, encoding = read_text_auto(path, notices)
                    sources.extend(notices)
                    if delimiter_label == "non_tabular":
                        sources.append({
                            "kind": "non_tabular_text", "path": str(path.resolve()),
                            "encoding": encoding, "sha256": sha256_file(path),
                            "message": "No comma/tab header delimiter; retained as provenance, not parsed as rows.",
                        })
                        continue
                    with io.StringIO(text, newline="") as handle:
                        reader = csv.DictReader(handle, delimiter=delimiter)
                        if reader.fieldnames is None:
                            errors.append(f"Delimited material has no header: {path}")
                            continue
                        if any(name is None or str(name).strip() == "" for name in reader.fieldnames):
                            errors.append(f"Delimited material has an empty column name: {path}")
                            continue
                        if len(set(reader.fieldnames)) != len(reader.fieldnames):
                            errors.append(f"Delimited material has duplicate columns: {path}")
                            continue
                        count = 0
                        for line_number, raw_row in enumerate(reader, start=2):
                            raw = {}
                            for key, value in raw_row.items():
                                clean_key = str(key) if key is not None else "_extra_cells"
                                raw[clean_key] = value
                            if None in raw_row:
                                raw["_extra_cells"] = raw_row[None]
                            append(raw, path.name, str(path.resolve()), None, f"line {line_number}")
                            count += 1
                    sources.append({
                        "kind": "delimited_material", "path": str(path.resolve()),
                        "delimiter": delimiter_label, "rows": count,
                        "encoding": encoding, "sha256": sha256_file(path),
                    })
                except (OSError, UnicodeError, csv.Error, ValueError) as exc:
                    errors.append(f"Cannot read material {path}: {exc}")
                    sources.append({"kind": "unreadable_material", "path": str(path.resolve()), "error": str(exc)})
    return records, sources, errors


def match_field_header(
    raw_key: Any, field_aliases: dict[str, Any], unit_aliases: dict[str, list[dict[str, Any]]]
) -> tuple[dict[str, Any] | None, str | None]:
    direct = field_aliases.get(normalize_name(raw_key))
    if direct is not None:
        return direct, None
    text = unicodedata.normalize("NFKC", str(raw_key)).strip()
    bracket = re.fullmatch(r"(.*?)(?:\s*[\(\[]\s*([^\)\]]+)\s*[\)\]])", text)
    if bracket:
        rule = field_aliases.get(normalize_name(bracket.group(1)))
        unit = bracket.group(2).strip()
        if rule is not None and normalize_unit(unit) in unit_aliases:
            return rule, unit
    for separator in re.finditer(r"[_\s-]+", text):
        rule = field_aliases.get(normalize_name(text[:separator.start()]))
        unit = text[separator.end():].strip()
        if rule is not None and unit and normalize_unit(unit) in unit_aliases:
            return rule, unit
    return None, None


def map_fields(
    raw: Any, field_aliases: dict[str, Any], unit_aliases: dict[str, list[dict[str, Any]]]
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(raw, dict):
        return {}, {"_record": raw}, [], [{"rule": None, "raw_key": None}]
    candidates: dict[str, list[tuple[int, str, Any, dict[str, Any], str | None]]] = defaultdict(list)
    unmapped: dict[str, Any] = {}
    invalid: list[dict[str, Any]] = []
    for raw_key in sorted(raw.keys(), key=lambda k: str(k)):
        rule, default_unit = match_field_header(raw_key, field_aliases, unit_aliases)
        if rule is None:
            unmapped[str(raw_key)] = raw[raw_key]
            continue
        candidates[rule["canonical"]].append(
            (int(rule.get("priority", 9999)), str(raw_key), raw[raw_key], rule, default_unit)
        )
    mapped: dict[str, Any] = {}
    selected: list[dict[str, Any]] = []
    for canonical in sorted(candidates):
        options = sorted(candidates[canonical], key=lambda item: (item[0], item[1]))
        priority, raw_key, value, rule, default_unit = options[0]
        mapped[canonical] = value
        selected.append({"canonical": canonical, "raw_key": raw_key, "value": value,
                         "rule": rule, "default_unit": default_unit})
        for _, other_key, other_value, _, _ in options[1:]:
            if canonical_json(other_value) != canonical_json(value):
                invalid.append({
                    "code": "FIELD_ALIAS_CONFLICT", "field": canonical,
                    "selected_key": raw_key, "other_key": other_key,
                    "selected_value": value, "other_value": other_value,
                })
    return mapped, unmapped, selected, invalid


def process_rows(
    records: list[dict[str, Any]], rules: dict[str, Any], reviews: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    field_aliases, property_aliases, unit_aliases = rule_indexes(rules)
    missing_tokens = {str(token).strip().casefold() for token in rules["missing_tokens"]}
    target_units = {normalize_unit(rule["canonical"]): rule for rule in rules["unit_rules"]}
    rows: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []

    for record in records:
        index = record["input_index"]
        row_id = f"R{index + 1:06d}"
        raw = record["raw"]
        mapped, unmapped, selected, mapping_issues = map_fields(record.get("fields", raw), field_aliases, unit_aliases)
        raw_json = canonical_json(raw)
        pointer = source_pointer(record, row_id)
        for item in selected:
            if normalize_name(item["raw_key"]) != normalize_name(item["canonical"]):
                add_change(
                    changes, row_id=row_id, input_index=index, rule_id=item["rule"]["id"],
                    field=item["canonical"], raw_value={item["raw_key"]: item["value"]},
                    new_value=item["value"], formula="canonical_field = field_alias_map(raw_key); raw_input unchanged",
                    source=pointer,
                )
        for issue in mapping_issues:
            if issue.get("code") == "FIELD_ALIAS_CONFLICT":
                add_review(reviews, row_id=row_id, input_index=index, code=issue["code"],
                           severity="error", field=issue["field"], raw_value=issue,
                           message="Multiple aliases disagree; deterministic priority selection is not scientific conflict resolution.",
                           source=pointer)
            else:
                add_review(reviews, row_id=row_id, input_index=index, code="NON_OBJECT_RECORD",
                           severity="error", field=None, raw_value=raw,
                           message="Record is not an object; original JSON value is retained but no fields are inferred.",
                           source=pointer)
        for key in sorted(unmapped):
            add_review(reviews, row_id=row_id, input_index=index, code="UNMAPPED_FIELD",
                       severity="warning", field=key, raw_value=unmapped[key],
                       message="Field is retained in raw_input and unmapped_fields; no semantic mapping was invented.",
                       source=pointer)

        raw_property = mapped.get("property")
        property_missing = is_missing(raw_property, missing_tokens)
        property_raw = None if property_missing else text_value(raw_property)
        property_rule = None if property_missing else property_aliases.get(normalize_name(raw_property))
        property_name = property_rule["canonical"] if property_rule else property_raw
        if property_rule and normalize_name(property_raw) != normalize_name(property_rule["canonical"]):
            add_change(changes, row_id=row_id, input_index=index, rule_id=property_rule["id"],
                       field="property", raw_value=property_raw, new_value=property_name,
                       formula="canonical_property = property_alias_map(normalize(raw_property))", source=pointer)
        if not property_missing and property_rule is None:
            add_review(reviews, row_id=row_id, input_index=index, code="UNMAPPED_PROPERTY",
                       severity="warning", field="property", raw_value=raw_property,
                       message="Property spelling is preserved; no target unit or allowed range is assumed.", source=pointer)

        raw_value = mapped.get("value")
        value_missing = is_missing(raw_value, missing_tokens)
        missing_fields = []
        if property_missing:
            missing_fields.append("property")
            add_review(reviews, row_id=row_id, input_index=index, code="MISSING_PROPERTY",
                       severity="warning", field="property", raw_value=raw_property,
                       message="Property is missing or is a configured missing token; standardized value is null.", source=pointer)
        if value_missing:
            missing_fields.append("value")
            add_review(reviews, row_id=row_id, input_index=index, code="MISSING_VALUE",
                       severity="warning", field="value", raw_value=raw_value,
                       message="Missing value remains null; no zero, midpoint, or imputation was introduced.", source=pointer)
            add_change(changes, row_id=row_id, input_index=index, rule_id="M-MISSING",
                       field="value", raw_value=raw_value, new_value=None,
                       formula="missing_token(raw_value) => value/value_min/value_max = null", source=pointer)

        raw_unit_field = mapped.get("unit")
        unit_field_missing = is_missing(raw_unit_field, missing_tokens)
        unit_field_text = None if unit_field_missing else text_value(raw_unit_field)
        header_unit_text = next((item["default_unit"] for item in selected
                                 if item["canonical"] == "value" and item.get("default_unit")), None)
        declared_kind = property_rule.get("value_type", "number") if property_rule else None
        parsed = (None if value_missing or (declared_kind is not None and declared_kind != "number")
                  else parse_numeric(raw_value))
        # Unmapped properties retain the high-scoring baseline's numeric path
        # when the literal is unambiguously numeric; other values remain text.
        value_kind = declared_kind or ("number" if parsed and parsed.get("ok") else "text")
        suffix = parsed.get("suffix", "") if parsed and parsed.get("ok") else ""
        chosen_unit_text = suffix or unit_field_text or header_unit_text
        if suffix and unit_field_text:
            target = (target_units.get(normalize_unit(property_rule["target_unit"]))
                      if property_rule else None)
            dimension = target["dimension"] if target else None
            if not equivalent_units(unit_aliases, suffix, unit_field_text, dimension):
                add_review(reviews, row_id=row_id, input_index=index, code="UNIT_CONFLICT",
                           severity="error", field="unit", raw_value={"value_suffix": suffix, "unit_field": unit_field_text},
                           message="Explicit units disagree; conversion is blocked pending review.", source=pointer)
                chosen_unit_text = suffix + " <> " + unit_field_text

        row = {
            "row_id": row_id,
            "input_index": index,
            "input_row_id": text_value(mapped.get("input_row_id")),
            "source_name": record["source_name"],
            "source_path": record["source_path"],
            "source_locator": text_value(mapped.get("source_locator")) or record.get("default_locator"),
            "source_id": text_value(mapped.get("source_id")),
            "source_identity": text_value(mapped.get("source_id")) or record["source_path"],
            "duplicate_locator": (None if text_value(mapped.get("experiment_id")) else
                                  (text_value(mapped.get("source_locator")) or record.get("default_locator"))),
            "entity": text_value(mapped.get("entity")),
            "property_raw": property_raw,
            "property": property_name,
            "value_raw": display_value(raw_value),
            "unit_raw": chosen_unit_text,
            "value": None, "value_exact": None,
            "value_min": None, "value_min_exact": None,
            "value_max": None, "value_max_exact": None,
            "unit": chosen_unit_text,
            "value_text": None, "data_type": value_kind, "qualifier": None,
            "verified": None,
            "mapped_fields": mapped,
            "numeric_status": "missing" if value_missing else "pending",
            "context": text_value(mapped.get("context")),
            "temperature": text_value(mapped.get("temperature")),
            "pressure": text_value(mapped.get("pressure")),
            "method": text_value(mapped.get("method")),
            "experiment_id": text_value(mapped.get("experiment_id")),
            "sample_id": text_value(mapped.get("sample_id")),
            "replicate": text_value(mapped.get("replicate")),
            "note": text_value(mapped.get("note")),
            "missing_fields": missing_fields,
            "anomaly_flags": [],
            "unmapped_fields": unmapped,
            "core_key": None, "context_key": None, "exact_key": None,
            "duplicate_group": None, "duplicate_of": None,
            "duplicate_status": "unique", "duplicate_flags": [],
            "raw_sha256": sha256_bytes(raw_json.encode("utf-8")),
            "raw_input": raw_json,
        }
        verified, verified_error = normalize_boolean_field(mapped.get("verified"))
        row["verified"] = verified
        if verified_error:
            row["anomaly_flags"].append(verified_error)
            add_review(reviews, row_id=row_id, input_index=index, code=verified_error,
                       severity="warning", field="verified", raw_value=mapped.get("verified"),
                       message="Boolean spelling is outside the configured true/false tokens; value is null.",
                       source=pointer)

        if not value_missing and value_kind != "number":
            typed, data_type, type_error = normalize_typed_value(raw_value, property_rule)
            row["data_type"] = data_type
            row["value_text"] = typed
            row["numeric_status"] = "missing_value" if typed is None else "typed_" + data_type
            if type_error:
                row["anomaly_flags"].append(type_error)
                add_review(reviews, row_id=row_id, input_index=index, code=type_error,
                           severity="warning", field="value", raw_value=raw_value,
                           message="Value is outside the declared allowed-value/boolean set; raw value is retained.",
                           source=pointer)
            if typed is not None and (type(typed) is not type(raw_value) or str(typed) != str(raw_value)):
                add_change(changes, row_id=row_id, input_index=index,
                           rule_id=property_rule["id"] if property_rule else "T-TEXT",
                           field="value_text", raw_value=raw_value, new_value=typed,
                           formula="typed_value = configured value_type/allowed_values normalization", source=pointer)
        elif not value_missing:
            assert parsed is not None
            if not parsed.get("ok"):
                row["numeric_status"] = "parse_error"
                row["anomaly_flags"].append("PARSE_ERROR")
                add_review(reviews, row_id=row_id, input_index=index, code="PARSE_ERROR",
                           severity="error", field="value", raw_value=raw_value,
                           message=f"Unsupported numeric syntax: {parsed.get('error')}; raw value is retained.", source=pointer)
            else:
                add_change(changes, row_id=row_id, input_index=index, rule_id="N-NUMBER",
                           field="value", raw_value=raw_value,
                           new_value={"interval": parsed["interval"], "decimal_endpoints": [decimal_text(v) for v in parsed["numbers"]]},
                           formula="Decimal(validated numeric endpoints); ranges retain two endpoints and never create a midpoint",
                            source=pointer)
                row["qualifier"] = parsed.get("qualifier") or None
                if row["qualifier"]:
                    row["anomaly_flags"].append("QUALIFIED_VALUE")
                    add_review(reviews, row_id=row_id, input_index=index, code="QUALIFIED_VALUE",
                               severity="warning", field="value", raw_value=raw_value,
                               message=f"Numeric qualifier {row['qualifier']!r} is retained; it is not an exact point estimate.",
                               source=pointer)
                unit_rule = None
                if chosen_unit_text and property_rule:
                    target_candidate = target_units.get(normalize_unit(property_rule["target_unit"]))
                    unit_rule = find_unit(unit_aliases, chosen_unit_text, target_candidate["dimension"])
                    if unit_rule is None:
                        candidates = unit_aliases.get(normalize_unit(chosen_unit_text), [])
                        unit_rule = candidates[0] if len(candidates) == 1 else None
                elif chosen_unit_text:
                    candidates = unit_aliases.get(normalize_unit(chosen_unit_text), [])
                    unit_rule = candidates[0] if len(candidates) == 1 else None
                conflict = " <> " in (chosen_unit_text or "")
                if conflict:
                    row["numeric_status"] = "unit_conflict"
                    row["anomaly_flags"].append("UNIT_CONFLICT")
                elif chosen_unit_text and unit_rule is None:
                    row["numeric_status"] = "unknown_unit"
                    row["anomaly_flags"].append("UNKNOWN_UNIT")
                    add_review(reviews, row_id=row_id, input_index=index, code="UNKNOWN_UNIT",
                               severity="warning", field="unit", raw_value=chosen_unit_text,
                               message="Unit is not in rules.json; no conversion or numeric target value is asserted.", source=pointer)
                elif property_rule is not None:
                    target_rule = target_units.get(normalize_unit(property_rule["target_unit"]))
                    if not chosen_unit_text:
                        row["numeric_status"] = "missing_unit"
                        row["anomaly_flags"].append("MISSING_UNIT")
                        add_review(reviews, row_id=row_id, input_index=index, code="MISSING_UNIT",
                                   severity="warning", field="unit", raw_value=None,
                                   message="A numeric literal without an explicit unit is not assumed to use the target unit.", source=pointer)
                    elif target_rule is None or unit_rule["dimension"] != target_rule["dimension"]:
                        row["numeric_status"] = "unit_dimension_mismatch"
                        row["anomaly_flags"].append("UNIT_DIMENSION_MISMATCH")
                        add_review(reviews, row_id=row_id, input_index=index, code="UNIT_DIMENSION_MISMATCH",
                                   severity="error", field="unit", raw_value=chosen_unit_text,
                                   message="Unit dimension and property target dimension differ; conversion is blocked.", source=pointer)
                    else:
                        places = int(property_rule.get("decimal_places", 12))
                        scale = Decimal(str(unit_rule["scale"]))
                        offset = Decimal(str(unit_rule["offset"]))
                        components = []
                        converted = []
                        roles = ["value_min", "value_max"] if parsed["interval"] else ["value"]
                        for role, number in zip(roles, parsed["numbers"]):
                            result = quantize_decimal(number * scale + offset, places)
                            converted.append(result)
                            components.append({
                                "role": role, "raw_decimal": decimal_text(number),
                                "result_exact": decimal_text(result),
                            })
                        row["unit"] = property_rule["target_unit"]
                        row["numeric_status"] = "converted_interval" if parsed["interval"] else "converted"
                        if parsed["interval"]:
                            row["value_min_exact"] = decimal_text(converted[0])
                            row["value_max_exact"] = decimal_text(converted[1])
                            row["value_min"] = decimal_number(converted[0])
                            row["value_max"] = decimal_number(converted[1])
                            if converted[0] > converted[1]:
                                row["anomaly_flags"].append("INTERVAL_REVERSED")
                                add_review(reviews, row_id=row_id, input_index=index, code="INTERVAL_REVERSED",
                                           severity="error", field="value", raw_value=raw_value,
                                           message="Endpoints are retained in original order; they are not swapped automatically.", source=pointer)
                        else:
                            row["value_exact"] = decimal_text(converted[0])
                            row["value"] = decimal_number(converted[0])
                        add_change(changes, row_id=row_id, input_index=index, rule_id=unit_rule["id"],
                                   field="value", raw_value={"value": display_value(raw_value), "unit": chosen_unit_text},
                                   new_value={"value_exact": row["value_exact"], "value_min_exact": row["value_min_exact"],
                                              "value_max_exact": row["value_max_exact"], "unit": row["unit"]},
                                   formula=unit_rule["formula"],
                                   conversion={"scale": decimal_text(scale), "offset": decimal_text(offset),
                                               "decimal_places": places, "rounding": "ROUND_HALF_UP",
                                               "components": components}, source=pointer)
                        observed = converted
                        minimum = property_rule.get("valid_min")
                        maximum = property_rule.get("valid_max")
                        out_of_range = ((minimum is not None and any(v < Decimal(str(minimum)) for v in observed)) or
                                        (maximum is not None and any(v > Decimal(str(maximum)) for v in observed)))
                        if out_of_range:
                            row["anomaly_flags"].append("OUT_OF_RANGE")
                            add_review(reviews, row_id=row_id, input_index=index, code="OUT_OF_RANGE",
                                       severity="warning", field="value", raw_value=raw_value,
                                       message=f"Converted endpoint outside configured range [{minimum}, {maximum}]; value retained and flagged.",
                                       source=pointer)
                else:
                    # Unknown properties may be parsed, but their spelling and unit are not semantically rewritten.
                    converted = parsed["numbers"]
                    row["numeric_status"] = "parsed_interval_unmapped_property" if parsed["interval"] else "parsed_unmapped_property"
                    if parsed["interval"]:
                        row["value_min_exact"] = decimal_text(converted[0])
                        row["value_max_exact"] = decimal_text(converted[1])
                        row["value_min"] = decimal_number(converted[0])
                        row["value_max"] = decimal_number(converted[1])
                    else:
                        row["value_exact"] = decimal_text(converted[0])
                        row["value"] = decimal_number(converted[0])
        rows.append(row)

    apply_duplicate_rules(rows, rules["duplicate_rules"], changes, reviews, records)
    return rows, changes


def key_values(row: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    return {field: row.get(field) for field in fields}


def apply_duplicate_rules(
    rows: list[dict[str, Any]], duplicate_rules: dict[str, Any], changes: list[dict[str, Any]],
    reviews: list[dict[str, Any]], records: list[dict[str, Any]]
) -> None:
    core_fields = list(duplicate_rules["core_fields"])
    context_fields = list(duplicate_rules["context_fields"])
    exact_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    core_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        core = key_values(row, core_fields)
        context = key_values(row, context_fields)
        row["core_key"] = sha256_bytes(canonical_json(core).encode("utf-8"))
        row["context_key"] = sha256_bytes(canonical_json(context).encode("utf-8"))
        row["exact_key"] = sha256_bytes(canonical_json({"core": core, "context": context}).encode("utf-8"))
        exact_groups[row["exact_key"]].append(row)
        core_groups[row["core_key"]].append(row)

    for exact_key in sorted(exact_groups):
        group = sorted(exact_groups[exact_key], key=lambda row: row["input_index"])
        if len(group) < 2:
            continue
        representative = group[0]
        for position, row in enumerate(group):
            row["duplicate_group"] = "D" + exact_key[:16]
            row["duplicate_flags"].append("EXACT_DUPLICATE_GROUP")
            if position == 0:
                row["duplicate_status"] = "exact_group_representative"
            else:
                row["duplicate_status"] = "exact_duplicate_candidate"
                row["duplicate_of"] = representative["row_id"]
            pointer = source_pointer(records[row["input_index"]], row["row_id"])
            add_change(changes, row_id=row["row_id"], input_index=row["input_index"],
                       rule_id=duplicate_rules["exact_id"], field="duplicate_status",
                       raw_value=None, new_value={"status": row["duplicate_status"], "duplicate_of": row["duplicate_of"],
                                                  "exact_key": exact_key},
                       formula=duplicate_rules["formula_exact"], source=pointer)
            if position > 0:
                add_review(reviews, row_id=row["row_id"], input_index=row["input_index"],
                           code="EXACT_DUPLICATE_CANDIDATE", severity="info", field="duplicate_status",
                           raw_value={"duplicate_of": representative["row_id"], "exact_key": exact_key},
                           message="Same normalized core and full context. Row is retained; this is a candidate, not a merge.",
                           source=pointer)

    for core_key in sorted(core_groups):
        group = sorted(core_groups[core_key], key=lambda row: row["input_index"])
        contexts = {row["context_key"] for row in group}
        if len(group) < 2 or len(contexts) < 2:
            continue
        for row in group:
            row["duplicate_flags"].append("SAME_CORE_DIFFERENT_CONTEXT")
            if row["duplicate_status"] == "unique":
                row["duplicate_status"] = "same_core_different_context"
            elif "same_core_different_context" not in row["duplicate_status"]:
                row["duplicate_status"] += ";same_core_different_context"
            pointer = source_pointer(records[row["input_index"]], row["row_id"])
            add_change(changes, row_id=row["row_id"], input_index=row["input_index"],
                       rule_id=duplicate_rules["context_id"], field="duplicate_status",
                       raw_value=None, new_value={"status": row["duplicate_status"], "core_key": core_key,
                                                  "context_key": row["context_key"]},
                       formula=duplicate_rules["formula_context"], source=pointer)
            add_review(reviews, row_id=row["row_id"], input_index=row["input_index"],
                       code="SAME_CORE_DIFFERENT_CONTEXT", severity="warning", field="context",
                       raw_value={"core_key": core_key, "context_key": row["context_key"]},
                        message="Same normalized core but different source/condition/method/locator context; rows must remain separate.",
                        source=pointer)

    # A source/context key shared by different normalized values is a review
    # candidate, never an instruction to choose the scientifically correct one.
    by_context: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if (row["numeric_status"] in ("converted", "converted_interval", "typed_categorical")
                and row["entity"]):
            by_context[row["context_key"]].append(row)
    for context_key, group in sorted(by_context.items()):
        cores = {row["core_key"] for row in group}
        if len(group) > 1 and len(cores) > 1:
            for row in group:
                pointer = source_pointer(records[row["input_index"]], row["row_id"])
                add_review(reviews, row_id=row["row_id"], input_index=row["input_index"],
                           code="VALUE_CONFLICT_SAME_CONTEXT", severity="warning", field="value",
                           raw_value={"context_key": context_key, "core_key": row["core_key"]},
                           message="Same source/property/context contains different values; retained for scientific review without adjudication.",
                           source=pointer)

    id_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["input_row_id"]:
            id_groups[(row["source_name"], row["input_row_id"])].append(row)
    for (source_name, input_id), group in sorted(id_groups.items()):
        if len(group) < 2:
            continue
        for row in group:
            pointer = source_pointer(records[row["input_index"]], row["row_id"])
            add_review(reviews, row_id=row["row_id"], input_index=row["input_index"],
                       code="DUPLICATE_INPUT_ROW_ID", severity="warning", field="input_row_id",
                       raw_value={"source_name": source_name, "input_row_id": input_id},
                       message="Input row identity repeats within one source; internal row IDs remain unique and no row is deleted.",
                       source=pointer)


def gate(name: str, passed: bool, details: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "status": "pass" if passed else "fail", "details": details}


def evaluate_row_gates(rows: list[dict[str, Any]], changes: list[dict[str, Any]], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    row_pass = (
        len(rows) == len(records)
        and [row["input_index"] for row in rows] == list(range(len(records)))
        and len({row["row_id"] for row in rows}) == len(rows)
    )
    gates = [gate("row_conservation", row_pass, {
        "input_rows": len(records), "output_rows": len(rows),
        "unique_row_ids": len({row["row_id"] for row in rows}),
        "postcondition": "one output row per discovered input row; no merge or deletion",
    })]
    raw_errors = []
    for row, record in zip(rows, records):
        original = canonical_json(record["raw"])
        if row["raw_input"] != original or row["raw_sha256"] != sha256_bytes(original.encode("utf-8")):
            raw_errors.append(row["row_id"])
    gates.append(gate("raw_immutable", not raw_errors, {
        "checked_rows": len(rows), "errors": raw_errors,
        "postcondition": "canonical_json(raw_input) and raw_sha256 equal the untouched input record",
    }))
    conversion_errors = []
    conversion_count = 0
    for change in changes:
        conversion = change.get("conversion")
        if not conversion:
            continue
        conversion_count += 1
        try:
            scale = Decimal(conversion["scale"])
            offset = Decimal(conversion["offset"])
            places = int(conversion["decimal_places"])
            row = rows[change["input_index"]]
            for component in conversion["components"]:
                expected = quantize_decimal(Decimal(component["raw_decimal"]) * scale + offset, places)
                exact = decimal_text(expected)
                if exact != component["result_exact"] or row[component["role"] + "_exact"] != exact:
                    conversion_errors.append({"change_id": change["change_id"], "component": component["role"]})
                if decimal_text(Decimal(str(row[component["role"]]))) != exact:
                    conversion_errors.append({"change_id": change["change_id"], "component": component["role"] + "_numeric"})
        except (KeyError, ValueError, InvalidOperation, TypeError) as exc:
            conversion_errors.append({"change_id": change.get("change_id"), "error": str(exc)})
    gates.append(gate("conversion_recompute", not conversion_errors, {
        "checked_changes": conversion_count, "errors": conversion_errors,
        "postcondition": "ROUND_HALF_UP(raw * scale + offset, decimal_places) equals every stored endpoint and numeric value",
    }))
    context_errors = []
    exact_contexts: dict[str, set[str]] = defaultdict(set)
    by_id = {row["row_id"]: row for row in rows}
    for row in rows:
        exact_contexts[row["exact_key"]].add(row["context_key"])
        if row["duplicate_of"] is not None:
            target = by_id.get(row["duplicate_of"])
            if target is None or target["exact_key"] != row["exact_key"] or target["context_key"] != row["context_key"]:
                context_errors.append(row["row_id"])
    for exact_key, contexts in exact_contexts.items():
        if len(contexts) != 1:
            context_errors.append({"exact_key": exact_key, "context_count": len(contexts)})
    gates.append(gate("no_cross_context_merge", not context_errors and row_pass, {
        "errors": context_errors,
        "same_core_different_context_rows": sum("SAME_CORE_DIFFERENT_CONTEXT" in row["duplicate_flags"] for row in rows),
        "postcondition": "duplicate_of targets share exact_key and context_key; every exact_key has one context; all rows remain",
    }))
    return gates


def source_coverage(rows: list[dict[str, Any]], sources: list[dict[str, Any]]) -> dict[str, Any]:
    by_file: dict[str, dict[str, Any]] = {}
    for source in sources:
        path = source.get("path")
        if path and source.get("kind") in {"case_json", "json_material", "delimited_material", "unreadable_material"}:
            by_file[path] = {"source_path": path, "kind": source["kind"],
                             "encoding": source.get("encoding", "utf-8"),
                             "sha256": source.get("sha256"), "rows": 0,
                             "converted_rows": 0, "row_ids": [], "source_ids": []}
    for row in rows:
        entry = by_file.setdefault(row["source_path"], {
            "source_path": row["source_path"], "kind": "row_source", "encoding": None,
            "sha256": None, "rows": 0, "converted_rows": 0, "row_ids": [], "source_ids": []})
        entry["rows"] += 1
        entry["row_ids"].append(row["row_id"])
        entry["source_ids"].append(row["source_id"])
        entry["converted_rows"] += row["numeric_status"] in ("converted", "converted_interval")
    entries = [by_file[key] for key in sorted(by_file)]
    return {
        "total_rows": len(rows), "covered_rows": sum(entry["rows"] for entry in entries),
        "files": len(entries), "rows_without_source_id": sum(not row["source_id"] for row in rows),
        "numeric_status_counts": dict(sorted(Counter(row["numeric_status"] for row in rows).items())),
        "data_type_counts": dict(sorted(Counter(row["data_type"] for row in rows).items())),
        "entries": entries,
    }


def evaluate_integrity_gates(
    rows: list[dict[str, Any]], sources: list[dict[str, Any]], rules: dict[str, Any]
) -> list[dict[str, Any]]:
    counts = {key: len(rules[key]) for key in ("field_rules", "property_rules", "unit_rules")}
    rule_gate = gate("rulebook_integrity", True, {
        "rule_counts": counts, "schema_version": rules.get("schema_version"),
        "case_override_applied": rules.get("case_override_applied", False),
        "postcondition": "unique rule IDs/aliases; finite scales/offsets; defined target units; typed allowed values; duplicate keys present",
    })
    errors = []
    for row in rows:
        if not row["source_name"] or not row["source_path"] or not row["raw_sha256"]:
            errors.append({"row_id": row["row_id"], "error": "missing source pointer/hash"})
    for source in sources:
        path = source.get("path")
        expected = source.get("sha256")
        if path and expected and (not Path(path).is_file() or sha256_file(path) != expected):
            errors.append({"source": path, "error": "source file missing or changed after discovery"})
    coverage = source_coverage(rows, sources)
    coverage_gate = gate("source_coverage", not errors and coverage["covered_rows"] == len(rows), {
        "coverage": coverage, "errors": errors,
        "postcondition": "every row has an immutable source pointer; discovered source bytes still match; all rows are covered",
    })
    return [rule_gate, coverage_gate]


def csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return canonical_json(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render_csv(rows: list[dict[str, Any]]) -> str:
    import io
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, extrasaction="raise", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: csv_cell(row.get(column)) for column in CSV_COLUMNS})
    return buffer.getvalue()


def write_core_outputs(output_dir: Path, rows: list[dict[str, Any]], changes: list[dict[str, Any]], reviews: list[dict[str, Any]]) -> None:
    write_text(output_dir / "cleaned_rows.csv", render_csv(rows))
    write_json(output_dir / "cleaned_rows.json", rows)
    write_json(output_dir / "change_records.json", changes)
    write_json(output_dir / "review_queue.json", reviews)


def check_csv_json(output_dir: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    errors = []
    try:
        loaded_json = load_json(output_dir / "cleaned_rows.json")
        if loaded_json != rows:
            errors.append("cleaned_rows.json differs from final rows object")
        with (output_dir / "cleaned_rows.csv").open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != CSV_COLUMNS:
                errors.append("CSV header differs from final schema")
            csv_rows = list(reader)
        if len(csv_rows) != len(rows):
            errors.append({"csv_rows": len(csv_rows), "json_rows": len(rows)})
        for position, (csv_row, row) in enumerate(zip(csv_rows, rows)):
            for column in CSV_COLUMNS:
                expected = csv_cell(row.get(column))
                if csv_row.get(column) != expected:
                    errors.append({"row": position, "column": column, "expected": expected, "actual": csv_row.get(column)})
    except (OSError, ValueError, csv.Error) as exc:
        errors.append(str(exc))
    return gate("csv_json_consistency", not errors, {
        "checked_rows": len(rows), "columns": len(CSV_COLUMNS), "errors": errors,
        "postcondition": "every CSV cell is the deterministic scalar/JSON rendering of the same final row object",
    })


def contract_fields(contract: Any) -> dict[str, dict[str, Any]]:
    fields: dict[str, dict[str, Any]] = {}
    if contract is None:
        return fields
    if isinstance(contract, str):
        stripped = contract.strip()
        if not stripped:
            return fields
        if stripped[0] in "[{":
            try:
                return contract_fields(json.loads(stripped))
            except json.JSONDecodeError:
                pass
        for item in re.split(r"[\n,;]+", stripped):
            name = item.strip().lstrip("-*").strip()
            if name:
                fields[name] = {"type": None}
        return fields
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields[item] = {"type": None}
            elif isinstance(item, dict):
                name = next((item[key] for key in ("name", "field", "key", "path")
                             if isinstance(item.get(key), str)), None)
                if name is not None:
                    fields[name] = item
                elif len(item) == 1:
                    only_name, spec = next(iter(item.items()))
                    fields[str(only_name)] = spec if isinstance(spec, dict) else {"type": spec}
        return fields
    if not isinstance(contract, dict):
        return fields
    required = contract.get("required", [])
    required_names = [str(name) for name in required] if isinstance(required, list) else []
    if isinstance(contract.get("properties"), dict):
        fields = {str(name): spec if isinstance(spec, dict) else {"type": spec}
                  for name, spec in contract["properties"].items()}
        for name in required_names:
            fields.setdefault(name, {})
        return fields
    if "fields" in contract or "required_fields" in contract:
        fields = contract_fields(contract.get("fields", []))
        for name, spec in contract_fields(contract.get("required_fields", [])).items():
            fields.setdefault(name, spec)
        for name in required_names:
            fields.setdefault(name, {})
        return fields
    metadata = {"type", "required", "additionalProperties", "description", "title", "$schema"}
    for name, spec in contract.items():
        if name not in metadata:
            fields[str(name)] = spec if isinstance(spec, dict) else {"type": spec}
    for name in required_names:
        fields.setdefault(name, {})
    return fields


def spec_type(spec: dict[str, Any]) -> str | None:
    value = spec.get("type")
    if isinstance(value, list):
        value = next((item for item in value if item != "null"), None)
    aliases = {"object": "dict", "array": "list", "str": "string", "text": "string"}
    return aliases.get(value, value) if isinstance(value, str) else None


def type_matches(value: Any, wanted: str | None) -> bool:
    if wanted is None:
        return True
    if wanted == "dict":
        return isinstance(value, dict)
    if wanted == "list":
        return isinstance(value, list)
    if wanted == "string":
        return isinstance(value, str)
    if wanted == "boolean":
        return isinstance(value, bool)
    if wanted == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if wanted == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if wanted == "null":
        return value is None
    return True


def known_contract_value(name: str, base: dict[str, Any]) -> tuple[bool, Any]:
    if name in base:
        return True, base[name]
    if name in ("rows", "records", "data", "results", "cleaned_data", "main_rows"):
        return True, base["cleaned_rows"]
    if name in ("answer", "main_result", "result"):
        return True, base["summary"]
    if name in ("gates", "quality_gate_results"):
        return True, base["quality_gates"]
    if name in ("reviews", "unresolved_items", "anomalies"):
        return True, base["review_queue"]
    if name in ("source_files",):
        return True, base["sources"]
    if name in ("output_files",):
        return True, base["artifacts"]
    if name in ("report",):
        return True, base.get("audit_report")
    if name in ("unresolved_fields",):
        return True, base.get("unresolved_contract_fields", [])
    if name in ("source_coverage", "coverage_report"): 
        return True, base.get("source_coverage", {})
    if name in ("renderer_version",):
        return True, base.get("renderer", {}).get("version")
    if name in ("row_count", "record_count", "total_rows"):
        return True, base.get("summary", {}).get("rows", len(base.get("cleaned_rows", [])))
    if name in ("change_count",):
        return True, base.get("summary", {}).get("changes", len(base.get("change_records", [])))
    return False, None


def coerce_contract(value: Any, wanted: str | None, field_name: str) -> Any:
    if value is None or wanted is None:
        return value
    if wanted == "list":
        if isinstance(value, list):
            return value
        if isinstance(value, dict) and "rows" in value and isinstance(value["rows"], list):
            return value["rows"]
        return [value]
    if wanted == "dict":
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {"items": value}
        return {"value": value}
    if wanted == "string":
        if isinstance(value, str):
            return value
        if field_name in ("answer", "main_result", "result", "summary") and isinstance(value, dict):
            return (f"status={value.get('status')}; rows={value.get('rows')}; "
                    f"changes={value.get('changes')}; unresolved={value.get('unresolved')}")
        return canonical_json(value)
    return value


def apply_contract(base: dict[str, Any], fields: dict[str, dict[str, Any]]) -> dict[str, Any]:
    result = dict(base)
    for name, spec in fields.items():
        known, value = known_contract_value(name, base)
        result[name] = coerce_contract(value, spec_type(spec), name) if known else None
    return result


def check_contract(
    result: dict[str, Any], fields: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    errors = []
    expected = set(fields) | {"case_id", "status", "sources", "uncertainty", "change_records", "artifacts"}
    for name in sorted(expected):
        if name not in result:
            errors.append({"field": name, "error": "missing"})
            continue
        wanted = spec_type(fields.get(name, {}))
        value = result[name]
        if not type_matches(value, wanted):
            errors.append({"field": name, "error": f"expected {wanted}",
                           "actual_type": type(value).__name__, "value": value})
        if wanted == "dict" and isinstance(value, dict):
            nested = fields.get(name, {})
            for child in nested.get("required", []) if isinstance(nested.get("required", []), list) else []:
                if child not in value:
                    errors.append({"field": f"{name}.{child}", "error": "missing required nested field"})
    return gate("output_contract_coverage", not errors, {
        "contract_fields": sorted(fields), "required_standard_fields": sorted(
            {"case_id", "status", "sources", "uncertainty", "change_records", "artifacts"}
        ),
        "unknown_null_fields": sorted(name for name in fields if result.get(name) is None),
        "errors": errors,
        "postcondition": "all contract fields exist and satisfy scalar/container types including number/integer/boolean; unknowns are null and unresolved",
    })


def artifact_entries(output_dir: Path) -> list[dict[str, Any]]:
    entries = []
    for name in ALL_ARTIFACTS:
        path = output_dir / name
        if path.is_file():
            entries.append({"name": name, "path": str(path.resolve()), "bytes": path.stat().st_size,
                            "sha256": sha256_file(path)})
    return entries


def markdown_escape(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = canonical_json(value)
    return str(value).replace("|", "\\|").replace("\n", "<br>")


def render_quality_report(result: dict[str, Any]) -> str:
    summary = result["summary"]
    lines = [
        "# Transactional quality report", "",
        f"- case_id: `{markdown_escape(result.get('case_id'))}`",
        f"- status: **{result['status']}**",
        f"- rows: {summary['rows']}; changes: {summary['changes']}; unresolved review items: {summary['unresolved']}",
        f"- notice: {result.get('notice', 'Structured-record rendering only; not an official benchmark answer.')}", "",
        "## Machine-readable postcondition gates", "",
        "| Gate | Status | Checked / errors |", "|---|---|---|",
    ]
    for item in result["quality_gates"]["gates"]:
        details = item["details"]
        checked = details.get("checked_rows", details.get("checked_changes", details.get("input_rows", "see quality_gates.json")))
        errors = details.get("errors", [])
        lines.append(f"| {item['name']} | {item['status']} | checked={checked}; errors={markdown_escape(errors)} |")
    lines.extend([
        "", "Artifact hashes are recorded in result.json for every listed artifact except result.json itself (self-hash is impossible).",
        "The artifact_hash gate also fixes hashes for the four core data artifacts in quality_gates.json.", "",
        "## Cleaned rows (same final row object as CSV/JSON)", "",
        "| row_id | entity | property | raw value | value | min | max | unit | numeric status | duplicate status | anomalies |",
        "|---|---|---|---|---:|---:|---:|---|---|---|---|",
    ])
    for row in result["cleaned_rows"]:
        lines.append("| " + " | ".join(markdown_escape(row.get(column)) for column in [
            "row_id", "entity", "property", "value_raw", "value", "value_min", "value_max",
            "unit", "numeric_status", "duplicate_status", "anomaly_flags",
        ]) + " |")
    lines.extend(["", "## Unresolved review queue", "", "| review_id | row_id | code | field | message |", "|---|---|---|---|---|"])
    for review in result["review_queue"]:
        lines.append("| " + " | ".join(markdown_escape(review.get(column)) for column in [
            "review_id", "row_id", "code", "field", "message"
        ]) + " |")
    lines.extend(["", "## Source and rule coverage", ""])
    coverage = result.get("source_coverage", {})
    lines.append(f"- rows: {coverage.get('total_rows')}; covered: {coverage.get('covered_rows')}; "
                 f"files: {coverage.get('files')}; rows without source_id: {coverage.get('rows_without_source_id')}")
    lines.append(f"- numeric statuses: `{markdown_escape(coverage.get('numeric_status_counts', {}))}`")
    lines.append(f"- data types: `{markdown_escape(coverage.get('data_type_counts', {}))}`")
    for entry in coverage.get("entries", []):
        lines.append(f"- `{markdown_escape(entry['source_path'])}`: rows={entry['rows']}, "
                     f"encoding={entry.get('encoding')}, sha256=`{entry.get('sha256')}`")
    lines.extend(["", "No duplicate candidate is merged or deleted. Unknown units/fields and missing values remain reviewable.", ""])
    return "\n".join(lines)


def summary_for(status: str, rows: list[dict[str, Any]], changes: list[dict[str, Any]], reviews: list[dict[str, Any]]) -> dict[str, Any]:
    codes: dict[str, int] = defaultdict(int)
    for review in reviews:
        codes[review["code"]] += 1
    return {
        "status": status, "rows": len(rows), "changes": len(changes), "unresolved": len(reviews),
        "converted_rows": sum(row["numeric_status"] in ("converted", "converted_interval") for row in rows),
        "exact_duplicate_candidates": sum(row["duplicate_status"].startswith("exact_duplicate_candidate") for row in rows),
        "same_core_different_context_rows": sum("SAME_CORE_DIFFERENT_CONTEXT" in row["duplicate_flags"] for row in rows),
        "review_codes": dict(sorted(codes.items())),
    }


def unresolved_summary(reviews: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"review_id": item["review_id"], "row_id": item.get("row_id"), "code": item["code"],
             "field": item.get("field"), "status": "unresolved"} for item in reviews]


def contract_extras(
    output_dir: Path, status: str, reviews: list[dict[str, Any]],
    unknown_contract: list[str], input_fingerprint: str | None,
) -> dict[str, Any]:
    return {
        "cleaned_csv": str((output_dir / "cleaned_rows.csv").resolve()),
        "cleaned_json": str((output_dir / "cleaned_rows.json").resolve()),
        "audit_report": str((output_dir / "quality_report.md").resolve()),
        "anomalies": reviews,
        "errors": [item for item in reviews if item.get("severity") == "error"],
        "partial": status != "success",
        "success": status == "success",
        "unresolved_contract_fields": list(unknown_contract),
        "input_fingerprint": input_fingerprint,
    }


def emergency_outputs(output_dir: Path, case_id: Any, message: str, contract: Any = None) -> int:
    """Write a complete, honest partial envelope before any real processing."""
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, Any]] = []
        changes: list[dict[str, Any]] = []
        reviews = [{"review_id": "Q000001", "status": "unresolved", "row_id": None, "input_index": None,
                    "code": "INCOMPLETE_RUN", "severity": "error", "field": None, "raw_value": None,
                    "message": message, "source": None}]
        write_core_outputs(output_dir, rows, changes, reviews)
        gates = [gate(name, False, {"errors": [message], "postcondition": "not satisfied by this partial run"})
                 for name in REQUIRED_GATES]
        quality = {"schema_version": "1.0", "status": "fail", "gates": gates}
        write_json(output_dir / "quality_gates.json", quality)
        base = {
            "case_id": case_id, "status": "partial", "cleaned_rows": rows, "summary": summary_for("partial", rows, changes, reviews),
            "sources": [], "uncertainty": unresolved_summary(reviews), "unresolved": unresolved_summary(reviews),
            "change_records": changes, "review_queue": reviews, "quality_gates": quality, "artifacts": [],
            "source_coverage": source_coverage(rows, []),
            **contract_extras(output_dir, "partial", reviews, [], None),
            "renderer": {"name": "standardized-renderer", "version": VERSION},
            "notice": "Honest partial: processing did not complete.",
        }
        fields = contract_fields(contract)
        unknown_emergency = []
        for name in fields:
            if known_contract_value(name, base)[0] is False:
                unknown_emergency.append(name)
                base["unresolved"].append({"field": name, "code": "UNRESOLVED_OUTPUT_CONTRACT", "status": "unresolved"})
        base["unresolved_contract_fields"] = unknown_emergency
        result = apply_contract(base, fields)
        write_text(output_dir / "quality_report.md", render_quality_report(result))
        result["artifacts"] = artifact_entries(output_dir)
        if "artifacts" in fields:
            result["artifacts"] = coerce_contract(result["artifacts"], spec_type(fields["artifacts"]), "artifacts")
        write_json(output_dir / "result.json", result)
        return 0
    except Exception as exc:
        print(f"standardized-renderer: unable to write emergency partial outputs: {exc}", file=sys.stderr)
        return 1


def run(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    case_path = Path(args.case).resolve()
    task_path = Path(args.task).resolve()
    rules_path = Path(args.rules).resolve()
    material_dir = Path(args.material_dir).resolve() if args.material_dir else case_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    emergency_outputs(output_dir, None, "Renderer started; final postconditions have not yet run.")

    try:
        case = load_json(case_path)
        if not isinstance(case, (dict, list)):
            raise FatalInputError("case.json must be an object, an array of rows, or contain nested rows/records")
        case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
        if case_id is not None:
            case_id = str(case_id)
        contract = case.get("output_contract") if isinstance(case, dict) else None
        emergency_outputs(output_dir, case_id, "Case loaded; cleaning and gates are still incomplete.", contract)
        rules = merge_case_rules(case, load_rules(rules_path))
        reviews: list[dict[str, Any]] = []
        processing_errors: list[str] = []
        if case_id is None:
            processing_errors.append("case_id is missing")
            add_review(reviews, row_id=None, input_index=None, code="CASE_ID_MISSING", severity="error",
                       field="case_id", raw_value=None,
                       message="case_id is unknown; result.case_id is null and this item remains unresolved.", source=None)
        if not task_path.is_file():
            processing_errors.append(f"Task file not found: {task_path}")
        records, sources, discovery_errors = discover_records(case, case_path, material_dir, (output_dir, work_dir))
        processing_errors.extend(discovery_errors)
        for error in processing_errors:
            add_review(reviews, row_id=None, input_index=None, code="INPUT_DISCOVERY_ERROR", severity="error",
                       field=None, raw_value=None, message=error, source=None)
        for notice in [s for s in sources if s.get("kind") == "encoding_recovery"]:
            add_review(reviews, row_id=None, input_index=None, code="ENCODING_RECOVERED",
                       severity="warning", field=None, raw_value=notice,
                       message=notice["message"] + " Decoded text is retained; please confirm the source encoding.",
                       source=notice)
        if not records:
            processing_errors.append("No input rows discovered")
            add_review(reviews, row_id=None, input_index=None, code="NO_INPUT_ROWS", severity="error",
                       field=None, raw_value=None, message="No rows/records or readable CSV/tab-delimited TXT rows were discovered.", source=None)
        rows, changes = process_rows(records, rules, reviews)

        if isinstance(case, dict) and isinstance(case.get("sources"), list):
            for declared in case["sources"]:
                sources.insert(0, {"kind": "case_declared_source", "value": declared})
        for row in rows:
            sources.append({"kind": "row_pointer", "row_id": row["row_id"], "source_id": row["source_id"],
                            "source_name": row["source_name"], "source_path": row["source_path"],
                            "source_locator": row["source_locator"], "raw_sha256": row["raw_sha256"]})
        sources.append({"kind": "rules", "path": str(rules_path), "sha256": sha256_file(rules_path)})
        if rules.get("case_override_applied"):
            sources.append({"kind": "case_rules", "json_path": "$.rules", "sha256": sha256_file(case_path),
                            "message": "Explicit case rules merged by stable rule ID; no scientific adjudication is implied."})
        if task_path.is_file():
            sources.append({"kind": "task", "path": str(task_path), "sha256": sha256_file(task_path)})

        fields = contract_fields(contract)
        unknown_contract = []
        base_probe = {"case_id": case_id, "status": "partial", "cleaned_rows": rows, "summary": {},
                      "sources": sources, "uncertainty": [], "unresolved": [], "change_records": changes,
                      "review_queue": reviews, "quality_gates": {}, "artifacts": [],
                      **contract_extras(output_dir, "partial", reviews, [], sha256_file(case_path))}
        for name in fields:
            if not known_contract_value(name, base_probe)[0]:
                unknown_contract.append(name)
                add_review(reviews, row_id=None, input_index=None, code="UNRESOLVED_OUTPUT_CONTRACT",
                           severity="error", field=name, raw_value=fields[name],
                           message=f"Unknown output_contract field {name!r}; emitted as null and left unresolved.", source=None)

        gates = evaluate_row_gates(rows, changes, records)
        coverage = source_coverage(rows, sources)
        write_core_outputs(output_dir, rows, changes, reviews)
        gates.append(check_csv_json(output_dir, rows))
        provisional_quality = {"schema_version": "1.0", "status": "fail", "gates": gates}
        provisional_base = {
            "case_id": case_id, "status": "partial", "cleaned_rows": rows,
            "summary": summary_for("partial", rows, changes, reviews), "sources": sources,
            "uncertainty": unresolved_summary(reviews), "unresolved": unresolved_summary(reviews),
            "change_records": changes, "review_queue": reviews, "quality_gates": provisional_quality,
            "source_coverage": coverage,
            **contract_extras(output_dir, "partial", reviews, unknown_contract, sha256_file(case_path)),
            "artifacts": [], "renderer": {"name": "standardized-renderer", "version": VERSION},
            "notice": case.get("notice", "Structured extraction records only; no upstream PDF evidence extraction.") if isinstance(case, dict)
                      else "Structured extraction records only; no upstream PDF evidence extraction.",
        }
        provisional_result = apply_contract(provisional_base, fields)
        gates.append(check_contract(provisional_result, fields))
        gates.extend(evaluate_integrity_gates(rows, sources, rules))
        expected_core_bytes = {
            "cleaned_rows.csv": render_csv(rows).encode("utf-8"),
            "cleaned_rows.json": pretty_json(rows).encode("utf-8"),
            "change_records.json": pretty_json(changes).encode("utf-8"),
            "review_queue.json": pretty_json(reviews).encode("utf-8"),
        }
        core_hashes = {name: sha256_file(output_dir / name) for name in CORE_ARTIFACTS}
        hash_errors = []
        for name, expected_bytes in expected_core_bytes.items():
            expected = sha256_bytes(expected_bytes)
            actual = sha256_file(output_dir / name)
            if actual != expected:
                hash_errors.append({"name": name, "expected": expected, "actual": actual})
        gates.append(gate("artifact_hash", not hash_errors and len(core_hashes) == len(CORE_ARTIFACTS), {
            "algorithm": "sha256", "core_manifest": core_hashes, "errors": hash_errors,
            "postcondition": "core files equal independently serialized final objects and their SHA-256; final result.json lists hashes for all six non-self artifacts; result.json self-hash excluded",
        }))
        if [item["name"] for item in gates] != REQUIRED_GATES:
            raise RuntimeError("Internal gate ordering error")
        gates_pass = all(item["status"] == "pass" for item in gates)
        status = "success" if gates_pass and not processing_errors and not unknown_contract else "partial"
        quality = {"schema_version": "1.0", "status": "pass" if gates_pass else "fail", "gates": gates}
        write_json(output_dir / "quality_gates.json", quality)
        base = {
            "case_id": case_id, "status": status, "cleaned_rows": rows,
            "summary": summary_for(status, rows, changes, reviews), "sources": sources,
            "uncertainty": unresolved_summary(reviews), "unresolved": unresolved_summary(reviews),
            "change_records": changes, "review_queue": reviews, "quality_gates": quality,
            "source_coverage": coverage,
            **contract_extras(output_dir, status, reviews, unknown_contract, sha256_file(case_path)),
            "artifacts": [], "renderer": {"name": "standardized-renderer", "version": VERSION},
            "notice": provisional_base["notice"],
        }
        result = apply_contract(base, fields)
        write_text(output_dir / "quality_report.md", render_quality_report(result))
        result["artifacts"] = artifact_entries(output_dir)
        if "artifacts" in fields:
            result["artifacts"] = coerce_contract(result["artifacts"], spec_type(fields["artifacts"]), "artifacts")
        write_json(output_dir / "result.json", result)
        print(canonical_json({"case_id": case_id, "status": status, "rows": len(rows),
                              "gates": quality["status"], "output": str(output_dir),
                              "unresolved": len(reviews)}))
        return 0 if status == "success" else 2
    except Exception as exc:
        case_id = None
        contract = None
        try:
            if case_path.is_file():
                loaded = load_json(case_path)
                if isinstance(loaded, dict):
                    case_id = loaded.get("case_id", loaded.get("id"))
                    contract = loaded.get("output_contract")
        except Exception:
            pass
        emergency_outputs(output_dir, case_id, f"Fatal processing error: {type(exc).__name__}: {exc}", contract)
        print(f"standardized-renderer: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    default_rules = Path(__file__).resolve().parent.parent / "references" / "rules.json"
    parser = argparse.ArgumentParser(description="Deterministically clean structured rows and render contract-bound artifacts.")
    parser.add_argument("--case", default="/input/case.json", help="Input case JSON (default: /input/case.json)")
    parser.add_argument("--task", default="/input/task.md", help="Task Markdown used as a source locator (default: /input/task.md)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory (default: /app/work)")
    parser.add_argument("--output-dir", default="/app/output", help="Final artifact directory (default: /app/output)")
    parser.add_argument("--material-dir", default=None, help="CSV/tab-delimited TXT discovery root (default: case.json parent)")
    parser.add_argument("--rules", default=str(default_rules), help="Independent rules.json path")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
