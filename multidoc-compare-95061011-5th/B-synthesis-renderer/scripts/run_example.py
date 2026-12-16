#!/usr/bin/env python3
"""Run the declared SYNTHETIC example end to end using only the standard library."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, Iterable


def citations(value: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(value, dict):
        if {"quote", "source_document_id", "paragraph_id"}.issubset(value):
            yield value
        for child in value.values():
            yield from citations(child)
    elif isinstance(value, list):
        for child in value:
            yield from citations(child)


def audit_synthetic_sources(examples: Path) -> int:
    workorder = json.loads((examples / "comparison-workorder.json").read_text(encoding="utf-8"))
    synthesis = json.loads((examples / "synthesis.json").read_text(encoding="utf-8"))
    sources = {}
    for document in workorder["documents"]:
        path = examples / document["path"]
        sources[document["document_id"]] = path.read_text(encoding="utf-8")
    failures = []
    seen = set()
    for citation in citations(synthesis):
        # A citation object is visited once at itself; descendants are scalars.
        marker = id(citation)
        if marker in seen:
            continue
        seen.add(marker)
        source = sources.get(citation["source_document_id"], "")
        if citation["quote"] not in source:
            failures.append(f"quote not found: {citation['source_document_id']} / {citation['paragraph_id']}")
        if citation["paragraph_id"] not in source:
            failures.append(f"paragraph not found: {citation['source_document_id']} / {citation['paragraph_id']}")
    if failures:
        for failure in failures:
            print("SYNTHETIC source audit: " + failure, file=sys.stderr)
        raise SystemExit(1)
    return len(seen)


def main() -> None:
    skill_dir = Path(__file__).resolve().parent.parent
    examples = skill_dir / "examples"
    parser = argparse.ArgumentParser(description="Regenerate all outputs for the explicitly SYNTHETIC three-paper example.")
    parser.add_argument("--output-dir", default=str(examples / "output"), help="Destination; defaults to examples/output")
    args = parser.parse_args()
    count = audit_synthetic_sources(examples)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    command = [
        sys.executable,
        "-B",
        str(skill_dir / "scripts" / "render_synthesis.py"),
        "--case",
        str(examples / "case.json"),
        "--workorder",
        str(examples / "comparison-workorder.json"),
        "--synthesis",
        str(examples / "synthesis.json"),
        "--output-dir",
        args.output_dir,
    ]
    completed = subprocess.run(command, env=env, check=False)
    if completed.returncode:
        raise SystemExit(completed.returncode)
    expected = ["comparison.html", "comparison-matrix.md", "review-queue.md", "evidence-index.json", "result.json"]
    missing = [name for name in expected if not (Path(args.output_dir) / name).is_file()]
    if missing:
        print("Missing outputs: " + ", ".join(missing), file=sys.stderr)
        raise SystemExit(4)
    result = json.loads((Path(args.output_dir) / "result.json").read_text(encoding="utf-8"))
    print(json.dumps({"synthetic_source_citations_checked": count, "outputs": expected, "result_status": result["status"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
