#!/usr/bin/env python3
"""Deterministic, descriptive signal auditing using only Python's stdlib."""

import argparse
import csv
import hashlib
import itertools
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median


STATUS_VALUES = {"success", "partial", "unable_to_determine"}
FEATURES = (
    "peak_y",
    "peak_x",
    "trapezoid_area",
    "start_end_change",
    "ols_slope",
    "ols_r2",
)


class AuditError(Exception):
    pass


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def read_json(path):
    try:
        return json.loads(read_text(path))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AuditError("Cannot read JSON %s: %s" % (path, exc)) from exc


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    target.write_text(text, encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def is_blank(value):
    return value is None or value == "" or value == [] or value == {}


def finite_number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def source_entry(path, role):
    return {
        "source": str(path),
        "alias": Path(path).name,
        "role": role,
        "sha256": sha256(path),
    }


def entry_name(entry):
    if isinstance(entry, str) and entry.strip():
        return entry.strip()
    if isinstance(entry, dict):
        for key in ("name", "field", "key", "id"):
            value = entry.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        if len(entry) == 1:
            key = next(iter(entry))
            if isinstance(key, str) and key.strip():
                return key.strip()
    return None


def parse_contract(raw):
    """Return (ordered field names, parse error); raw is never modified."""
    names = []
    errors = []

    def add_entries(container):
        if isinstance(container, dict):
            for key in container:
                if isinstance(key, str) and key.strip():
                    names.append(key.strip())
                else:
                    errors.append("A contract field dictionary has a blank key.")
        elif isinstance(container, list):
            for entry in container:
                name = entry_name(entry)
                if name:
                    names.append(name)
                else:
                    errors.append("A contract field entry has no recognizable name.")
        else:
            errors.append("Contract fields/required must be a list or field dictionary.")

    if isinstance(raw, list):
        add_entries(raw)
    elif isinstance(raw, dict):
        if "fields" in raw:
            add_entries(raw["fields"])
        elif "required" in raw:
            add_entries(raw["required"])
        elif raw:
            add_entries(raw)
        else:
            errors.append("The output contract is an empty object.")
    else:
        errors.append("Output contract is not a supported list or object.")

    ordered = list(dict.fromkeys(names))
    if not ordered and not errors:
        errors.append("No contract fields were found.")
    if errors:
        return ordered, "; ".join(errors)
    return ordered, None


def base_result(case, case_path, task_path):
    raw_contract = case.get("output_contract")
    names, contract_error = parse_contract(raw_contract)
    result = {
        "case_id": case.get("case_id"),
        "status": "partial",
        "output_contract": raw_contract,
        "contract_field_names": names,
        "contract_parse_error": contract_error,
        "analysis": None,
        "conclusions": [],
        "trends": [],
        "anomalies": [],
        "cause_candidates": [],
        "recheck_steps": [],
        "next_experiments": [],
        "experimental_plan": [],
        "evidence_and_risks": {},
        "confirmations": {"items": [], "note": "No expert confirmation is inferred or granted."},
        "sources": [source_entry(case_path, "case"), source_entry(task_path, "task")],
        "uncertainty": ["Analysis and agent-reviewed conclusions are not yet complete."],
        "change_records": [
            {"action": "init", "status": "partial", "details": "Initialized an honest partial draft."}
        ],
        "limitations": ["This is an initialized draft, not a completed case result."],
        "validation_errors": [],
    }
    for name in names:
        if name not in result:
            result[name] = None
    return result


def load_draft(output_path, case, case_path, task_path):
    if Path(output_path).exists():
        draft = read_json(output_path)
        if not isinstance(draft, dict):
            raise AuditError("Existing result JSON must be an object.")
        # Contract identity and parsed names always come from the original case.
        draft["case_id"] = case.get("case_id")
        draft["output_contract"] = case.get("output_contract")
        names, contract_error = parse_contract(case.get("output_contract"))
        draft["contract_field_names"] = names
        draft["contract_parse_error"] = contract_error
        for name in names:
            if name not in draft:
                draft[name] = None
        return draft
    return base_result(case, case_path, task_path)


def append_change(result, action, status, details):
    result.setdefault("change_records", []).append(
        {"action": action, "status": status, "details": details}
    )


def merge_sources(result, additions):
    existing = result.setdefault("sources", [])
    seen = {json.dumps(item, ensure_ascii=False, sort_keys=True) for item in existing}
    for item in additions:
        marker = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if marker not in seen:
            existing.append(item)
            seen.add(marker)


def read_observations(path):
    records = []
    qc = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        missing_columns = [name for name in ("series_id", "x", "y") if name not in fields]
        if missing_columns:
            raise AuditError("Observations CSV lacks required columns: %s" % ", ".join(missing_columns))
        for row_number, row in enumerate(reader, start=2):
            series_id = (row.get("series_id") or "").strip()
            if not series_id:
                qc.append({"code": "missing_series_id", "row": row_number, "source": str(path)})
                continue
            raw_x = row.get("x")
            raw_y = row.get("y")
            x = finite_number(raw_x)
            y = finite_number(raw_y)
            if x is None:
                qc.append({
                    "code": "missing_or_invalid_x" if not (raw_x or "").strip() else "invalid_x",
                    "row": row_number,
                    "series_id": series_id,
                    "observed": raw_x,
                    "source": str(path),
                })
            if y is None:
                qc.append({
                    "code": "missing_y" if not (raw_y or "").strip() else "invalid_y",
                    "row": row_number,
                    "series_id": series_id,
                    "observed": raw_y,
                    "source": str(path),
                })
            records.append({
                "row": row_number,
                "series_id": series_id,
                "x": x,
                "y": y,
                "group_id": (row.get("group_id") or "").strip() or None,
                "batch": (row.get("batch") or "").strip() or None,
                "channel": (row.get("channel") or "").strip() or None,
                "replicate_id": (row.get("replicate_id") or "").strip() or None,
                "unit": (row.get("unit") or "").strip() or None,
            })
    return records, fields, qc


def ols(points):
    if len(points) < 2:
        return None, None
    xs = [point["x"] for point in points]
    ys = [point["y"] for point in points]
    x_bar = mean(xs)
    y_bar = mean(ys)
    sxx = sum((x - x_bar) ** 2 for x in xs)
    if sxx == 0:
        return None, None
    slope = sum((x - x_bar) * (y - y_bar) for x, y in zip(xs, ys)) / sxx
    intercept = y_bar - slope * x_bar
    residuals = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    sst = sum((y - y_bar) ** 2 for y in ys)
    r2 = None if sst == 0 else 1.0 - residuals / sst
    if r2 is not None:
        if abs(r2) < 1e-15:
            r2 = 0.0
        if abs(r2 - 1.0) < 1e-15:
            r2 = 1.0
    return slope, r2


def summarize_series(records, fields, source_path, audit_config, qc):
    grouped = defaultdict(list)
    for record in records:
        grouped[record["series_id"]].append(record)

    saturation = audit_config.get("saturation")
    if not isinstance(saturation, dict) or not saturation:
        qc.append({
            "code": "saturation_not_assessed",
            "details": "No explicit saturation limits were supplied; no domain limits were inferred.",
        })

    summaries = []
    for series_id in sorted(grouped):
        rows = grouped[series_id]
        valid = [r for r in rows if r["x"] is not None and r["y"] is not None]
        units = sorted({r["unit"] for r in rows if r["unit"] is not None})
        groups = sorted({r["group_id"] for r in rows if r["group_id"] is not None})
        batches = sorted({r["batch"] for r in rows if r["batch"] is not None})
        channels = sorted({r["channel"] for r in rows if r["channel"] is not None})
        x_counts = defaultdict(int)
        for point in valid:
            x_counts[point["x"]] += 1
        duplicate_x = sorted(x for x, count in x_counts.items() if count > 1)
        if duplicate_x:
            qc.append({
                "code": "duplicate_series_x",
                "series_id": series_id,
                "x": duplicate_x,
                "source": str(source_path),
                "columns": ["series_id", "x"],
            })
        if len(units) > 1:
            qc.append({
                "code": "unit_conflict",
                "series_id": series_id,
                "units": units,
                "source": str(source_path),
                "columns": ["series_id", "unit"],
            })
        if "unit" in fields and any(r["unit"] is None for r in rows):
            qc.append({
                "code": "missing_unit",
                "series_id": series_id,
                "rows": [r["row"] for r in rows if r["unit"] is None],
                "source": str(source_path),
                "columns": ["unit"],
            })
        if "replicate_id" in fields:
            replicates = sorted({r["replicate_id"] for r in rows if r["replicate_id"] is not None})
            if len(replicates) < 2:
                qc.append({
                    "code": "replicate_insufficient",
                    "series_id": series_id,
                    "distinct_replicate_count": len(replicates),
                    "minimum_for_this_qc": 2,
                    "source": str(source_path),
                    "columns": ["series_id", "replicate_id"],
                })
        else:
            replicates = []

        series_saturation = None
        if isinstance(saturation, dict):
            if "min" in saturation or "max" in saturation:
                series_saturation = saturation
            elif isinstance(saturation.get(series_id), dict):
                series_saturation = saturation[series_id]
        saturated = []
        if series_saturation:
            lower = finite_number(series_saturation.get("min"))
            upper = finite_number(series_saturation.get("max"))
            for point in valid:
                at_lower = lower is not None and point["y"] <= lower
                at_upper = upper is not None and point["y"] >= upper
                if at_lower or at_upper:
                    saturated.append({"row": point["row"], "x": point["x"], "y": point["y"]})
            if saturated:
                qc.append({
                    "code": "explicit_saturation_limit_reached",
                    "series_id": series_id,
                    "observations": saturated,
                    "threshold": {"min": lower, "max": upper, "comparison": "y <= min or y >= max"},
                    "source": str(source_path),
                    "columns": ["series_id", "x", "y"],
                })

        slope, r2 = ols(valid)
        unique_points = sorted(valid, key=lambda r: (r["x"], r["row"]))
        start_end_change = None
        start_x = end_x = start_y = end_y = None
        if unique_points:
            start_x = unique_points[0]["x"]
            end_x = unique_points[-1]["x"]
            start_matches = [p for p in valid if p["x"] == start_x]
            end_matches = [p for p in valid if p["x"] == end_x]
            if len(start_matches) == len(end_matches) == 1:
                start_y = start_matches[0]["y"]
                end_y = end_matches[0]["y"]
                start_end_change = end_y - start_y

        peak_y = peak_x = None
        if valid:
            peak_y = max(p["y"] for p in valid)
            peak_x = min(p["x"] for p in valid if p["y"] == peak_y)
        area = None
        if len(valid) >= 2 and not duplicate_x:
            area = sum(
                (b["x"] - a["x"]) * (a["y"] + b["y"]) / 2.0
                for a, b in zip(unique_points, unique_points[1:])
            )

        summaries.append({
            "series_id": series_id,
            "group_ids": groups,
            "batches": batches,
            "channels": channels,
            "n": len(valid),
            "n_rows": len(rows),
            "missing_or_invalid_n": len(rows) - len(valid),
            "missing_y": sum(1 for r in rows if r["y"] is None),
            "units": units,
            "distinct_replicate_count": len(replicates),
            "x_min": min((p["x"] for p in valid), default=None),
            "x_max": max((p["x"] for p in valid), default=None),
            "start_x": start_x,
            "start_y": start_y,
            "end_x": end_x,
            "end_y": end_y,
            "start_end_change": start_end_change,
            "ols_slope": slope,
            "ols_r2": r2,
            "peak_y": peak_y,
            "peak_x": peak_x,
            "trapezoid_area": area,
            "duplicate_x": duplicate_x,
            "explicit_saturation_count": len(saturated),
        })
    for summary in summaries:
        summary["trend_text"] = describe_trend(summary)
    if "replicate_id" not in fields:
        qc.append({
            "code": "replication_not_assessable",
            "details": "No replicate_id column was supplied; curve count is not relabeled as replication.",
        })
    return summaries


def series_groups(summaries, qc):
    grouped = defaultdict(list)
    for summary in summaries:
        groups = summary["group_ids"]
        if len(groups) > 1:
            qc.append({
                "code": "series_group_conflict",
                "series_id": summary["series_id"],
                "group_ids": groups,
                "details": "The first sorted group is used for screening; resolve provenance before inference.",
            })
        group = groups[0] if groups else None
        grouped[group].append(summary["series_id"])
    return grouped


def clean_series_points(records):
    grouped = defaultdict(list)
    for record in records:
        if record["x"] is not None and record["y"] is not None:
            grouped[record["series_id"]].append(record)
    return grouped


def deviation(observed, reference, mad, multiplier):
    delta = abs(observed - reference)
    scaled = delta / mad if mad > 0 else None
    return {
        "observed": observed,
        "leave_one_out_median": reference,
        "leave_one_out_mad": mad,
        "absolute_deviation": delta,
        "scaled_deviation": scaled,
        "outside_envelope": delta > multiplier * mad,
        "zero_mad_nonzero_deviation": mad == 0 and delta > 0,
    }


def envelope_analysis(records, summaries, groups, source_path, multiplier, qc):
    points_by_series = clean_series_points(records)
    output = {
        "method": "leave-one-out median and unscaled median absolute deviation on an exactly shared x grid",
        "minimum_series": 4,
        "mad_multiplier": multiplier,
        "scope_note": "Screens are computed within group_id when supplied; an ungrouped screen is descriptive, not a within-group control.",
        "groups": [],
    }
    findings = []
    for group, group_series in sorted(groups.items(), key=lambda item: "" if item[0] is None else item[0]):
        eligible = []
        excluded = []
        for series_id in sorted(group_series):
            points = points_by_series.get(series_id, [])
            xs = [p["x"] for p in points]
            if not points or len(xs) != len(set(xs)):
                excluded.append({"series_id": series_id, "reason": "no valid points or duplicate x"})
            else:
                eligible.append(series_id)
        cohorts = defaultdict(list)
        for series_id in eligible:
            grid = tuple(sorted(p["x"] for p in points_by_series[series_id]))
            cohorts[grid].append(series_id)
        group_result = {
            "group_id": group,
            "input_series_count": len(group_series),
            "excluded_before_grid_selection": excluded,
            "status": None,
            "grid": [],
            "included_series": [],
            "excluded_grid_cohorts": [],
            "held_out_series": [],
        }
        if not cohorts:
            group_result["status"] = "insufficient_valid_series"
            output["groups"].append(group_result)
            continue
        ordered_cohorts = sorted(cohorts.items(), key=lambda item: (-len(item[1]), item[0]))
        grid, included = ordered_cohorts[0]
        group_result["grid"] = list(grid)
        group_result["included_series"] = sorted(included)
        group_result["excluded_grid_cohorts"] = [
            {"series_id": sorted(ids), "grid": list(other_grid)}
            for other_grid, ids in ordered_cohorts[1:]
        ]
        if len(included) < 4:
            group_result["status"] = "fewer_than_4_series_on_complete_common_grid"
            output["groups"].append(group_result)
            continue
        group_result["status"] = "computed"

        for held_out in sorted(included):
            training = [sid for sid in included if sid != held_out]
            lookup = {p["x"]: p["y"] for p in points_by_series[held_out]}
            training_lookups = {
                sid: {p["x"]: p["y"] for p in points_by_series[sid]} for sid in training
            }
            held_result = {
                "series_id": held_out,
                "training_series": sorted(training),
                "points": [],
                "outside_point_count": 0,
                "zero_mad_point_count": 0,
                "zero_mad_deviation_count": 0,
                "zero_mad_deviations": [],
                "max_absolute_deviation": None,
                "max_scaled_deviation": None,
            }
            for x in grid:
                values = [training_lookups[sid][x] for sid in training]
                center = median(values)
                mad = median([abs(value - center) for value in values])
                item = {
                    "x": x,
                    "envelope_lower": center - multiplier * mad,
                    "envelope_upper": center + multiplier * mad,
                    **deviation(lookup[x], center, mad, multiplier),
                }
                held_result["points"].append(item)
                if item["outside_envelope"]:
                    held_result["outside_point_count"] += 1
                if mad == 0:
                    held_result["zero_mad_point_count"] += 1
                if item["zero_mad_nonzero_deviation"]:
                    held_result["zero_mad_deviation_count"] += 1
                    held_result["zero_mad_deviations"].append({
                        "x": x,
                        "absolute_deviation": item["absolute_deviation"],
                        "scaled_deviation": None,
                    })
                candidate = {
                    "series_id": held_out,
                    "x": x,
                    **item,
                }
                current = held_result["max_absolute_deviation"]
                if current is None or item["absolute_deviation"] > current["absolute_deviation"]:
                    held_result["max_absolute_deviation"] = candidate
                if item["scaled_deviation"] is not None:
                    current = held_result["max_scaled_deviation"]
                    if current is None or item["scaled_deviation"] > current["scaled_deviation"]:
                        held_result["max_scaled_deviation"] = candidate
            group_result["held_out_series"].append(held_result)
            maximum = held_result["max_absolute_deviation"]
            if maximum and maximum["outside_envelope"]:
                zero_mad = maximum["leave_one_out_mad"] == 0
                flag_kind = "zero_mad_only" if zero_mad else "scaled_outlier"
                scaled = maximum["scaled_deviation"]
                scaled_text = "null (MAD=0)" if scaled is None else "%.6g" % scaled
                if zero_mad:
                    note = ("MAD=0 at the maximum-deviation point (training curves coincide); scaled deviation is "
                            "undefined, so this is a zero-MAD screening flag, not a scaled outlier.")
                else:
                    note = "Deviation exceeds mad_multiplier*MAD; this is a relative screen, not a cause."
                findings.append({
                    "id": "envelope:%s:%s" % ("" if group is None else group, held_out),
                    "flag_kind": flag_kind,
                    "text": ("Descriptive LOO screen [%s]: series %s (group %s) max absolute deviation %.6g at x=%.6g; "
                             "observed %.6g vs leave-one-out median %.6g, MAD %.6g, envelope [%.6g, %.6g], scaled deviation %s; "
                             "outside %d/%d points, zero-MAD points %d. %s") % (
                        flag_kind, held_out, "" if group is None else group,
                        maximum["absolute_deviation"], maximum["x"], maximum["observed"],
                        maximum["leave_one_out_median"], maximum["leave_one_out_mad"],
                        maximum["envelope_lower"], maximum["envelope_upper"], scaled_text,
                        held_result["outside_point_count"], len(held_result["points"]),
                        held_result["zero_mad_point_count"], note),
                    "evidence": [{
                        "source": str(source_path),
                        "columns": ["series_id", "x", "y", "group_id"],
                        "series_id": held_out,
                        "x": maximum["x"],
                        "group_id": group,
                        "threshold": {
                            "rule": "absolute deviation > mad_multiplier * leave-one-out MAD",
                            "mad_multiplier": multiplier,
                            "leave_one_out_mad": maximum["leave_one_out_mad"],
                            "leave_one_out_median": maximum["leave_one_out_median"],
                            "envelope_lower": maximum["envelope_lower"],
                            "envelope_upper": maximum["envelope_upper"],
                            "absolute_deviation": maximum["absolute_deviation"],
                            "scaled_deviation": scaled,
                            "outside_point_count": held_result["outside_point_count"],
                            "zero_mad_point_count": held_result["zero_mad_point_count"],
                            "flag_kind": flag_kind,
                        },
                    }],
                })
        output["groups"].append(group_result)
    return output, findings


def feature_analysis(summaries, groups, source_path, multiplier):
    by_id = {summary["series_id"]: summary for summary in summaries}
    output = {
        "method": "leave-one-out median/MAD screen of per-series features",
        "minimum_series_with_feature": 4,
        "mad_multiplier": multiplier,
        "features": list(FEATURES),
        "scope_note": "No pooled cross-group statistic is used as a within-group control.",
        "groups": [],
    }
    for group, series_ids in sorted(groups.items(), key=lambda item: "" if item[0] is None else item[0]):
        group_result = {"group_id": group, "series_count": len(series_ids), "screens": []}
        for feature in FEATURES:
            available = [sid for sid in sorted(series_ids) if by_id[sid].get(feature) is not None]
            screen = {"feature": feature, "n": len(available), "status": "computed", "held_out_series": []}
            if len(available) < 4:
                screen["status"] = "fewer_than_4_series_with_feature"
                group_result["screens"].append(screen)
                continue
            for held_out in available:
                training = [sid for sid in available if sid != held_out]
                values = [by_id[sid][feature] for sid in training]
                center = median(values)
                mad = median([abs(value - center) for value in values])
                item = deviation(by_id[held_out][feature], center, mad, multiplier)
                item.update({"series_id": held_out, "training_series": training})
                screen["held_out_series"].append(item)
            group_result["screens"].append(screen)
        output["groups"].append(group_result)
    return output


def read_paired(path):
    rows = []
    qc = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        missing = [name for name in ("split", "estimator", "metric") if name not in fields]
        if missing:
            raise AuditError("Paired CSV lacks required columns: %s" % ", ".join(missing))
        for row_number, row in enumerate(reader, start=2):
            split = (row.get("split") or "").strip()
            estimator = (row.get("estimator") or "").strip()
            metric = finite_number(row.get("metric"))
            if not split or not estimator or metric is None:
                qc.append({
                    "code": "invalid_paired_row",
                    "row": row_number,
                    "source": str(path),
                    "observed": row,
                })
                continue
            rows.append({"split": split, "estimator": estimator, "metric": metric, "row": row_number})
    return rows, qc


def paired_analysis(rows, source_path, qc):
    estimators = sorted({row["estimator"] for row in rows})
    result = {
        "method": "paired split sign-flip test of the mean metric difference",
        "difference_orientation": None,
        "maximum_exact_n": 16,
        "status": "not_computed",
        "n_splits": 0,
        "pairs": [],
        "qc_note": "Only complete, unique split-by-estimator pairs are used.",
    }
    if len(estimators) != 2:
        qc.append({
            "code": "paired_requires_exactly_two_estimators",
            "observed_estimators": estimators,
            "source": str(source_path),
        })
        result["status"] = "requires_exactly_two_estimators"
        return result, []
    first, second = estimators
    result["difference_orientation"] = "%s minus %s" % (first, second)
    lookup = {}
    splits = set()
    for row in rows:
        key = (row["split"], row["estimator"])
        if key in lookup:
            qc.append({
                "code": "duplicate_split_estimator",
                "split": row["split"],
                "estimator": row["estimator"],
                "rows": [lookup[key]["row"], row["row"]],
                "source": str(source_path),
            })
            continue
        lookup[key] = row
        splits.add(row["split"])
    pairs = []
    for split in sorted(splits):
        a = lookup.get((split, first))
        b = lookup.get((split, second))
        if not a or not b:
            qc.append({"code": "incomplete_paired_split", "split": split, "source": str(source_path)})
            continue
        pairs.append({
            "split": split,
            first: a["metric"],
            second: b["metric"],
            "difference": a["metric"] - b["metric"],
        })
    result["pairs"] = pairs
    result["n_splits"] = len(pairs)
    n = len(pairs)
    if n == 0:
        result["status"] = "no_complete_pairs"
        return result, []
    differences = [pair["difference"] for pair in pairs]
    observed = mean(differences)
    result["observed_mean_difference"] = observed
    if n > 16:
        result["status"] = "not_computed_n_above_16"
        result["limitation"] = "No approximate or asymptotic p-value is substituted for the requested exact test."
        return result, []

    total = 2 ** n
    extreme = 0
    for signs in itertools.product((-1.0, 1.0), repeat=n):
        statistic = sum(sign * value for sign, value in zip(signs, differences)) / n
        if abs(statistic) >= abs(observed) - 1e-12:
            extreme += 1
    p_value = extreme / total
    result.update({
        "status": "exact_test_computed",
        "statistic": "mean difference",
        "enumerated_sign_flip_count": total,
        "extreme_count_including_observed": extreme,
        "two_sided_p": p_value,
        "two_sided_rule": "abs(flip mean) >= abs(observed mean), with 1e-12 numerical tolerance",
        "p_grid_resolution": 1.0 / total,
        "minimum_nonzero_two_sided_p": (2.0 / total) if n > 1 else 1.0,
        "resolution_limitation": (
            "With n=5, the smallest nonzero two-sided sign-flip p is 2/32=0.0625; p<0.05 is unattainable."
            if n == 5 else None
        ),
    })
    per_split = [{"split": pair["split"], "difference": pair["difference"]} for pair in pairs]
    diff_text = ", ".join("%s=%.6g" % (item["split"], item["difference"]) for item in per_split)
    finding = {
        "id": "paired-sign-flip",
        "text": "Paired descriptive test: %s mean difference %.6g over %d splits (per-split: %s); two-sided exact sign-flip p=%.6g (%d/%d extreme).%s" % (
            result["difference_orientation"], observed, n, diff_text, p_value, extreme, total,
            " The n=5 resolution precludes p<0.05." if n == 5 else "",
        ),
        "evidence": [{
            "source": str(source_path),
            "columns": ["split", "estimator", "metric"],
            "split": [pair["split"] for pair in pairs],
            "difference_orientation": result["difference_orientation"],
            "per_split_differences": per_split,
            "threshold": {
                "test": "two-sided exact paired sign-flip",
                "p_value": p_value,
                "minimum_nonzero_two_sided_p": result["minimum_nonzero_two_sided_p"],
            },
        }],
    }
    return result, [finding]


def populate_analysis_fields(result, analysis):
    mapping = {
        "analysis": analysis,
        "analysis_json": analysis,
        "quantitative_analysis": analysis,
        "metrics": analysis,
        "series_summary": analysis["series_summary"],
        "curve_envelope": analysis["curve_envelope"],
        "feature_screen": analysis["feature_screen"],
        "paired_analysis": analysis["paired_test"],
        "paired_tests": analysis["paired_test"],
        "qc": analysis["qc"],
        "quality_control": analysis["qc"],
        "descriptive_findings": analysis["descriptive_findings"],
        "findings": analysis["descriptive_findings"],
        "qc_summary": analysis["qc_summary"],
    }
    for name in result.get("contract_field_names", []):
        if name in mapping:
            result[name] = mapping[name]


def _g(value):
    return "null" if value is None else "%.6g" % value


def describe_trend(summary):
    """Deterministic, descriptive per-series trend narrative (no cause, no gate)."""
    sid = summary["series_id"]
    if summary["n"] == 0:
        return "Series %s: no valid (x,y) points; trend not computable." % sid
    unit = summary["units"][0] if len(summary["units"]) == 1 else "response_unit"
    slope = summary["ols_slope"]
    r2 = summary["ols_r2"]
    if slope is None:
        direction = "slope not computable (n<2 or no x variation)"
    elif slope > 0:
        direction = "increasing"
    elif slope < 0:
        direction = "decreasing"
    else:
        direction = "flat (zero slope)"
    if r2 is None:
        fit = "fit not assessable"
    elif r2 >= 0.99:
        fit = "near-perfect linear"
    elif r2 >= 0.9:
        fit = "strong linear"
    elif r2 >= 0.5:
        fit = "moderate linear; inspect segment structure"
    else:
        fit = "weak linear; a single global line may hide segments"
    change = summary["start_end_change"]
    segment = "start y=%s at x=%s -> end y=%s at x=%s" % (
        _g(summary["start_y"]), _g(summary["start_x"]), _g(summary["end_y"]), _g(summary["end_x"]))
    if change is not None:
        segment += ", change=%s" % _g(change)
        if summary["start_y"] not in (None, 0):
            segment += " (%.6g%%)" % (100.0 * change / summary["start_y"])
    else:
        segment += ", start/end change not computable (endpoint x not unique)"
    caveats = []
    if summary["missing_or_invalid_n"]:
        caveats.append("%d missing/invalid rows excluded" % summary["missing_or_invalid_n"])
    if summary["duplicate_x"]:
        caveats.append("duplicate x %s; trapezoid area withheld" % summary["duplicate_x"])
    if len(summary["units"]) > 1:
        caveats.append("unit conflict %s" % summary["units"])
    elif not summary["units"]:
        caveats.append("unit unknown (not guessed)")
    text = ("Series %s (%d valid points, x in [%s, %s]): %s; OLS slope=%s %s per x, R2=%s (%s); %s; "
            "peak y=%s at x=%s; trapezoid area=%s.") % (
        sid, summary["n"], _g(summary["x_min"]), _g(summary["x_max"]), direction,
        _g(slope), unit, _g(r2), fit, segment,
        _g(summary["peak_y"]), _g(summary["peak_x"]), _g(summary["trapezoid_area"]))
    if caveats:
        text += " QC: " + "; ".join(caveats) + "."
    return text


def trend_findings(summaries, source_path):
    findings = []
    for summary in summaries:
        group = summary["group_ids"][0] if summary["group_ids"] else None
        findings.append({
            "id": "trend:%s:%s" % ("" if group is None else group, summary["series_id"]),
            "text": summary["trend_text"],
            "evidence": [{
                "source": str(source_path),
                "columns": ["series_id", "x", "y", "group_id", "unit"],
                "series_id": summary["series_id"],
                "group_id": group,
                "threshold": {
                    "fit": "OLS y=a+b*x with intercept",
                    "ols_slope": summary["ols_slope"],
                    "ols_r2": summary["ols_r2"],
                    "note": "descriptive fit; no domain acceptance threshold",
                },
            }],
        })
    return findings


def summarize_qc(qc):
    """Readable, deterministic QC digest; mirrors the structured qc list, adds no gate."""
    counts = {}
    for item in qc:
        code = item["code"]
        counts[code] = counts.get(code, 0) + 1
    notes = []
    for item in qc:
        code = item["code"]
        sid = item.get("series_id")
        if code == "saturation_not_assessed":
            note = "saturation_not_assessed: no explicit saturation limits supplied; no domain limits inferred (applies to all series)."
        elif code == "replication_not_assessable":
            note = "replication_not_assessable: no replicate_id column; curve count is not relabeled as replication."
        elif code == "missing_unit":
            note = "missing_unit: series %s rows %s lack a unit; unit treated as unknown, not guessed." % (sid, item.get("rows"))
        elif code == "unit_conflict":
            note = "unit_conflict: series %s mixes units %s; resolve before comparing y." % (sid, item.get("units"))
        elif code == "duplicate_series_x":
            note = "duplicate_series_x: series %s has duplicate x %s; trapezoid area withheld for that series." % (sid, item.get("x"))
        elif code == "replicate_insufficient":
            note = "replicate_insufficient: series %s has %s distinct replicate_id (<2 for this QC); not a power guarantee." % (sid, item.get("distinct_replicate_count"))
        elif code == "explicit_saturation_limit_reached":
            note = "explicit_saturation_limit_reached: series %s touches explicit limits at %d points; extreme values may be censored." % (sid, len(item.get("observations", [])))
        elif code in ("missing_y", "invalid_y", "missing_or_invalid_x", "invalid_x"):
            note = "%s: series %s row %s observed %r excluded from numeric computation." % (code, sid, item.get("row"), item.get("observed"))
        elif code == "missing_series_id":
            note = "missing_series_id: row %s skipped (no series_id)." % item.get("row")
        elif code == "series_group_conflict":
            note = "series_group_conflict: series %s spans groups %s; first sorted group used for screening, resolve provenance." % (sid, item.get("group_ids"))
        elif code == "invalid_paired_row":
            note = "invalid_paired_row: row %s skipped (missing split/estimator or non-finite metric)." % item.get("row")
        elif code == "duplicate_split_estimator":
            note = "duplicate_split_estimator: split %s estimator %s rows %s; first kept." % (item.get("split"), item.get("estimator"), item.get("rows"))
        elif code == "incomplete_paired_split":
            note = "incomplete_paired_split: split %s lacks a complete estimator pair; excluded." % item.get("split")
        elif code == "paired_requires_exactly_two_estimators":
            note = "paired_requires_exactly_two_estimators: observed %s; paired test not computed." % item.get("observed_estimators")
        else:
            note = "%s: %s" % (code, json.dumps(item, ensure_ascii=False, sort_keys=True))
        notes.append(note)
    return {"counts": dict(sorted(counts.items())), "notes": notes, "total": len(qc)}


def command_init(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise AuditError("case.json must contain an object.")
    read_text(args.task)
    Path(args.work).mkdir(parents=True, exist_ok=True)
    result = base_result(case, args.case, args.task)
    write_json(args.output, result)
    return 0


def command_analyze(args):
    case = read_json(args.case)
    read_text(args.task)
    result = load_draft(args.output, case, args.case, args.task)
    observations, fields, qc = read_observations(args.observations)
    audit_config = case.get("audit") if isinstance(case.get("audit"), dict) else {}
    multiplier = finite_number(audit_config.get("mad_multiplier"))
    if multiplier is None or multiplier <= 0:
        multiplier = 3.0
    summaries = summarize_series(observations, fields, args.observations, audit_config, qc)
    groups = series_groups(summaries, qc)
    envelope, envelope_findings = envelope_analysis(
        observations, summaries, groups, args.observations, multiplier, qc
    )
    features = feature_analysis(summaries, groups, args.observations, multiplier)
    paired = {
        "status": "not_supplied",
        "method": "paired split sign-flip test of the mean metric difference",
        "maximum_exact_n": 16,
    }
    paired_findings = []
    if args.paired:
        paired_rows, paired_qc = read_paired(args.paired)
        qc.extend(paired_qc)
        paired, paired_findings = paired_analysis(paired_rows, args.paired, qc)

    t_findings = trend_findings(summaries, args.observations)
    qc_summary = summarize_qc(qc)
    limitations = [
        "Robust screens are descriptive and do not establish device failure, mechanism, or causality.",
        "MAD is unscaled; zero-MAD deviations are reported separately and never converted to infinite z-scores.",
        "No domain-specific saturation, acceptance, or anomaly threshold is inferred from the data.",
    ]
    if paired.get("resolution_limitation"):
        limitations.append(paired["resolution_limitation"])
    if paired.get("status") == "not_computed_n_above_16":
        limitations.append(paired["limitation"])
    analysis = {
        "schema_version": "1.0",
        "case_id": case.get("case_id"),
        "analysis_status": "descriptive_analysis_complete_agent_review_required",
        "inputs": {
            "observations": str(args.observations),
            "paired": str(args.paired) if args.paired else None,
        },
        "parameters": {
            "mad_multiplier": multiplier,
            "minimum_series_for_loo": 4,
            "paired_exact_max_splits": 16,
            "mad_scale": "unscaled median absolute deviation",
        },
        "series_summary": summaries,
        "curve_envelope": envelope,
        "feature_screen": features,
        "paired_test": paired,
        "qc": qc,
        "qc_summary": qc_summary,
        "descriptive_findings": t_findings + envelope_findings + paired_findings,
        "limitations": limitations,
    }
    analysis_path = Path(args.work) / "analysis.json"
    write_json(analysis_path, analysis)
    result["analysis"] = analysis
    result["status"] = "partial"
    result["conclusions"] = []
    result["trends"] = analysis["descriptive_findings"]
    result["anomalies"] = envelope_findings
    result["cause_candidates"] = []
    result["recheck_steps"] = []
    result["next_experiments"] = []
    result["experimental_plan"] = []
    result["evidence_and_risks"] = {}
    result["uncertainty"] = [
        "Agent review of the real materials and explicit evidence-linked conclusions is still required."
    ]
    result["limitations"] = limitations
    additions = [source_entry(args.observations, "observations")]
    if args.paired:
        additions.append(source_entry(args.paired, "paired"))
    merge_sources(result, additions)
    populate_analysis_fields(result, analysis)
    append_change(result, "analyze", "partial", "Computed descriptive statistics; conclusions remain unfinalized.")
    result["validation_errors"] = []
    write_json(args.output, result)
    return 0


def source_aliases(sources):
    aliases = set()
    for item in sources:
        if isinstance(item, str):
            aliases.add(item)
            aliases.add(Path(item).name)
        elif isinstance(item, dict):
            for key in ("source", "path", "alias", "name"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    aliases.add(value)
                    if key in ("source", "path"):
                        aliases.add(Path(value).name)
    return aliases


def validate_conclusions(conclusions, sources):
    errors = []
    aliases = source_aliases(sources)
    if not isinstance(conclusions, list):
        return ["conclusions must be a list."]
    for index, conclusion in enumerate(conclusions):
        label = "conclusions[%d]" % index
        if not isinstance(conclusion, dict):
            errors.append(label + " must be an object.")
            continue
        if is_blank(conclusion.get("text")):
            errors.append(label + " has blank text.")
        evidence = conclusion.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(label + " must have a non-empty evidence list.")
            continue
        for evidence_index, item in enumerate(evidence):
            where = "%s.evidence[%d]" % (label, evidence_index)
            if not isinstance(item, dict):
                errors.append(where + " must be an object.")
                continue
            source = item.get("source")
            if is_blank(source):
                errors.append(where + " lacks source file.")
            elif source not in aliases:
                errors.append(where + " references undeclared source %r." % source)
            locator_present = any(
                key in item and not is_blank(item.get(key))
                for key in ("column", "columns", "series_id", "x", "split", "locator", "page", "sheet")
            )
            if not locator_present:
                errors.append(where + " lacks a column/series/x/split or document locator.")
            if "threshold" not in item or is_blank(item.get("threshold")):
                errors.append(where + " lacks an explicit threshold (use 'not_applicable' for qualitative evidence).")
    return errors


def command_finalize(args):
    case = read_json(args.case)
    read_text(args.task)
    analysis_path = Path(args.work) / "analysis.json"
    analysis = read_json(analysis_path)
    result = load_draft(args.output, case, args.case, args.task)
    conclusions_doc = read_json(args.conclusions)
    if not isinstance(conclusions_doc, dict):
        raise AuditError("Conclusions JSON must contain an object.")
    requested_status = conclusions_doc.get("status")
    if requested_status not in STATUS_VALUES:
        raise AuditError("Conclusions status must be success, partial, or unable_to_determine.")

    result["analysis"] = analysis
    # Rebuild every agent-controlled field from this invocation. Reusing a prior
    # finalized draft must never satisfy a field deleted from new conclusions.
    protected = {
        "case_id", "status", "output_contract", "contract_field_names",
        "contract_parse_error", "analysis", "conclusions", "sources",
        "uncertainty", "change_records", "limitations", "validation_errors",
    }
    for name in result.get("contract_field_names", []):
        if name not in protected:
            result[name] = None
    populate_analysis_fields(result, analysis)
    result["trends"] = analysis["descriptive_findings"]
    result["anomalies"] = [
        item for item in analysis["descriptive_findings"]
        if str(item.get("id", "")).startswith("envelope:")
    ]
    result["cause_candidates"] = []
    result["recheck_steps"] = []
    result["next_experiments"] = []
    result["experimental_plan"] = []
    result["evidence_and_risks"] = {}
    result["confirmations"] = {"items": [], "note": "No expert confirmation is inferred or granted."}
    result["conclusions"] = conclusions_doc.get("conclusions", [])
    merge_sources(result, conclusions_doc.get("sources", []))
    if "uncertainty" in conclusions_doc:
        result["uncertainty"] = conclusions_doc["uncertainty"]
    if "limitations" in conclusions_doc:
        result["limitations"] = conclusions_doc["limitations"]
    for key, value in (conclusions_doc.get("contract_fields") or {}).items():
        if key not in ("case_id", "output_contract", "status"):
            result[key] = value
    result.setdefault("contract_field_names", parse_contract(case.get("output_contract"))[0])
    result.setdefault("contract_parse_error", parse_contract(case.get("output_contract"))[1])

    errors = validate_conclusions(result["conclusions"], result.get("sources", []))
    for field in ("sources", "uncertainty", "change_records", "limitations"):
        if field not in result or not isinstance(result[field], list):
            errors.append("Required result section %s must be a list." % field)
    if result.get("contract_parse_error") and requested_status != "partial":
        errors.append("Output contract cannot be fully parsed; status must remain partial.")
    if requested_status == "success":
        if is_blank(result.get("case_id")):
            errors.append("case_id is blank.")
        if not result.get("contract_field_names"):
            errors.append("No parseable output contract fields; status must remain partial.")
        if not result.get("conclusions"):
            errors.append("Success requires at least one evidence-linked conclusion.")
        if not result.get("sources"):
            errors.append("Success requires at least one source.")
        if not result.get("change_records"):
            errors.append("Success requires a change record.")
        for name in (
            "trends", "anomalies", "cause_candidates", "recheck_steps",
            "next_experiments", "experimental_plan", "evidence_and_risks", "confirmations",
        ):
            if is_blank(result.get(name)):
                errors.append("Required five-part/plan field %r is missing or blank." % name)
        for name in result.get("contract_field_names", []):
            if name not in result or is_blank(result.get(name)):
                errors.append("Required output contract field %r is missing or blank." % name)

    for record in conclusions_doc.get("change_records", []):
        append_change(result, "agent", requested_status, record)
    if errors:
        result["status"] = "partial"
        result["validation_errors"] = errors
        append_change(result, "finalize", "partial", "Validation failed; success was not asserted.")
        write_json(args.output, result)
        for error in errors:
            print("validation error: " + error, file=sys.stderr)
        return 2

    result["status"] = requested_status
    result["validation_errors"] = []
    append_change(result, "finalize", requested_status, "Merged and validated evidence-linked agent conclusions.")
    write_json(args.output, result)
    return 0


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)

    def shared(subparser):
        subparser.add_argument("--case", required=True, help="Path to case.json")
        subparser.add_argument("--task", required=True, help="Path to task.md")
        subparser.add_argument("--work", required=True, help="Writable work directory")
        subparser.add_argument("--output", required=True, help="Path to result.json")

    init = commands.add_parser("init", help="Write a partial result draft")
    shared(init)
    init.set_defaults(function=command_init)

    analyze = commands.add_parser("analyze", help="Compute descriptive signal audits")
    shared(analyze)
    analyze.add_argument("--observations", required=True, help="Tidy observations CSV")
    analyze.add_argument("--paired", help="Optional split/estimator/metric CSV")
    analyze.set_defaults(function=command_analyze)

    finalize = commands.add_parser("finalize", help="Merge and validate agent conclusions")
    shared(finalize)
    finalize.add_argument("--conclusions", required=True, help="Agent-authored conclusions JSON")
    finalize.set_defaults(function=command_finalize)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.function(args)
    except (AuditError, OSError, UnicodeError, csv.Error) as exc:
        print("signal audit error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
