#!/usr/bin/env python3
"""Validate delivery constraints and generated evidence without network access."""

import ast
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_DIRS = {".git", "venv", "node_modules", "__pycache__", "dist", "build", "out"}
ALLOWED_SUFFIXES = {".md", ".json", ".jsonl", ".py", ".txt", ".layout"}
STDLIB_IMPORTS = {
    "argparse", "ast", "copy", "datetime", "hashlib", "json", "os", "pathlib",
    "re", "shutil", "subprocess", "sys", "tempfile", "unittest", "release_compiler",
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    errors = []
    files = []
    total_bytes = 0
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if path.is_symlink():
            errors.append(f"symbolic link forbidden: {rel}")
            continue
        if any(part in FORBIDDEN_DIRS for part in rel.parts):
            errors.append(f"forbidden directory or cache: {rel}")
        if path.is_dir():
            continue
        files.append(path)
        size = path.stat().st_size
        total_bytes += size
        if size > 500 * 1024:
            errors.append(f"file exceeds 500KB: {rel}")
        if path.suffix not in ALLOWED_SUFFIXES and path.name != ".layout":
            errors.append(f"non-text or unapproved suffix: {rel}")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"binary or non-UTF-8 file: {rel}")
            continue
        if "\x00" in text:
            errors.append(f"binary NUL found: {rel}")
        if path.name.lower().startswith("readme"):
            errors.append(f"README forbidden: {rel}")
    if len(files) > 50:
        errors.append(f"too many files: {len(files)}")
    if total_bytes > 2 * 1024 * 1024:
        errors.append(f"bundle exceeds 2MB: {total_bytes}")

    for required in ("SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt"):
        if not (ROOT / required).is_file():
            errors.append(f"missing root file: {required}")
    skill_path = ROOT / "SKILL.md"
    if skill_path.is_file():
        skill = skill_path.read_text(encoding="utf-8")
        match = re.match(r"\A---\n(.*?)\n---\n", skill, re.DOTALL)
        if not match:
            errors.append("SKILL.md lacks YAML frontmatter")
        else:
            keys = [line.split(":", 1)[0].strip() for line in match.group(1).splitlines() if line and not line.startswith(" ")]
            if set(keys) != {"name", "description"} or len(keys) != 2:
                errors.append(f"SKILL frontmatter must contain only name/description: {keys}")
        for token in ("/input", "/app/work", "/app/output", "result.json", "C01", "C02", "C03"):
            if token not in skill:
                errors.append(f"SKILL missing required operational token: {token}")
    submission = ROOT / "SUBMISSION.md"
    if submission.is_file():
        headings = re.findall(r"^# (.+)$", submission.read_text(encoding="utf-8"), re.MULTILINE)
        if headings != ["好任务", "好作品", "好效果"]:
            errors.append(f"SUBMISSION H1 headings invalid: {headings}")

    for script in (ROOT / "scripts").glob("*.py"):
        tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name not in STDLIB_IMPORTS:
                    errors.append(f"non-standard or unexpected import {name} in {script.relative_to(ROOT)}")

    try:
        final_input = load(ROOT / "outputs/final/input.json")
        final_result = load(ROOT / "outputs/final/result.json")
        final_terms = load(ROOT / "outputs/final/terms.json")
        final_evidence = load(ROOT / "outputs/final/evidence.json")
        final_sources = load(ROOT / "outputs/final/sources.json")
        if set(final_input["output_contract"]) - set(final_result):
            errors.append("final result omitted output_contract fields")
        if final_result["case_id"] != final_input["case_id"] or final_result["status"] != "complete":
            errors.append("final case_id/status mismatch")
        if len(final_terms) != 8 or len(final_evidence) != 6 or len(final_sources) != 3:
            errors.append("unexpected final real terminology/evidence/source counts")
        by_source = {row["source_id"]: row for row in final_sources}
        for evidence in final_evidence:
            source = by_source[evidence["source_id"]]
            if source["synthetic"]:
                errors.append("real final release contains synthetic source")
            doi = source["doi"].lower()
            materials = [m for m in final_input["raw_materials"] if m.get("source_hint", {}).get("doi", "").lower().replace("https://doi.org/", "") == doi]
            if not materials or not any(evidence["quote"] in m["text"] for m in materials):
                errors.append(f"final evidence quote not reproducible: {evidence['evidence_id']}")
        summary = (ROOT / "outputs/final/summary.md").read_text(encoding="utf-8")
        if "自动测试结论：**PASS**；共 16 项，16 通过，0 失败。" not in summary:
            errors.append("summary does not show the expected real 16/16 test result")
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"generated artifact validation failed: {exc}")

    print(json.dumps({"status": "pass" if not errors else "fail", "file_count": len(files), "total_bytes": total_bytes, "max_file_bytes": max((p.stat().st_size for p in files), default=0), "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
