#!/usr/bin/env python3
"""Independent assertion matrix for reconcile_qc.py.

No function is imported from the executor.  The auditor reconstructs expectations
from the original table and workorder, then reads the emitted CSVs.  A PASS is an
artifact consistency result, not a claim of scientific truth.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

NUM = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
CONTROL = {"type", "properties", "required", "items", "additionalProperties", "$schema"}


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def contract_names(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), (dict, list)):
            return contract_names(contract["properties"])
        if "fields" in contract:
            return contract_names(contract["fields"])
        if contract.get("type") == "object" and ("required" in contract or "additionalProperties" in contract):
            return []
        return [str(k) for k in contract if k not in CONTROL]
    if isinstance(contract, list):
        return [x if isinstance(x, str) else str(x.get("name", x.get("field", x.get("key", x.get("id"))))) for x in contract if isinstance(x, str) or isinstance(x, dict) and x.get("name", x.get("field", x.get("key", x.get("id"))))]
    return []


def normalize(value, actions):
    for action in actions:
        if action in ("trim", "strip"):
            value = value.strip()
        elif action == "nfkc":
            value = unicodedata.normalize("NFKC", value)
        elif action == "casefold":
            value = value.casefold()
        elif action == "collapse_space":
            value = " ".join(value.split())
    return value


def parse_number(token, op):
    value = token.strip() if op.get("strip", True) else token
    if op.get("decimal_comma"):
        value = value.replace(",", ".")
    for separator in op.get("thousands", []):
        if separator in value:
            if separator == "," and not re.match(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d*)?(?:[eE][+-]?\d+)?$", value):
                raise ValueError("bad thousands grouping")
            value = value.replace(separator, "")
    if not NUM.fullmatch(value):
        raise ValueError("bad numeric token")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("nonfinite")
    return result


def components(token):
    if "±" in token or "+/-" in token:
        a = re.split(r"\s*(?:±|\+/-)\s*", token.strip(), maxsplit=1)
        return {"center": a[0], "pm": a[1]}
    for sep in ("..", "–", "—"):
        if sep in token:
            a = token.split(sep, 1)
            return {"low": a[0], "high": a[1]}
    return {"center": token}


def raw_table(path, rules):
    raw = Path(path).read_bytes()
    encoding = rules.get("encoding", "auto")
    if encoding == "auto":
        if raw.startswith(b"\xef\xbb\xbf"):
            encoding = "utf-8-sig"
        elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            encoding = "utf-16"
        else:
            even = raw[0::2].count(0) / max(1, len(raw[0::2]))
            odd = raw[1::2].count(0) / max(1, len(raw[1::2]))
            encoding = "utf-16-le" if even < odd and odd > .2 else "utf-16-be" if odd < even and even > .2 else "utf-8"
    text = raw.decode(encoding, "strict").lstrip("\ufeff")
    if "\x00" in text or "\ufffd" in text:
        raise ValueError("decode audit")
    delimiter = rules.get("delimiter")
    if not delimiter:
        delimiter = csv.Sniffer().sniff(text, delimiters=",\t;|").delimiter
    rows = [x for x in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if x and any(v != "" for v in x)]
    return rows[0], rows[1:]


def decimal_equal(a, b):
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except (InvalidOperation, ValueError):
        return str(a) == str(b)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--case", required=True)
    p.add_argument("--table", required=True)
    p.add_argument("--rules", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    out = Path(args.output)
    assertions = []
    def assertion(name, ok, expected, observed, evidence=""):
        assertions.append({"assertion": name, "pass": bool(ok), "expected": expected, "observed": observed, "evidence": evidence})
    try:
        case = load_json(args.case)
        rules = load_json(args.rules)
        result = load_json(out / "result.json")
        quality = load_json(out / "quality.json")
        headers, body = raw_table(args.table, rules)
        source = {str(i): dict(zip(headers, values)) for i, values in enumerate(body, 2)}
        candidate = load_csv(out / "candidate.csv")
        excluded = load_csv(out / "excluded_exact_duplicates.csv")
        quarantine = load_csv(out / "quarantine.csv")
        emitted = candidate + excluded
        emitted_by_row = {r["__source_row"]: r for r in emitted}
        reviews = load_json(out / "review_queue.json")
        assertion("case_id", result.get("case_id") == case.get("case_id", case.get("id")), case.get("case_id", case.get("id")), result.get("case_id"))
        required = contract_names(case.get("output_contract", {}))
        assertion("contract_field_coverage", all(x in result for x in required), required, [x for x in required if x not in result])
        assertion("row_conservation", len(emitted) == len(body) == quality.get("input_rows"), len(body), {"emitted": len(emitted), "quality": quality.get("input_rows")})
        assertion("quarantine_subset", {r["__source_row"] for r in quarantine} <= {r["__source_row"] for r in candidate}, "subset of candidate", len(quarantine))
        raw_ok = all(row.get(col) == source[row["__source_row"]].get(col) for row in emitted for col in headers)
        assertion("raw_columns_unchanged", raw_ok, "all original columns verbatim", raw_ok)
        operations = rules.get("operations", [])
        covered = []
        for op in operations:
            action = op.get("action")
            column = op.get("column")
            if action == "deduplicate":
                continue
            covered.append(op.get("id"))
            if action == "normalize_text":
                expected = {i: normalize(row[column], op.get("using", ["trim"])) for i, row in source.items()}
                observed = {i: emitted_by_row.get(i, {}).get("qc__" + column + "__normalized") for i in expected}
                assertion("normalize:" + op["id"], expected == observed, expected, observed)
            elif action == "classify_missing":
                expected = {}
                for i, row in source.items():
                    token = row[column].strip() if op.get("strip", True) else row[column]
                    reason = op.get("tokens", {}).get(token)
                    if reason is None and token == "" and op.get("blank", False):
                        reason = "blank"
                    expected[i] = reason or ""
                observed = {i: emitted_by_row.get(i, {}).get("qc__" + column + "__missing_reason", "") for i in expected}
                assertion("missing:" + op["id"], expected == observed, expected, observed, "exact per-column token map; zero is not implicitly missing")
                zero_rows = [i for i, row in source.items() if row[column].strip() in {"0", "0.0"} and expected[i]]
                assertion("zero_not_sentinel:" + op["id"], not zero_rows, [], zero_rows)
            elif action == "convert_units":
                expected_values = {}
                expected_pm = {}
                expected_low = {}
                expected_high = {}
                expected_reviews = []
                for i, row in source.items():
                    target_row = emitted_by_row.get(i, {})
                    if target_row.get("qc__" + column + "__missing_reason"):
                        continue
                    token = row[column].strip()
                    lod = op.get("lod_prefix", "<")
                    is_lod = bool(lod and token.startswith(lod))
                    if is_lod:
                        token = token[len(lod):].strip()
                    unit = row.get(op.get("unit_column", ""), op.get("unit", op.get("target_unit", "")))
                    if unit in op.get("unit_missing_tokens", []):
                        expected_reviews.append(i)
                        continue
                    try:
                        parsed = {k: parse_number(v, op) for k, v in components(token).items()}
                        target = op.get("target_unit", unit)
                        rule = {"scale": "1", "offset": "0"} if unit == target else op.get("conversions", {}).get(unit)
                        if rule is None:
                            expected_reviews.append(i)
                            continue
                        if isinstance(rule, str):
                            rule = {"scale": rule}
                        scale = Decimal(str(rule.get("scale", "1")))
                        offset = Decimal(str(rule.get("offset", "0")))
                        converted = {}
                        for part, value in parsed.items():
                            absolute = part in {"center", "low", "high"} and op.get("quantity_kind") not in {"interval", "pm"}
                            converted[part] = value * scale + offset if absolute else value * scale
                        expected_values[i] = "" if is_lod or "center" not in converted else str(converted["center"])
                        if "pm" in converted: expected_pm[i] = str(converted["pm"])
                        if "low" in converted:
                            expected_low[i] = str(converted["low"])
                            expected_high[i] = str(converted["high"])
                    except (ValueError, InvalidOperation):
                        expected_reviews.append(i)
                bad = []
                for i, expected in expected_values.items():
                    got = emitted_by_row.get(i, {}).get("qc__" + column + "__value", "")
                    if (expected == "" and got != "") or (expected != "" and not decimal_equal(got, expected)):
                        bad.append({"row": i, "expected": expected, "got": got})
                assertion("unit_value:" + op["id"], not bad, expected_values, bad)
                bad_pm = [i for i, value in expected_pm.items() if not decimal_equal(emitted_by_row[i].get("qc__" + column + "__pm", ""), value)]
                assertion("pm_scale_only:" + op["id"], not bad_pm, expected_pm, bad_pm, "offset is never applied to ± component")
                bad_interval = [i for i in expected_low if not decimal_equal(emitted_by_row[i].get("qc__" + column + "__low", ""), expected_low[i]) or not decimal_equal(emitted_by_row[i].get("qc__" + column + "__high", ""), expected_high[i])]
                assertion("interval_endpoints:" + op["id"], not bad_interval, expected_low, bad_interval)
                actual_reviews = {str(x.get("source_row")) for x in reviews if x.get("operation") == op["id"]}
                assertion("unit_failures_visible:" + op["id"], set(expected_reviews) <= actual_reviews, sorted(expected_reviews), sorted(actual_reviews))
            elif action == "flag_range":
                bad = []
                for i, row in emitted_by_row.items():
                    value = row.get("qc__" + column + "__value", "")
                    expected = []
                    if value:
                        number = Decimal(value)
                        if "min" in op and number < Decimal(str(op["min"])): expected.append("below_min")
                        if "max" in op and number > Decimal(str(op["max"])): expected.append("above_max")
                    if row.get("qc__" + column + "__flags", "") != ";".join(expected):
                        bad.append(i)
                assertion("qc_flags:" + op["id"], not bad, "bounds applied to converted values", bad)
        duplicate = next((x for x in operations if x.get("action") == "deduplicate"), None)
        if duplicate:
            covered.append(duplicate["id"])
            keys = duplicate.get("key", [])
            compare = duplicate.get("compare", headers)
            groups = defaultdict(list)
            for i, row in source.items():
                key = json.dumps([normalize(row[k], duplicate.get("normalize", ["trim", "nfkc", "casefold"])) for k in keys], ensure_ascii=False, separators=(",", ":"))
                groups[key].append(i)
            expected_status = {}
            expected_groups = {}
            expected_archive = set()
            expected_conflicts = set()
            for key, members in groups.items():
                group_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
                fingerprints = {i: json.dumps([source[i].get(c, "") for c in compare], ensure_ascii=False, separators=(",", ":")) for i in members}
                conflict = len(set(fingerprints.values())) > 1
                for index, i in enumerate(members):
                    expected_groups[i] = group_id
                    if conflict:
                        expected_status[i] = "conflict_retained"
                        expected_conflicts.add(i)
                    elif len(members) > 1 and index:
                        expected_status[i] = "exact_archived"
                        expected_archive.add(i)
                    elif len(members) > 1:
                        expected_status[i] = "exact_kept"
                    else:
                        expected_status[i] = "unique"
            assertion("duplicate_group_order_invariant", all(emitted_by_row.get(i, {}).get("__duplicate_group") == group for i, group in expected_groups.items()), expected_groups, {i: emitted_by_row.get(i, {}).get("__duplicate_group") for i in expected_groups})
            assertion("duplicate_membership", {r["__source_row"] for r in excluded} == expected_archive and {r["__source_row"] for r in quarantine} == expected_conflicts, {"archive": sorted(expected_archive), "conflicts": sorted(expected_conflicts)}, {"archive": [r["__source_row"] for r in excluded], "conflicts": [r["__source_row"] for r in quarantine]})
            assertion("duplicate_status", all(emitted_by_row.get(i, {}).get("__duplicate_status") == status for i, status in expected_status.items()), expected_status, {i: emitted_by_row.get(i, {}).get("__duplicate_status") for i in expected_status})
        assertion("operation_coverage", len(covered) == len(operations), len(operations), covered)
        assertion("quality_review_count", quality.get("review_count") == len(reviews), len(reviews), quality.get("review_count"))
        assertion("quality_row_counts", quality.get("candidate_rows") == len(candidate) and quality.get("excluded_exact_duplicate_rows") == len(excluded), {"candidate": len(candidate), "excluded": len(excluded)}, quality)
        for column, expected in quality.get("missing_by_field", {}).items():
            observed = sum(bool(r.get("qc__" + column + "__missing_reason")) for r in emitted)
            assertion("quality_missing:" + column, observed == expected, expected, observed)
        for column, expected in quality.get("qc_flags_by_field", {}).items():
            observed = sum(bool(r.get("qc__" + column + "__flags")) for r in emitted)
            assertion("quality_qc:" + column, observed == expected, expected, observed)
        hashes = result.get("artifacts", {})
        bad_hashes = [name for name, expected in hashes.items() if not (out / name).is_file() or hashlib.sha256((out / name).read_bytes()).hexdigest() != expected]
        assertion("artifact_hashes", not bad_hashes, "all listed artifact hashes match", bad_hashes)
        assertion("status_not_overclaimed", result.get("status") in {"success", "partial", "failed"} and not (result.get("status") == "success" and reviews), "partial/failed when review exists", result.get("status"))
    except Exception as exc:
        assertion("auditor_execution", False, "complete independent audit", str(exc))
    verdict = {"all_pass": all(x["pass"] for x in assertions), "assertion_count": len(assertions), "assertions": assertions, "scope": "Internal artifact and workorder consistency; not external scientific validity."}
    (out / "audit_verdict.json").write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        result_path = out / "result.json"
        result = load_json(result_path)
        result["audit_verdict"] = "audit_verdict.json"
        result["verification_status"] = "passed" if verdict["all_pass"] else "failed"
        if not verdict["all_pass"]:
            result["status"] = "failed"
            result.setdefault("errors", []).append("independent assertion matrix failed")
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
    print(json.dumps({"all_pass": verdict["all_pass"], "assertions": len(assertions)}, ensure_ascii=False))
    return 0 if verdict["all_pass"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
