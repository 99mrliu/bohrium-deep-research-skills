#!/usr/bin/env python3
"""Execute one platform case with early partial output and dynamic result fields."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from digitize import read_json, write_json
from result_contract import make_result


def nested_paths(value: object, suffixes: set[str]):
    if isinstance(value, dict):
        for child in value.values():
            yield from nested_paths(child, suffixes)
    elif isinstance(value, list):
        for child in value:
            yield from nested_paths(child, suffixes)
    elif isinstance(value, str) and Path(value).suffix.lower() in suffixes:
        yield Path(value)


def locate(reference: Path | None, root: Path) -> Path | None:
    if reference is None:
        return None
    options = [reference] if reference.is_absolute() else [root / reference, root / reference.name]
    return next((option.resolve() for option in options if option.is_file()), None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    case = read_json(args.case)
    if not isinstance(case, dict) or not case.get("case_id"):
        raise ValueError("case.json requires case_id")
    write_json(args.out / "result.json", make_result(case, "partial", "awaiting input discovery"))
    try:
        root = args.input_dir.resolve()
        image = locate(next(nested_paths(case, {".png", ".jpg", ".jpeg"}), None), root)
        meta = locate(next(nested_paths(case, {".json"}), None), root)
        if meta is None or meta.name == "case.json":
            choices = sorted(root.rglob("meta.json"))
            meta = choices[0] if len(choices) == 1 else None
        if image is None:
            choices = sorted(path for path in root.rglob("*") if path.suffix.lower() in {".png", ".jpg", ".jpeg"})
            image = choices[0] if len(choices) == 1 else None
        if image is None or meta is None:
            raise ValueError("could not uniquely identify chart image and meta.json")
        original = read_json(meta)
        if not isinstance(original, dict):
            raise ValueError("meta.json must be an object")
        merged = {**original, **case}
        runtime_meta = args.work / "runtime_meta.json"
        write_json(runtime_meta, merged)
        write_json(args.work / "resolved_inputs.json", {"case_id": case["case_id"], "image": str(image), "meta": str(meta)})
        process = subprocess.run([sys.executable, str(Path(__file__).with_name("digitize.py")),
                                  str(image), str(runtime_meta), str(args.out)], check=False)
        return process.returncode
    except Exception as exc:
        write_json(args.out / "result.json", make_result(case, "failed", f"{type(exc).__name__}: {exc}"))
        print(f"run_case.py: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
