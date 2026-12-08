#!/usr/bin/env python3
"""build_delivery.py -- result.json + change_log.md from the version chain.

Honesty rules (hard-coded): every field of the case output_contract appears in
result.json; fields the agent did not provide via --assignments are null,
listed in missing_fields, and cap status at "partial". No metrics are invented:
all numbers come from the store chain and round reports.

Usage:
  python3 build_delivery.py --store /app/work/store --output /app/output \
      --case /input/case.json --assignments /app/work/result_fields.json \
      --status complete --uncertainty "synthetic demo"
"""

import argparse
import datetime
import json
import os
import sys


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def contract_fields(case):
    oc = (case or {}).get("output_contract")
    if isinstance(oc, list):
        return [str(v) for v in oc]
    if isinstance(oc, dict):
        for key in ("required", "fields", "required_fields"):
            value = oc.get(key)
            if isinstance(value, list):
                return [str(v) for v in value]
            if isinstance(value, dict):
                return list(value.keys())
        return list(oc.keys())
    return []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--store", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--assignments", default=None)
    ap.add_argument("--status", default="partial",
                    choices=["complete", "partial", "failed"])
    ap.add_argument("--uncertainty", action="append", default=[])
    args = ap.parse_args(argv)

    chain = read_json(os.path.join(args.store, "chain.json"), {}) or {}
    case = read_json(args.case, {}) or {}
    assigned = read_json(args.assignments, {}) or {}
    required = contract_fields(case)

    result = {"case_id": case.get("case_id") or chain.get("case_id"),
              "status": args.status, "skill": "mask-local-renderer",
              "generated_at": datetime.datetime.now(
                  datetime.timezone.utc).isoformat(),
              "head_version": chain.get("head"),
              "rounds": [{k: e.get(k) for k in
                          ("version", "id", "parent_version", "round", "op", "note")}
                         for e in chain.get("entries", [])],
              "uncertainty": list(args.uncertainty)}
    missing = []
    for field in required:
        if field in result:
            continue
        if field in assigned:
            result[field] = assigned[field]
        else:
            result[field] = None
            missing.append(field)
    for key, value in assigned.items():
        if key not in result:
            result[key] = value
    result["missing_fields"] = missing
    if missing and args.status == "complete":
        result["status"] = "partial"
        result["uncertainty"].append(
            "status capped at partial: null contract fields " + ", ".join(missing))

    os.makedirs(args.output, exist_ok=True)
    artifacts = []
    for root, _sub, files in os.walk(args.output):
        for name in sorted(files):
            if name != "result.json":
                artifacts.append(os.path.relpath(os.path.join(root, name), args.output))
    result["artifacts"] = sorted(artifacts)
    with open(os.path.join(args.output, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    lines = ["# 修改记录 / Change log", "",
             "- case_id: `%s`" % result["case_id"],
             "- status: **%s**" % result["status"],
             "- 渲染方式：确定性局部光栅操作；保护区（掩码外）逐像素不变由构造保证，"
             "并逐轮读回验证（见 round 报告的 outside_changed=0）。", "",
             "| version | parent | op | content id | note |", "|---|---|---|---|---|"]
    for e in chain.get("entries", []):
        lines.append("| %s | %s | %s | `%s` | %s |" % (
            e.get("version"), e.get("parent_version") or "-", e.get("op"),
            e.get("id"), e.get("note") or ""))
    if result["uncertainty"]:
        lines += ["", "## 限制 / Limitations", ""]
        lines += ["- " + u for u in result["uncertainty"]]
    with open(os.path.join(args.output, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(json.dumps({"ok": True, "case_id": result["case_id"],
                      "status": result["status"], "missing_fields": missing,
                      "artifacts": len(artifacts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
