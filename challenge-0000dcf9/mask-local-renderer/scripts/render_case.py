#!/usr/bin/env python3
"""render_case.py -- execute a multi-round edit plan against the version store.

Plan format (references/edit-operators.md has the operator reference):
{
  "schema": "local-render/plan/v1",
  "case_id": "…",
  "rounds": [
    {"round": 1, "base": "v0",            # or "head" / "r2" / round:N / id
     "op": "recolor", "params": {"region": …, "target_rgb": …},
     "label": "recolor vessel"}
  ]
}

For every round the runner resolves the base version, applies the operator,
self-verifies protection (zero-coverage pixels bit-identical), commits the
result into the content-addressed store and renders a base/result comparison
sheet. A failing round stops the run with a non-zero exit code; already
confirmed rounds stay untouched in the store.

Usage:
  python3 render_case.py --store /app/work/store --plan /app/work/plan.json \
      --work /app/work
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rasterkit as rk  # noqa: E402
import local_edit  # noqa: E402
import version_store  # noqa: E402

# ---- 3x5 bitmap font for comparison labels (subset: letters/digits/-/space) --
_F = {
    "A": "010 101 111 101 101", "B": "110 101 110 101 110",
    "C": "011 100 100 100 011", "D": "110 101 101 101 110",
    "E": "111 100 110 100 111", "F": "111 100 110 100 100",
    "G": "011 100 101 101 011", "H": "101 101 111 101 101",
    "I": "111 010 010 010 111", "J": "001 001 001 101 010",
    "K": "101 101 110 101 101", "L": "100 100 100 100 111",
    "M": "101 111 111 101 101", "N": "101 111 111 111 101",
    "O": "010 101 101 101 010", "P": "110 101 110 100 100",
    "Q": "010 101 101 111 011", "R": "110 101 110 101 101",
    "S": "011 100 010 001 110", "T": "111 010 010 010 010",
    "U": "101 101 101 101 111", "V": "101 101 101 101 010",
    "W": "101 101 111 111 101", "X": "101 101 010 101 101",
    "Y": "101 101 010 010 010", "Z": "111 001 010 100 111",
    "0": "111 101 101 101 111", "1": "010 110 010 010 111",
    "2": "110 001 010 100 111", "3": "111 001 011 001 111",
    "4": "101 101 111 001 001", "5": "111 100 110 001 110",
    "6": "111 100 111 101 111", "7": "111 001 001 010 010",
    "8": "111 101 111 101 111", "9": "111 101 111 001 111",
    "-": "000 000 111 000 000", " ": "000 000 000 000 000",
}


def label(img, x0, y0, text, rgb=(30, 30, 30), scale=2):
    for ch in text.upper():
        glyph = _F.get(ch, _F[" "]).split()
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    for sy in range(scale):
                        for sx in range(scale):
                            xx, yy = x0 + gx * scale + sx, y0 + gy * scale + sy
                            if 0 <= xx < img.w and 0 <= yy < img.h:
                                img.set_pixel(xx, yy, rgb + (255,))
        x0 += 4 * scale


def comparison(base, out, text_base, text_out):
    w, h = base.w, base.h
    bar, gap, margin = 20, 6, 10
    sheet = rk.Image(w * 2 + gap + margin * 2, h + bar + margin * 2)
    for i in range(len(sheet.px)):
        sheet.px[i] = 255
    for y in range(h):
        for x in range(w):
            sheet.set_pixel(margin + x, margin + bar + y, base.pixel(x, y))
            sheet.set_pixel(margin + w + gap + x, margin + bar + y, out.pixel(x, y))
    label(sheet, margin, margin, text_base)
    label(sheet, margin + w + gap, margin, text_out)
    return sheet


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--store", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args(argv)

    with open(args.plan, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    for sub in ("rounds", "reports", "comparisons"):
        os.makedirs(os.path.join(args.work, sub), exist_ok=True)

    chain = version_store._load_chain(args.store)
    summaries = []
    for rnd in plan["rounds"]:
        n = int(rnd["round"])
        base_entry = version_store._find(chain, rnd.get("base", "head"))
        base_path = os.path.join(args.store, base_entry["file"])
        base_img = rk.load(base_path)
        out_img, cov = local_edit.apply_op(base_img, rnd["op"], rnd["params"])
        out_path = os.path.join(args.work, "rounds", "round_%d.png" % n)
        rk.save(out_path, out_img)
        check = rk.load(out_path)
        metrics = local_edit.self_verify(base_img, check, cov)
        if metrics["outside_changed"] != 0:
            print(json.dumps({"ok": False, "round": n,
                              "error": "protection violated outside region",
                              "outside_changed": metrics["outside_changed"]}))
            return 1
        params_path = os.path.join(args.work, "rounds", "params_r%d.json" % n)
        with open(params_path, "w", encoding="utf-8") as fh:
            json.dump(rnd["params"], fh, ensure_ascii=False, indent=2)
        version_store.cmd_commit(argparse.Namespace(
            store=args.store, round=n, image=out_path, op=rnd["op"],
            params_file=params_path, base_ref=base_entry["id"],
            note=rnd.get("label", "")))
        chain = version_store._load_chain(args.store)
        new_entry = chain["entries"][-1]
        report = {
            "round": n, "op": rnd["op"], "base_version": base_entry["version"],
            "base_id": base_entry["id"], "new_version": new_entry["version"],
            "new_id": new_entry["id"], "protection": metrics,
            "region_bbox": local_edit._cov_bbox(cov, base_img.w, base_img.h),
            "label": rnd.get("label", ""),
        }
        with open(os.path.join(args.work, "reports", "round_%d.json" % n),
                  "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        sheet = comparison(base_img, check, "BASE " + base_entry["version"],
                           "R%d %s" % (n, rnd["op"]))
        rk.save(os.path.join(args.work, "comparisons", "round_%d.png" % n), sheet)
        summaries.append({"round": n, "version": new_entry["version"],
                          "outside_changed": metrics["outside_changed"],
                          "inside_changed": metrics["inside_changed"]})
        print(json.dumps(summaries[-1], ensure_ascii=False))
    print(json.dumps({"ok": True, "rounds": len(summaries), "head": chain["head"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
