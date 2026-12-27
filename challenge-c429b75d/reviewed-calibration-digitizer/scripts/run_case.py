#!/usr/bin/env python3
"""Platform adapter for /input/case.json and /app/work, /app/output."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from digitize import default_result, dump_json, load_json


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def referenced(value: object, suffixes: set[str]) -> Path | None:
    if isinstance(value, dict):
        for item in value.values():
            found = referenced(item, suffixes)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = referenced(item, suffixes)
            if found:
                return found
    elif isinstance(value, str) and Path(value).suffix.lower() in suffixes:
        return Path(value)
    return None


def resolve(path: Path | None, input_dir: Path) -> Path | None:
    if path is None:
        return None
    choices = [path] if path.is_absolute() else [input_dir / path, input_dir / path.name]
    return next((item.resolve() for item in choices if item.is_file()), None)


def discover(input_dir: Path, case: dict) -> tuple[Path, Path]:
    image = resolve(referenced(case, IMAGE_SUFFIXES), input_dir)
    meta = resolve(referenced(case, {".json"}), input_dir)
    if meta is None or meta.name == "case.json":
        found = sorted(input_dir.rglob("meta.json"))
        meta = found[0] if len(found) == 1 else None
    if image is None:
        found = sorted(path for path in input_dir.rglob("*") if path.suffix.lower() in IMAGE_SUFFIXES)
        image = found[0] if len(found) == 1 else None
    if image is None or meta is None:
        raise ValueError("need one unambiguous PNG/JPG image and meta.json under input directory")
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
        raise ValueError("case.json must contain non-empty case_id")
    dump_json(args.out / "result.json", default_result(case, "partial", error="input discovery in progress"))
    try:
        image, meta_path = discover(args.input_dir.resolve(), case)
        original = load_json(meta_path)
        if not isinstance(original, dict):
            raise ValueError("meta.json must be an object")
        merged = {**original, **case}
        merged_path = args.work / "meta.with-case.json"
        dump_json(merged_path, merged)
        # Copy sibling contract/calibration next to merged metadata so direct entry semantics match.
        for name in ("case.json", "output_contract.json", "calibration.reviewed.json"):
            source = meta_path.with_name(name)
            if source.is_file() and source.resolve() != merged_path.resolve():
                (args.work / name).write_bytes(source.read_bytes())
        dump_json(args.work / "input_provenance.json", {"case": str(args.case), "image": str(image), "meta": str(meta_path)})
        root = Path(__file__).resolve().parents[1] / "digitize.py"
        return subprocess.run([sys.executable, str(root), str(image), str(merged_path), str(args.out)], check=False).returncode
    except Exception as exc:
        dump_json(args.out / "result.json", default_result(case, "failed", error=f"{type(exc).__name__}: {exc}"))
        print(f"run_case.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
