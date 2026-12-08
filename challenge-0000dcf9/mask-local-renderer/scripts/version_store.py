#!/usr/bin/env python3
"""version_store.py -- content-addressed version chain for mask-local-renderer.

Versions are immutable PNG files named by their sha256 prefix; the chain
records which version each round was based on, which operator produced it and
which version it became. Selecting the wrong base is a detectable error, not a
silent regression.

Commands:
  init     --store DIR --base BASE.png [--case case.json]
  resolve  --store DIR --ref head | v0 | rN | <id>   # prints file path
  commit   --store DIR --round N --image OUT.png --op OP --params-file P
           [--base-ref head] [--note TEXT]
  verify   --store DIR   # re-hash every version, check parent links
"""

import argparse
import hashlib
import json
import os
import shutil
import sys


def _digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _chain_path(store):
    return os.path.join(store, "chain.json")


def _load_chain(store):
    with open(_chain_path(store), "r", encoding="utf-8") as fh:
        return json.load(fh)


def _save_chain(store, chain):
    with open(_chain_path(store), "w", encoding="utf-8") as fh:
        json.dump(chain, fh, ensure_ascii=False, indent=2)


def _find(chain, ref):
    if ref in (None, "head"):
        ref = chain.get("head")
    for entry in chain["entries"]:
        if entry["id"] == ref or entry["version"] == ref:
            return entry
        if ref.startswith("round:") and entry["round"] == int(ref.split(":", 1)[1]):
            return entry
    raise SystemExit("ERROR: unknown version ref %r; known: %s"
                     % (ref, [e["version"] for e in chain["entries"]]))


def cmd_init(args):
    os.makedirs(os.path.join(args.store, "versions"), exist_ok=True)
    digest = _digest(args.base)
    vid = digest[:16]
    dst = os.path.join(args.store, "versions", vid + ".png")
    shutil.copyfile(args.base, dst)
    case_id = None
    if args.case and os.path.isfile(args.case):
        with open(args.case, "r", encoding="utf-8") as fh:
            case_id = json.load(fh).get("case_id")
    chain = {"schema": "local-render/chain/v1", "case_id": case_id,
             "entries": [{"version": "v0", "id": vid, "sha256": digest,
                          "file": os.path.relpath(dst, args.store),
                          "parent": None, "round": 0, "op": "input",
                          "note": "base image as delivered"}],
             "head": vid}
    _save_chain(args.store, chain)
    print(json.dumps({"ok": True, "v0": vid, "file": dst}))
    return 0


def cmd_resolve(args):
    chain = _load_chain(args.store)
    entry = _find(chain, args.ref)
    print(json.dumps({"ok": True, "version": entry["version"], "id": entry["id"],
                      "file": os.path.join(args.store, entry["file"])}))
    return 0


def cmd_commit(args):
    chain = _load_chain(args.store)
    base = _find(chain, args.base_ref)
    digest = _digest(args.image)
    vid = digest[:16]
    dst = os.path.join(args.store, "versions", vid + ".png")
    if not os.path.exists(dst):
        shutil.copyfile(args.image, dst)
    entry = {"version": "r%d" % args.round, "id": vid, "sha256": digest,
             "file": os.path.relpath(dst, args.store), "parent": base["id"],
             "parent_version": base["version"], "round": args.round,
             "op": args.op, "note": args.note or ""}
    if args.params_file and os.path.isfile(args.params_file):
        with open(args.params_file, "r", encoding="utf-8") as fh:
            entry["params"] = json.load(fh)
    chain["entries"].append(entry)
    chain["head"] = vid
    _save_chain(args.store, chain)
    print(json.dumps({"ok": True, "version": entry["version"], "id": vid,
                      "parent": base["version"]}))
    return 0


def cmd_verify(args):
    chain = _load_chain(args.store)
    ids = {e["id"] for e in chain["entries"]}
    problems = []
    for entry in chain["entries"]:
        path = os.path.join(args.store, entry["file"])
        if not os.path.isfile(path):
            problems.append("missing file for %s" % entry["version"])
            continue
        if _digest(path)[:16] != entry["id"]:
            problems.append("content hash mismatch for %s" % entry["version"])
        if entry["parent"] is not None and entry["parent"] not in ids:
            problems.append("dangling parent for %s" % entry["version"])
    print(json.dumps({"ok": not problems, "entries": len(chain["entries"]),
                      "problems": problems}))
    return 0 if not problems else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--store", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--case", default=None)
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("resolve")
    p.add_argument("--store", required=True)
    p.add_argument("--ref", default="head")
    p.set_defaults(fn=cmd_resolve)
    p = sub.add_parser("commit")
    p.add_argument("--store", required=True)
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--image", required=True)
    p.add_argument("--op", required=True)
    p.add_argument("--params-file", default=None)
    p.add_argument("--base-ref", default="head")
    p.add_argument("--note", default="")
    p.set_defaults(fn=cmd_commit)
    p = sub.add_parser("verify")
    p.add_argument("--store", required=True)
    p.set_defaults(fn=cmd_verify)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
