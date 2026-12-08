#!/usr/bin/env python3
"""audit_round.py -- pixel-level acceptance gate for one edit round.

Compares a candidate image against the *designated base version* under a target
mask and answers three questions with numbers, not impressions:

  1. protection  -- did anything outside the target mask change?
  2. effect      -- did anything inside the target mask actually change?
  3. inheritance -- per earlier round mask, did its confirmed content survive?

Optionally repairs the candidate by compositing: target area is taken from the
candidate, everything else is restored bit-exactly from the base version. The
repaired image therefore passes protection and inheritance *by construction*;
the report still records how dirty the raw candidate was.

Usage:
  python3 audit_round.py --base v0.png --candidate cand.png --mask m1.png \
      --report audit_r1.json --heatmap diff_r1.png --repair edited_r1.png \
      --inherit round1=mask_r1.png \
      --ledger ledger.json --base-version v0 --new-version v1 --round 1

Exit code 0 when the final (possibly repaired) image passes all gates, else 1.
"""

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import png_lite  # noqa: E402
import make_masks  # noqa: E402


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def diff_metrics(base, cand, mask, tolerance):
    """Return per-pixel diff stats, split by mask, plus a heatmap Raster."""
    n = base.w * base.h
    stats = {
        "outside": {"pixels": 0, "changed": 0, "max_delta": 0, "abs_sum": 0},
        "inside": {"pixels": 0, "changed": 0, "max_delta": 0, "abs_sum": 0},
    }
    heat = png_lite.Raster(base.w, base.h)
    changed_map = bytearray(n)  # 1 = inside change, 2 = outside change
    for i in range(n):
        o = i * 4
        br, bg, bb, ba = base.px[o:o + 4]
        cr, cg, cb, ca = cand.px[o:o + 4]
        delta = max(abs(br - cr), abs(bg - cg), abs(bb - cb), abs(ba - ca))
        side = "inside" if mask[i] else "outside"
        st = stats[side]
        st["pixels"] += 1
        st["abs_sum"] += delta
        if delta > st["max_delta"]:
            st["max_delta"] = delta
        if delta > tolerance:
            st["changed"] += 1
            changed_map[i] = 1 if side == "inside" else 2
        # dimmed greyscale backdrop of the base image
        grey = (br * 30 + bg * 59 + bb * 11) // 100
        dim = 150 + grey // 4
        heat.px[o:o + 4] = bytes((dim, dim, dim, 255))
    for i, mark in enumerate(changed_map):
        if mark:
            o = i * 4
            heat.px[o:o + 4] = bytes((30, 160, 60, 255)) if mark == 1 \
                else bytes((220, 30, 30, 255))
    for side in stats:
        st = stats[side]
        st["changed_ratio"] = round(st["changed"] / st["pixels"], 8) if st["pixels"] else 0.0
        st["mae"] = round(st["abs_sum"] / st["pixels"], 4) if st["pixels"] else 0.0
        del st["abs_sum"]
    return stats, heat, changed_map


def repair_image(base, cand, mask):
    out = base.copy()
    for i in range(base.w * base.h):
        if mask[i]:
            o = i * 4
            out.px[o:o + 4] = cand.px[o:o + 4]
    return out


def inside_distance(mask, w, h):
    """Approximate chamfer distance (in pixels) from each inside pixel to the
    nearest outside pixel. Outside pixels have distance 0."""
    big = w + h + 1
    dist = [0 if not mask[i] else big for i in range(w * h)]
    for y in range(h):  # forward pass
        for x in range(w):
            i = y * w + x
            if not mask[i]:
                continue
            d = dist[i]
            if x and dist[i - 1] + 1 < d:
                d = dist[i - 1] + 1
            if y and dist[i - w] + 1 < d:
                d = dist[i - w] + 1
            if x and y and dist[i - w - 1] + 1 < d:
                d = dist[i - w - 1] + 1
            if x + 1 < w and y and dist[i - w + 1] + 1 < d:
                d = dist[i - w + 1] + 1
            dist[i] = d
    for y in range(h - 1, -1, -1):  # backward pass
        for x in range(w - 1, -1, -1):
            i = y * w + x
            if not mask[i]:
                continue
            d = dist[i]
            if x + 1 < w and dist[i + 1] + 1 < d:
                d = dist[i + 1] + 1
            if y + 1 < h and dist[i + w] + 1 < d:
                d = dist[i + w] + 1
            if x + 1 < w and y + 1 < h and dist[i + w + 1] + 1 < d:
                d = dist[i + w + 1] + 1
            if x and y + 1 < h and dist[i + w - 1] + 1 < d:
                d = dist[i + w - 1] + 1
            dist[i] = d
    return dist


def repair_image_feathered(base, cand, mask, feather):
    """Paste-back repair with an INWARD feather: the blend ramp lives entirely
    inside the target mask (alpha 0 at the boundary -> base, 1 deep inside ->
    candidate), so every outside pixel stays bit-identical to the base while
    the visible hard cut at the mask edge is removed."""
    if feather <= 0:
        return repair_image(base, cand, mask)
    dist = inside_distance(mask, base.w, base.h)
    out = base.copy()
    for i in range(base.w * base.h):
        if not mask[i]:
            continue
        o = i * 4
        alpha = min(1.0, dist[i] / float(feather))
        for k in range(4):
            out.px[o + k] = int(base.px[o + k] * (1 - alpha)
                                + cand.px[o + k] * alpha + 0.5)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None,
                    help="base version image; omit to resolve --base-version via --ledger")
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--mask", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--heatmap", default=None)
    ap.add_argument("--repair", default=None, help="write repaired image here")
    ap.add_argument("--feather", type=int, default=0,
                    help="inward feather width (px) for the repair blend; "
                         "outside-target pixels stay bit-exact (default 0)")
    ap.add_argument("--tolerance", type=int, default=2,
                    help="per-channel delta counted as a change (default 2)")
    ap.add_argument("--max-outside-pixels", type=int, default=0,
                    help="allowed changed pixels outside target (default 0)")
    ap.add_argument("--min-inside-pixels", type=int, default=1,
                    help="minimum changed pixels inside target (default 1)")
    ap.add_argument("--inherit", action="append", default=[],
                    help="NAME=MASK.png of an earlier round for inheritance attribution")
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--base-version", default=None)
    ap.add_argument("--new-version", default=None)
    ap.add_argument("--round", type=int, default=None)
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)

    base_path = args.base
    ledger_data = None
    if args.ledger:
        with open(args.ledger, "r", encoding="utf-8") as fh:
            ledger_data = json.load(fh)
    if args.base_version and ledger_data is not None:
        entry = next((v for v in ledger_data.get("versions", [])
                      if v["id"] == args.base_version), None)
        if entry is None:
            print(json.dumps({"ok": False, "error": "unknown base version",
                              "base_version": args.base_version,
                              "known": [v["id"] for v in ledger_data.get("versions", [])]}))
            return 2
        if base_path is None:
            base_path = entry["file"]
        elif sha256_file(base_path) != entry["sha256"]:
            print(json.dumps({"ok": False, "error": "base file does not match "
                              "the ledger hash of " + args.base_version,
                              "expected_sha256": entry["sha256"],
                              "file": os.path.abspath(base_path)}))
            return 2
    if base_path is None:
        print(json.dumps({"ok": False, "error": "need --base, or --ledger with "
                          "--base-version to resolve it"}))
        return 2

    base = png_lite.read_png(base_path)
    cand = png_lite.read_png(args.candidate)
    if (base.w, base.h) != (cand.w, cand.h):
        print(json.dumps({"ok": False, "error": "canvas mismatch",
                          "base": [base.w, base.h], "candidate": [cand.w, cand.h]}))
        return 1
    mask = make_masks.read_mask_png(args.mask, base.w, base.h)

    raw_stats, heat, changed_map = diff_metrics(base, cand, mask, args.tolerance)
    if args.heatmap:
        png_lite.write_png(args.heatmap, heat)

    inherit_report = []
    for item in args.inherit:
        if "=" not in item:
            continue
        name, mpath = item.split("=", 1)
        other = make_masks.read_mask_png(mpath, base.w, base.h)
        violations = 0
        for i in range(base.w * base.h):
            if other[i] and not mask[i] and changed_map[i]:
                violations += 1
        inherit_report.append({"earlier_round": name,
                               "drifted_pixels_in_raw_candidate": violations})

    raw_protection = raw_stats["outside"]["changed"] <= args.max_outside_pixels
    raw_effect = raw_stats["inside"]["changed"] >= args.min_inside_pixels
    raw_inherit = all(r["drifted_pixels_in_raw_candidate"] == 0 for r in inherit_report)

    report = {
        "schema": "edit-chain/audit/v1",
        "base": os.path.abspath(base_path),
        "candidate": os.path.abspath(args.candidate),
        "mask": os.path.abspath(args.mask),
        "tolerance": args.tolerance,
        "raw_candidate": {
            "metrics": raw_stats,
            "protection_pass": raw_protection,
            "edit_applied": raw_effect,
            "inheritance_pass": raw_inherit,
            "inheritance_detail": inherit_report,
        },
        "note": args.note,
    }
    final_path = args.candidate
    final_pass = raw_protection and raw_effect and raw_inherit

    if args.repair:
        fixed = repair_image_feathered(base, cand, mask, args.feather)
        png_lite.write_png(args.repair, fixed)
        stats2, _h2, _c2 = diff_metrics(base, fixed, mask, args.tolerance)
        protection2 = stats2["outside"]["changed"] <= args.max_outside_pixels
        effect2 = stats2["inside"]["changed"] >= args.min_inside_pixels
        report["repaired"] = {
            "file": os.path.abspath(args.repair),
            "feather_px": args.feather,
            "metrics": stats2,
            "protection_pass": protection2,
            "edit_applied": effect2,
            "inheritance_pass": True,
            "sha256": sha256_file(args.repair),
        }
        final_path = args.repair
        final_pass = protection2 and effect2

    report["final"] = {"file": os.path.abspath(final_path), "pass": final_pass}

    if final_pass and args.ledger and args.new_version:
        ledger = ledger_data
        ledger["versions"].append({
            "id": args.new_version,
            "file": os.path.abspath(final_path),
            "sha256": sha256_file(final_path),
            "parent": args.base_version,
            "round": args.round,
            "status": "confirmed",
            "note": args.note or "passed pixel audit",
        })
        ledger["head"] = args.new_version
        ledger.setdefault("audits", []).append({
            "round": args.round, "report": os.path.abspath(args.report),
            "raw_candidate_pass": bool(report["raw_candidate"]["protection_pass"]
                                         and report["raw_candidate"]["edit_applied"]
                                         and report["raw_candidate"]["inheritance_pass"]),
            "repair_used": bool(args.repair),
        })
        with open(args.ledger, "w", encoding="utf-8") as fh:
            json.dump(ledger, fh, ensure_ascii=False, indent=2)
        report["registered_version"] = args.new_version

    with open(args.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": final_pass,
                      "raw_protection_pass": raw_protection,
                      "raw_edit_applied": raw_effect,
                      "raw_inheritance_pass": raw_inherit,
                      "outside_changed_raw": raw_stats["outside"]["changed"],
                      "inside_changed_raw": raw_stats["inside"]["changed"],
                      "final": final_path,
                      "registered_version": report.get("registered_version")},
                     ensure_ascii=False))
    return 0 if final_pass else 1


if __name__ == "__main__":
    sys.exit(main())
