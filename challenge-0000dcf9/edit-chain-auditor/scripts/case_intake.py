#!/usr/bin/env python3
"""case_intake.py -- step 1 of the edit-chain-auditor workflow.

Reads the case input (/input/case.json + task.md), inventories the supplied
images, pins the base image as immutable version v0 in a version ledger, and
writes an edit-plan skeleton that the agent fills in with concrete regions.

Nothing here interprets the scientific content; it only establishes the
identity (sha256) of every file the later rounds will reference.

Usage:
  python3 case_intake.py --input /input --work /app/work [--base PATH]
                         [--plan-template /skills/weekly-skill/references/plan_example.json]

Outputs (all under --work):
  intake_report.json   inventory: file, bytes, sha256, png size/format
  ledger.json          version ledger, v0 = base image, head = v0
  edit_plan.json       skeleton with canvas + empty rounds (agent fills it)
  output_contract.json required result.json fields extracted from case.json
"""

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import png_lite  # noqa: E402

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def find_case_file(input_dir, explicit):
    if explicit:
        return explicit
    for name in ("case.json", "task.json"):
        candidate = os.path.join(input_dir, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def extract_contract(case):
    """Return (contract_raw, required_fields) from a case dict, tolerantly."""
    contract = None
    for key in ("output_contract", "outputContract", "outputs"):
        if isinstance(case.get(key), (dict, list)):
            contract = case[key]
            break
    if contract is None:
        return None, []
    if isinstance(contract, list):
        fields = [str(x) for x in contract]
    elif isinstance(contract, dict):
        for key in ("required", "fields", "required_fields", "properties"):
            if isinstance(contract.get(key), (list, dict)):
                fields = list(contract[key].keys()) if isinstance(contract[key], dict) else [str(x) for x in contract[key]]
                break
        else:
            fields = list(contract.keys())
    else:
        fields = []
    seen, ordered = set(), []
    for f in fields:
        if f not in seen:
            seen.add(f)
            ordered.append(f)
    return contract, ordered


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--base", default=None,
                    help="base image path; defaults to the only image under --input")
    ap.add_argument("--case", default=None, help="explicit case.json path")
    args = ap.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    case_path = find_case_file(args.input, args.case)
    case = {}
    if case_path:
        try:
            case = load_json(case_path)
        except (ValueError, OSError) as exc:
            print("WARN: cannot parse %s: %s" % (case_path, exc), file=sys.stderr)

    inventory = []
    for root, _dirs, files in os.walk(args.input):
        for name in sorted(files):
            path = os.path.join(root, name)
            ext = os.path.splitext(name)[1].lower()
            if ext not in IMAGE_EXT:
                continue
            entry = {"file": os.path.relpath(path, args.input),
                     "abs_path": path, "bytes": os.path.getsize(path),
                     "sha256": sha256_file(path), "decodable": False}
            if ext == ".png":
                try:
                    img = png_lite.read_png(path)
                    entry.update({"decodable": True, "width": img.w,
                                  "height": img.h, "format": "png-rgba8"})
                except png_lite.PNGError as exc:
                    entry["decode_error"] = str(exc)
            inventory.append(entry)

    # base image selection: explicit > single image > error
    base_entry = None
    if args.base:
        for entry in inventory:
            if os.path.abspath(entry["abs_path"]) == os.path.abspath(args.base):
                base_entry = entry
                break
        if base_entry is None and os.path.isfile(args.base):
            base_entry = {"file": os.path.basename(args.base), "abs_path": args.base,
                          "bytes": os.path.getsize(args.base),
                          "sha256": sha256_file(args.base), "decodable": False}
            inventory.append(base_entry)
    elif len(inventory) == 1:
        base_entry = inventory[0]
    elif len(inventory) > 1:
        pngs = [e for e in inventory if e["decodable"]]
        if len(pngs) == 1:
            base_entry = pngs[0]
    if base_entry is None:
        print("ERROR: cannot determine the base image; pass --base PATH",
              file=sys.stderr)
        return 2

    width = base_entry.get("width")
    height = base_entry.get("height")
    ledger = {
        "schema": "edit-chain/ledger/v1",
        "case_id": case.get("case_id") or case.get("id"),
        "versions": [{
            "id": "v0", "file": os.path.abspath(base_entry["abs_path"]),
            "sha256": base_entry["sha256"], "parent": None, "round": 0,
            "status": "confirmed", "note": "base image as delivered in the case input",
            "canvas": [width, height],
        }],
        "head": "v0",
    }
    plan = {
        "schema": "edit-chain/plan/v1",
        "case_id": ledger["case_id"],
        "canvas": {"width": width, "height": height},
        "rounds": [],
        "note": ("Fill one entry per requested round. Each round: base_version "
                 "(default = ledger head), target (what the reviewer calls it), "
                 "edit_instruction (verbatim requirement), target_regions / "
                 "protect_regions (see references/case-contract.md), "
                 "replacement_asset (optional path)."),
    }
    contract_raw, required = extract_contract(case)

    with open(os.path.join(args.work, "intake_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_file": case_path, "case_id": ledger["case_id"],
                   "images": inventory, "base": base_entry["file"]},
                  fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.work, "ledger.json"), "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.work, "edit_plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.work, "output_contract.json"), "w", encoding="utf-8") as fh:
        json.dump({"raw": contract_raw, "required_fields": required},
                  fh, ensure_ascii=False, indent=2)

    print(json.dumps({"ok": True, "case_id": ledger["case_id"],
                      "base": base_entry["file"],
                      "canvas": [width, height],
                      "images": len(inventory),
                      "required_fields": required}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
