#!/usr/bin/env python3
"""Platform adapter for /input/case.json, /app/work and /app/output."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from contract import result_document
from digitize import dump_json, load_json


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def referenced_file(value: object, suffixes: set[str]) -> Path | None:
    if isinstance(value, dict):
        for item in value.values():
            found = referenced_file(item, suffixes)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = referenced_file(item, suffixes)
            if found:
                return found
    elif isinstance(value, str) and Path(value).suffix.lower() in suffixes:
        return Path(value)
    return None


def resolve(reference: Path | None, input_dir: Path) -> Path | None:
    if reference is None:
        return None
    candidates = [reference] if reference.is_absolute() else [input_dir / reference, input_dir / reference.name]
    return next((path.resolve() for path in candidates if path.is_file()), None)


def discover(input_dir: Path, case: dict) -> tuple[Path, Path]:
    image = resolve(referenced_file(case, IMAGE_SUFFIXES), input_dir)
    meta = resolve(referenced_file(case, {".json"}), input_dir)
    if meta is None or meta.name == "case.json":
        candidates = sorted(input_dir.rglob("meta.json"))
        meta = candidates[0] if len(candidates) == 1 else None
    if image is None:
        candidates = sorted(path for path in input_dir.rglob("*") if path.suffix.lower() in IMAGE_SUFFIXES)
        image = candidates[0] if len(candidates) == 1 else None
    if image is None or meta is None:
        raise ValueError("need one unambiguous PNG/JPG image and meta.json under the input directory")
    return image, meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    case = load_json(args.case)
    if not isinstance(case, dict) or not case.get("case_id"):
        raise ValueError("case.json must contain a non-empty case_id")
    dump_json(args.out / "result.json", result_document(case, "partial", "input discovery in progress"))
    try:
        image, meta_path = discover(args.input_dir.resolve(), case)
        original_meta = load_json(meta_path)
        if not isinstance(original_meta, dict):
            raise ValueError("meta.json must contain an object")
        merged = {**original_meta, **case}
        merged_meta = args.work / "meta.with_case.json"
        dump_json(merged_meta, merged)
        dump_json(args.work / "input_provenance.json", {"image": str(image), "meta": str(meta_path), "case_id": case["case_id"]})
        command = [sys.executable, str(Path(__file__).with_name("digitize.py")), str(image), str(merged_meta), str(args.out)]
        return subprocess.run(command, check=False).returncode
    except Exception as exc:
        dump_json(args.out / "result.json", result_document(case, "failed", f"{type(exc).__name__}: {exc}"))
        print(f"run_case.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
