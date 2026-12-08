#!/usr/bin/env python3
"""finalize_result.py -- assemble result.json + change_log.md, honestly.

The result file always carries case_id, a truthful status and *every* field the
case's output_contract requires. Contract fields the agent could not satisfy
are written as null, listed in missing_fields, and force status <= partial;
nothing is invented to fill a key.

Usage:
  python3 finalize_result.py --work /app/work --output /app/output \
      --assignments /app/work/result_fields.json \
      --status complete --uncertainty "free text, repeatable"

--assignments is a JSON object mapping output_contract field names to values
(e.g. {"edited_image": "edited_r2.png", "rounds": [...]}). Fields named in the
contract but absent from assignments are reported, not guessed.
"""

import argparse
import datetime
import json
import os
import sys


def load_json(path, default=None):
    if path and os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return default


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--assignments", default=None)
    ap.add_argument("--status", choices=["complete", "partial", "failed"],
                    default="partial")
    ap.add_argument("--uncertainty", action="append", default=[])
    args = ap.parse_args(argv)

    contract = load_json(os.path.join(args.work, "output_contract.json"), {}) or {}
    ledger = load_json(os.path.join(args.work, "ledger.json"), {}) or {}
    assignments = load_json(args.assignments, {}) or {}
    required = contract.get("required_fields", [])

    result = {
        "case_id": ledger.get("case_id"),
        "status": args.status,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "skill": "edit-chain-auditor",
        "versions": [dict(
            {k: v.get(k) for k in ("id", "sha256", "parent", "round", "status", "note")},
            file=os.path.basename(v.get("file", "")))
            for v in ledger.get("versions", [])],
        "uncertainty": list(args.uncertainty),
    }
    missing = []
    for field in required:
        if field in ("case_id", "status"):
            continue
        if field in assignments:
            result[field] = assignments[field]
        else:
            result[field] = None
            missing.append(field)
    # extra assignments not in the contract are kept (they document the run)
    for key, value in assignments.items():
        if key not in result:
            result[key] = value
    result["missing_fields"] = missing
    if missing and result["status"] == "complete":
        result["status"] = "partial"
        result["uncertainty"].append(
            "status downgraded to partial: required fields left null: "
            + ", ".join(missing))
    artifacts = []
    for root, _dirs, files in os.walk(args.output):
        for name in sorted(files):
            if name == "result.json":
                continue
            artifacts.append(os.path.relpath(os.path.join(root, name), args.output))
    result["artifacts"] = sorted(artifacts)

    os.makedirs(args.output, exist_ok=True)
    with open(os.path.join(args.output, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    # ---- human-readable change log ----------------------------------------
    lines = ["# 修改记录 / Change log", "",
             "case_id: `%s`" % result["case_id"],
             "status: **%s**" % result["status"], "",
             "## 版本链 / Version chain", "",
             "| version | parent | round | sha256 (前 12 位) | file | note |",
             "|---|---|---:|---|---|---|"]
    for v in ledger.get("versions", []):
        lines.append("| %s | %s | %s | `%s` | %s | %s |" % (
            v.get("id"), v.get("parent") or "-", v.get("round"),
            (v.get("sha256") or "")[:12], os.path.basename(v.get("file", "")),
            v.get("note") or ""))
    lines += ["", "规则：每轮只以账本中已确认版本为底图；候选图须通过像素验收"
              "（目标区外零改动、目标区确有改动、前轮内容零漂移）才登记为新版本。", ""]
    audits = ledger.get("audits", [])
    if audits:
        lines += ["## 逐轮验收 / Round audits", "",
                  "| round | raw candidate passed | repair used | report |",
                  "|---:|---|---|---|"]
        for a in audits:
            lines.append("| %s | %s | %s | %s |" % (
                a.get("round"), a.get("raw_candidate_pass"),
                a.get("repair_used"), os.path.basename(a.get("report", ""))))
        lines.append("")
    if result["uncertainty"]:
        lines += ["## 限制与不确定项 / Limitations", ""]
        lines += ["- %s" % u for u in result["uncertainty"]]
        lines.append("")
    with open(os.path.join(args.output, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))

    print(json.dumps({"ok": True, "case_id": result["case_id"],
                      "status": result["status"], "missing_fields": missing,
                      "artifacts": len(artifacts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
