#!/usr/bin/env python3
"""Audit intent-constrained changes between two LaTeX source trees.

Standard library only. The auditor checks scientific-object changes; it does not
prove scientific truth or replace compilation and human review.
"""
from __future__ import annotations

import argparse
import collections
import difflib
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

MATH_ENVS = ("equation", "equation*", "align", "align*", "gather", "gather*",
              "multline", "multline*", "eqnarray", "eqnarray*", "displaymath")
TABLE_ENVS = ("tabular", "tabular*", "tabularx", "longtable", "array")
NUMBER_RE = re.compile(r"(?<![A-Za-z\\])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?%?")
IGNORED_DIRS = {".git", "__pycache__", "node_modules", "venv", ".venv", "build", "out"}
SOURCE_SUFFIXES = {".tex", ".bib", ".cls", ".sty", ".bst", ".def", ".cfg", ".clo",
                   ".fd", ".enc", ".md", ".txt", ".csv", ".json", ".yaml", ".yml"}
BINARY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".eps", ".gif", ".svg"}
BUILD_SCHEMA = "latex-semantic-guard/build-receipt-v2"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def strip_comments(text: str) -> str:
    lines = []
    for line in text.splitlines(keepends=True):
        cut = len(line)
        for match in re.finditer("%", line):
            if len(re.search(r"\\*$", line[:match.start()]).group(0)) % 2 == 0:
                cut = match.start()
                break
        ending = "\n" if line.endswith("\n") else ""
        lines.append(line[:cut].rstrip("\r\n") + ending)
    return "".join(lines)


def line_at(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_tree_sha256(path: Path) -> str:
    """Hash relative paths and bytes; shared with latex_compile.py receipts."""
    if path.is_file():
        return sha256(path)
    digest = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file() and not p.is_symlink()
                       and not any(part in IGNORED_DIRS for part in p.relative_to(path).parts)):
        digest.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
        digest.update(bytes.fromhex(sha256(item)))
    return digest.hexdigest()


def consume_group(text: str, pos: int, opening: str, closing: str, required: bool) -> int:
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if pos >= len(text) or text[pos] != opening:
        if required:
            return pos
        return pos
    depth = 1
    pos += 1
    while pos < len(text) and depth:
        if text[pos] == opening and text[pos - 1] != "\\":
            depth += 1
        elif text[pos] == closing and text[pos - 1] != "\\":
            depth -= 1
        pos += 1
    return pos


def environment_body_start(text: str, pos: int, env: str) -> int:
    return environment_arguments(text, pos, env)[0]


def environment_arguments(text: str, pos: int, env: str) -> tuple[int, str]:
    signatures = {
        "tabularx": (("{", "}", True), ("[", "]", False), ("{", "}", True)),
        "tabular*": (("{", "}", True), ("[", "]", False), ("{", "}", True)),
        "tabular": (("[", "]", False), ("{", "}", True)),
        "longtable": (("[", "]", False), ("{", "}", True)),
        "array": (("[", "]", False), ("{", "}", True)),
    }
    parts = []
    for opening, closing, required in signatures.get(env, ()):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        start = pos
        pos = consume_group(text, pos, opening, closing, required)
        parts.append(text[start:pos])
    return pos, re.sub(r"\s+", "", "".join(parts))


def environment_spans(text: str, names: tuple[str, ...]):
    pattern = re.compile(r"\\begin\{(" + "|".join(map(re.escape, names)) + r")\}")
    spans = []
    for match in pattern.finditer(text):
        env = match.group(1)
        body_start = environment_body_start(text, match.end(), env)
        end = re.search(r"\\end\{" + re.escape(env) + r"\}", text[body_start:])
        if not end:
            spans.append((match.start(), len(text), env, text[body_start:], body_start))
            continue
        body_end = body_start + end.start()
        spans.append((match.start(), body_start + end.end(), env,
                      text[body_start:body_end], body_start))
    return spans


def mask_spans(text: str, spans) -> str:
    chars = list(text)
    for start, end, *_ in spans:
        for index in range(start, min(end, len(chars))):
            if chars[index] != "\n":
                chars[index] = " "
    return "".join(chars)


def normalize_math(value: str) -> str:
    value = strip_comments(value or "")
    value = re.sub(r"\\(?:left|right|displaystyle|textstyle|scriptstyle|scriptscriptstyle)\b", "", value)
    return re.sub(r"\s+", "", value)


def normalize_cell(value: str) -> str:
    value = strip_comments(value or "")
    value = re.sub(r"\\(?:hline|toprule|midrule|bottomrule|cmidrule(?:\([^)]*\))?(?:\{[^}]*\})?)", "", value)
    previous = None
    while previous != value:
        previous = value
        value = re.sub(r"\\(?:textbf|textit|emph|mathrm|mathbf|mathit|text|ensuremath)\s*\{([^{}]*)\}", r"\1", value)
    value = re.sub(r"\\(?:centering|raggedright|raggedleft|bfseries|itshape)\b", "", value)
    return re.sub(r"\s+", "", value)


def split_unescaped(value: str, delimiter: str) -> list[str]:
    parts, current, escaped = [], [], False
    for char in value:
        if char == delimiter and not escaped:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
        if char == "\\" and not escaped:
            escaped = True
        else:
            escaped = False
    parts.append("".join(current))
    return parts


def table_rows(body: str) -> list[str]:
    rows, current, index = [], [], 0
    while index < len(body):
        if body[index] == "\\" and index + 1 < len(body) and body[index + 1] == "\\":
            rows.append("".join(current))
            current = []
            index += 2
            continue
        current.append(body[index])
        index += 1
    if "".join(current).strip():
        rows.append("".join(current))
    return rows


def braced_arguments(text: str, command_pattern: str) -> list[tuple[str, int]]:
    results = []
    for match in re.finditer(command_pattern, text):
        pos = match.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text) or text[pos] != "{":
            continue
        depth, start = 1, pos + 1
        pos += 1
        while pos < len(text) and depth:
            if text[pos] == "{" and text[pos - 1] != "\\":
                depth += 1
            elif text[pos] == "}" and text[pos - 1] != "\\":
                depth -= 1
            pos += 1
        if depth == 0:
            results.append((text[start:pos - 1].strip(), match.start()))
    return results


def bib_entries(path: Path) -> list[dict]:
    """Extract braced or parenthesized whole entries without evaluating macros."""
    text = strip_comments(read_text(path))
    entries = []
    for match in re.finditer(r"@(\w+)\s*([\{(])\s*([^,\s]+)\s*,", text):
        opening = match.group(2)
        closing = "}" if opening == "{" else ")"
        depth, pos = 1, match.end()
        brace_depth = 0
        in_quote = False
        escaped = False
        while pos < len(text) and depth:
            char = text[pos]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif opening == "{":
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
            elif char == "{":
                brace_depth += 1
            elif char == "}":
                brace_depth = max(0, brace_depth - 1)
            elif not brace_depth and char == '"':
                in_quote = not in_quote
            elif not brace_depth and not in_quote and char == opening:
                depth += 1
            elif not brace_depth and not in_quote and char == closing:
                depth -= 1
            pos += 1
        end = len(text) if depth else pos
        normalized = re.sub(r"\s+", "", text[match.start():end])
        entries.append({"id": match.group(3), "normalized": normalized,
                        "line": line_at(text, match.start())})
    return entries


def project_files(root: Path) -> dict[str, str]:
    files = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root)
        if any(part in IGNORED_DIRS for part in relative.parts):
            continue
        if path.suffix.lower() in SOURCE_SUFFIXES | BINARY_SUFFIXES:
            files[relative.as_posix()] = sha256(path)
    return files


def template_directives(text: str) -> dict[str, list[str]]:
    classes = [re.sub(r"\s+", "", value) for value, _ in
               braced_arguments(text, r"\\documentclass\s*")]
    packages = []
    for match in re.finditer(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\s*\{([^}]*)\}", text):
        packages.extend(key.strip() for key in match.group(1).split(",") if key.strip())
    styles = [re.sub(r"\s+", "", value) for value, _ in
              braced_arguments(text, r"\\bibliographystyle\s*")]
    return {"documentclass": classes, "package": packages, "bibliography_style": styles}


def extract(path: Path) -> dict:
    raw = read_text(path)
    text = strip_comments(raw)
    math_spans = environment_spans(text, MATH_ENVS)
    table_spans = environment_spans(text, TABLE_ENVS)
    maths = [{"id": f"M{index:03d}", "environment": env,
               "normalized": normalize_math(body), "line": line_at(text, start)}
              for index, (start, end, env, body, body_start) in enumerate(math_spans, 1)]
    inline_spans = []
    inline_pattern = re.compile(r"\\\((.*?)\\\)|(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)|\\\[(.*?)\\\]", re.S)
    for index, match in enumerate(inline_pattern.finditer(text), 1):
        value = next(group for group in match.groups() if group is not None)
        inline_spans.append((match.start(), match.end(), "inline_math", value, match.start()))
        maths.append({"id": f"I{index:03d}", "environment": "inline_math",
                      "normalized": normalize_math(value), "line": line_at(text, match.start())})
    tables = []
    table_layouts = []
    table_index = 0
    for start, end, env, body, body_start in table_spans:
        table_index += 1
        begin = text.rfind("\\begin{" + env + "}", 0, body_start)
        if begin >= 0:
            _, layout = environment_arguments(text, begin + len("\\begin{" + env + "}"), env)
            table_layouts.append({"id": f"T{table_index:02d}", "normalized": layout,
                                  "line": line_at(text, begin)})
        for row_index, row in enumerate(table_rows(body), 1):
            for col_index, cell in enumerate(split_unescaped(row, "&"), 1):
                normalized = normalize_cell(cell)
                if normalized:
                    tables.append({"id": f"T{table_index:02d}R{row_index:02d}C{col_index:02d}",
                                   "normalized": normalized, "line": line_at(text, body_start)})
    labels = [value for value, pos in braced_arguments(text, r"\\label\s*")]
    refs = []
    for value, pos in braced_arguments(text, r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\s*"):
        refs.extend(key.strip() for key in value.split(",") if key.strip())
    citations = []
    for value, pos in braced_arguments(text, r"\\(?:cite|citep|citet|parencite|textcite|autocite)(?:\[[^\]]*\]){0,2}\s*"):
        citations.extend(key.strip() for key in value.split(",") if key.strip())
    environments = [f"{match.group(1)}:{match.group(2)}"
                    for match in re.finditer(r"\\(begin|end)\{([^}]+)\}", text)]
    captions = [{"id": f"C{index:03d}", "normalized": re.sub(r"\s+", "", value),
                 "line": line_at(text, pos)}
                for index, (value, pos) in enumerate(
                    braced_arguments(text, r"\\caption\s*"), 1)]
    directives = template_directives(text)
    protected = mask_spans(mask_spans(mask_spans(text, math_spans), table_spans), inline_spans)
    numbers = collections.Counter(match.group(0) for match in NUMBER_RE.finditer(protected))
    return {"path": str(path), "raw": raw, "maths": maths, "tables": tables,
            "table_layouts": table_layouts, "captions": captions,
            "labels": labels, "refs": refs, "citations": citations, "environments": environments,
            "directives": directives, "bib": [],
            "numbers": numbers,
            "unclosed_math": any(end == len(text) and not text[end - 6:].endswith("\\end{}") and
                                  not re.search(r"\\end\{" + re.escape(env) + r"\}\s*$", text)
                                 for start, end, env, body, body_start in math_spans)}


def extract_tree(path: Path) -> dict:
    if path.is_file():
        return extract(path)
    files = sorted((item for item in path.rglob("*.tex") if item.is_file() and not item.is_symlink()),
                   key=lambda item: str(item.relative_to(path)))
    if not files:
        raise ValueError(f"No .tex files found under: {path}")
    combined = {"path": str(path), "raw": "", "maths": [], "tables": [], "labels": [],
                 "refs": [], "citations": [], "environments": [], "table_layouts": [],
                 "captions": [], "directives": {"documentclass": [], "package": [],
                                                 "bibliography_style": []}, "bib": [],
                 "bib_keys": [], "files": project_files(path),
                 "numbers": collections.Counter(), "unclosed_math": False}
    for file_path in files:
        item = extract(file_path)
        prefix = str(file_path.relative_to(path))
        for key in ("maths", "tables", "table_layouts", "captions"):
            for obj in item[key]:
                obj = dict(obj)
                obj["id"] = f"{prefix}:{obj['id']}"
                combined[key].append(obj)
        for key in ("labels", "refs", "citations", "environments"):
            combined[key].extend(item[key])
        for key, values in item["directives"].items():
            combined["directives"][key].extend(values)
        combined["numbers"].update(item["numbers"])
        combined["unclosed_math"] = combined["unclosed_math"] or item["unclosed_math"]
    for bib_path in sorted(path.rglob("*.bib")):
        if bib_path.is_symlink():
            continue
        prefix = bib_path.relative_to(path).as_posix()
        for entry in bib_entries(bib_path):
            entry = dict(entry)
            entry["id"] = f"{prefix}:{entry['id']}"
            combined["bib"].append(entry)
            combined["bib_keys"].append(entry["id"].split(":", 1)[1])
    return combined


def operation(kind: str, before, after, location: str) -> dict:
    return {"kind": kind, "before": before, "after": after, "location": location}


def sequence_changes(kind: str, old: list[dict], new: list[dict]) -> list[dict]:
    if kind == "math" and any(item.get("environment") == "inline_math" for item in old + new):
        inline_old = [item for item in old if item.get("environment") == "inline_math"]
        inline_new = [item for item in new if item.get("environment") == "inline_math"]
        block_old = [item for item in old if item.get("environment") != "inline_math"]
        block_new = [item for item in new if item.get("environment") != "inline_math"]
        return sequence_changes(kind, block_old, block_new) + sequence_changes("inline_math", inline_old, inline_new)
    old_values = [item["normalized"] for item in old]
    new_values = [item["normalized"] for item in new]
    changes = []
    matcher = difflib.SequenceMatcher(a=old_values, b=new_values, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        before = old_values[i1:i2]
        after = new_values[j1:j2]
        width = max(len(before), len(after))
        for offset in range(width):
            b = before[offset] if offset < len(before) else None
            a = after[offset] if offset < len(after) else None
            old_item = old[i1 + offset] if i1 + offset < i2 else None
            new_item = new[j1 + offset] if j1 + offset < j2 else None
            location = (new_item or old_item or {}).get("id", kind)
            changes.append(operation(kind, b, a, location))
    return changes


def set_changes(kind: str, old: list[str], new: list[str], location: str) -> list[dict]:
    old_counts, new_counts = collections.Counter(old), collections.Counter(new)
    changes = []
    for value in sorted((old_counts - new_counts).elements()):
        changes.append(operation(kind, value, None, location))
    for value in sorted((new_counts - old_counts).elements()):
        changes.append(operation(kind, None, value, location))
    return changes


def compare(old: dict, new: dict) -> list[dict]:
    changes = sequence_changes("math", old["maths"], new["maths"])
    changes += sequence_changes("table_cell", old["tables"], new["tables"])
    changes += sequence_changes("table_layout", old.get("table_layouts", []), new.get("table_layouts", []))
    changes += sequence_changes("caption", old.get("captions", []), new.get("captions", []))
    changes += sequence_changes("bib_entry", old.get("bib", []), new.get("bib", []))
    changes += set_changes("label", old["labels"], new["labels"], "label")
    changes += set_changes("reference", old["refs"], new["refs"], "reference")
    changes += set_changes("citation", old["citations"], new["citations"], "citation")
    changes += set_changes("environment", old["environments"], new["environments"], "environment")
    for kind, values in old.get("directives", {}).items():
        changes += set_changes(kind, values, new.get("directives", {}).get(kind, []), kind)
    old_files, new_files = old.get("files", {}), new.get("files", {})
    for relative in sorted(set(old_files) | set(new_files)):
        before, after = old_files.get(relative), new_files.get(relative)
        if before == after:
            continue
        suffix = Path(relative).suffix.lower()
        if suffix in {".tex", ".bib"}:
            if before is None:
                changes.append(operation("source_file", None, relative, relative))
            elif after is None:
                changes.append(operation("source_file", relative, None, relative))
        else:
            changes.append(operation("asset", before, after, relative))
    old_numbers, new_numbers = old["numbers"], new["numbers"]
    for value in sorted((old_numbers - new_numbers).elements()):
        changes.append(operation("number", value, None, "non-math/non-table text"))
    for value in sorted((new_numbers - old_numbers).elements()):
        changes.append(operation("number", None, value, "non-math/non-table text"))
    return changes


def normalize_for_kind(kind: str, value):
    if value is None:
        return None
    if kind == "math":
        return normalize_math(str(value))
    if kind == "table_cell":
        return normalize_cell(str(value))
    if kind == "inline_math":
        value = str(value).strip()
        for left, right in ((r"\(", r"\)"), (r"\[", r"\]"), ("$", "$")):
            if value.startswith(left) and value.endswith(right):
                value = value[len(left):-len(right)]
                break
        return normalize_math(value)
    return re.sub(r"\s+", "", str(value)) if kind == "number" else str(value).strip()


def allowed_keys(intent: dict) -> collections.Counter:
    keys = collections.Counter()
    for item in intent.get("allowed_changes", []):
        kind = item.get("kind", "")
        key = (kind, normalize_for_kind(kind, item.get("before")),
               normalize_for_kind(kind, item.get("after")))
        keys[key] += 1
    return keys


def audit_changes(changes: list[dict], intent: dict):
    remaining = allowed_keys(intent)
    approved, unauthorized = [], []
    for change in changes:
        key = (change["kind"], change["before"], change["after"])
        if remaining[key] > 0:
            remaining[key] -= 0 if remaining[key] == 0 else 1
            source = next((item for item in intent.get("allowed_changes", [])
                           if (item.get("kind"), normalize_for_kind(item.get("kind", ""), item.get("before")),
                               normalize_for_kind(item.get("kind", ""), item.get("after"))) == key), {})
            record = dict(change)
            record.update({"reason": source.get("reason", "PENDING"),
                           "source": source.get("source", "PENDING")})
            approved.append(record)
        else:
            unauthorized.append(change)
    unused = []
    for item in intent.get("allowed_changes", []):
        kind = item.get("kind", "")
        key = (kind, normalize_for_kind(kind, item.get("before")), normalize_for_kind(kind, item.get("after")))
        if remaining[key] > 0:
            unused.append(item)
            remaining[key] -= 1
    return approved, unauthorized, unused


def preserved_objects(old: dict, new: dict) -> list[dict]:
    preserved = []
    for kind, key in (("math", "maths"), ("table_cell", "tables")):
        new_by_id = {item["id"]: item for item in new[key]}
        for item in old[key]:
            counterpart = new_by_id.get(item["id"])
            if counterpart and counterpart["normalized"] == item["normalized"]:
                preserved.append({"kind": kind, "location": item["id"],
                                  "value": item["normalized"], "status": "unchanged"})
    for kind, key in (("label", "labels"), ("citation", "citations")):
        for value in sorted(set(old[key]) & set(new[key])):
            preserved.append({"kind": kind, "value": value, "status": "unchanged"})
    return preserved[:500]


def contract_fields(contract) -> list[str]:
    if isinstance(contract, dict):
        return [str(key) for key in contract]
    fields = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                value = item.get("field", item.get("name", item.get("key")))
                if value:
                    fields.append(str(value))
    return fields


def contains_pending(value, nested: bool = False) -> bool:
    """Allow null change endpoints while detecting unresolved contract values."""
    if value == "PENDING" or (value is None and not nested):
        return True
    if isinstance(value, dict):
        return any(contains_pending(item, nested=True) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_pending(item, nested=True) for item in value)
    return False


def contract_aliases(output: Path, revised: Path) -> dict:
    project_mode = revised.is_dir()
    aliases = {
        "deliverable": "main.tex", "main_result": "main.tex", "target": "main.tex",
        "main_tex_path": "main.tex", "manuscript_path": "main.tex",
        "revised_tex_path": "main.tex", "source_path": "main.tex",
        "project_path": "project/" if project_mode else "main.tex",
        "change_log": [], "changes": [], "change_records": [],
        "change_log_path": "change_records.json", "change_records_path": "change_records.json",
        "preserved_facts": [], "preserved_objects": [],
        "sources": [], "source_map": [], "evidence_map": [],
        "uncertainty": [], "limitations": [], "status": "partial",
        "semantic_audit": {}, "compilation": {}, "build": {},
        "audit_json_path": "change_records.json", "semantic_audit_path": "change_records.json",
        "audit_markdown_path": "semantic_report.md", "semantic_report_path": "semantic_report.md",
        "report_path": "semantic_report.md", "build_receipt_path": "build_receipt.json",
        "compile_receipt_path": "build_receipt.json", "build_report_path": "build_report.json",
        "pdf_path": "main.pdf" if (output / "main.pdf").is_file() else "PENDING",
        "preview_path": "preview.png" if (output / "preview.png").is_file() else "PENDING",
    }
    return aliases


def write_result(case: dict, output: Path, approved: list[dict], unauthorized: list[dict],
                  unused: list[dict], broken_refs: list[str], duplicate_labels: list[str],
                  preserved: list[dict], note: str, compile_status: str, compile_evidence: str,
                  revised: Path, missing_citations: list[str], supplement: dict) -> dict:
    contract = case.get("output_contract", {})
    fields = contract_fields(contract)
    structural_pass = (not unauthorized and not unused and not broken_refs and
                       not duplicate_labels and not missing_citations)
    status = "complete" if structural_pass and compile_status == "passed" else "partial"
    uncertainty = []
    if unauthorized:
        uncertainty.append(f"{len(unauthorized)} undeclared scientific-object change(s)")
    if broken_refs:
        uncertainty.append("Unresolved references: " + ", ".join(broken_refs))
    if duplicate_labels:
        uncertainty.append("Duplicate labels: " + ", ".join(duplicate_labels))
    if missing_citations:
        uncertainty.append("Citations absent from project .bib files: " + ", ".join(missing_citations))
    if unused:
        uncertainty.append(f"{len(unused)} declared change(s) did not occur; verify task coverage")
    if compile_status == "not-run":
        uncertainty.append("Compilation was not recorded; overall status remains partial despite structural audit")
    elif compile_status == "failed":
        uncertainty.append("Compilation failed or did not meet task requirements")
    uncertainty.append("Structural comparison does not prove scientific truth or compilation success")
    sources = [{"source": item.get("source", "PENDING"), "reason": item.get("reason", "PENDING")}
               for item in approved]
    records = approved + [dict(item, status="UNAUTHORIZED") for item in unauthorized]
    result = {"case_id": case.get("case_id", "PENDING")}
    aliases = contract_aliases(output, revised)
    for field in fields:
        if field != "case_id":
            result[field] = aliases.get(field, "PENDING")
    aliases.update({
        "change_log": records, "changes": records, "change_records": records,
        "preserved_facts": preserved, "preserved_objects": preserved,
        "sources": sources, "source_map": sources, "evidence_map": sources,
        "uncertainty": uncertainty, "limitations": uncertainty, "status": status,
        "semantic_audit": {"approved": len(approved), "unauthorized": len(unauthorized),
                           "unused_declarations": len(unused),
                           "broken_references": broken_refs, "duplicate_labels": duplicate_labels,
                           "missing_citations": missing_citations},
        "compilation": {"status": compile_status, "evidence": compile_evidence or "PENDING"},
        "build": {"status": compile_status, "evidence": compile_evidence or "PENDING"},
    })
    for field, value in aliases.items():
        if field in result:
            result[field] = value
    result.setdefault("sources", sources)
    result.setdefault("uncertainty", uncertainty)
    result.setdefault("change_records", records)
    result.setdefault("semantic_audit", aliases["semantic_audit"])
    result.setdefault("compilation", aliases["compilation"])
    if supplement:
        for field in fields:
            if field != "case_id" and field in supplement:
                result[field] = supplement[field]
        if isinstance(supplement.get("sources"), list):
            merged = sources + [item for item in supplement["sources"] if item not in sources]
            result["sources"] = merged
            for key in ("source_map", "evidence_map"):
                if key in result:
                    result[key] = merged
        if isinstance(supplement.get("uncertainty"), list):
            merged = uncertainty + [item for item in supplement["uncertainty"] if item not in uncertainty]
            result["uncertainty"] = merged
            if "limitations" in result:
                result["limitations"] = merged
        if isinstance(supplement.get("change_records"), list):
            result["change_records"] = records + supplement["change_records"]
            for key in ("change_log", "changes"):
                if key in result:
                    result[key] = result["change_records"]
    pending_fields = sorted(field for field in fields
                            if field != "case_id" and contains_pending(result.get(field)))
    if pending_fields:
        status = "partial"
        result["status"] = status
        uncertainty.append("Output-contract fields require Agent completion: " + ", ".join(pending_fields))
        result["uncertainty"] = uncertainty
        result["limitations"] = uncertainty
    blockers = supplement.get("completion_blockers", [])
    if not isinstance(blockers, list):
        raise ValueError("result supplement completion_blockers must be a list")
    if blockers:
        status = "partial"
        result["status"] = status
        for blocker in blockers:
            text = str(blocker)
            if text not in uncertainty:
                uncertainty.append(text)
        result["uncertainty"] = uncertainty
        if "limitations" in result:
            result["limitations"] = uncertainty
    result.update({"status": status, "deliverable": "main.tex",
                    "semantic_audit": result["semantic_audit"], "compilation": result["compilation"],
                    "output_contract_pending": pending_fields,
                    "completion_blockers": blockers,
                    "note": note})
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def verify_compile_receipt(output: Path, evidence: str, revised: Path) -> tuple[bool, str]:
    if not evidence:
        return False, "No compile receipt supplied"
    try:
        relative = Path(evidence)
        if relative.is_absolute():
            raise ValueError("compile evidence must be relative to output")
        receipt_path = (output / relative).resolve()
        receipt_path.relative_to(output.resolve())
        receipt = json.loads(read_text(receipt_path))
        if receipt.get("schema") != BUILD_SCHEMA:
            raise ValueError("unsupported or missing receipt schema")
        if receipt.get("source_tree_sha256") != source_tree_sha256(revised):
            raise ValueError("receipt source hash does not match revised input")
        if receipt.get("status") != "complete" or receipt.get("converged") is not True:
            raise ValueError("receipt does not report a converged successful build")
        if receipt.get("engine") not in {"tectonic", "latexmk", "pdflatex", "xelatex", "lualatex"}:
            raise ValueError("receipt engine is missing or unsupported")
        if not receipt.get("engine_version"):
            raise ValueError("receipt engine version is missing")
        passes = receipt.get("passes", [])
        if len(passes) < 2 or any(p.get("returncode") != 0 for p in passes):
            raise ValueError("receipt requires at least two successful passes")
        if passes[-1].get("state_converged") is not True:
            raise ValueError("final pass is not marked converged")
        if any(not isinstance(p.get("command"), list) or not p.get("command") for p in passes):
            raise ValueError("receipt pass commands are missing")
        if receipt.get("pdf_present") is not True or receipt.get("undefined_references") or receipt.get("undefined_citations"):
            raise ValueError("PDF or reference closure missing")
        if receipt.get("preflight", {}).get("status") != "passed":
            raise ValueError("project preflight did not pass")
        hashes = receipt.get("artifact_sha256")
        if not isinstance(hashes, dict):
            raise ValueError("receipt artifact hashes are missing")
        required = ("build_report.json", "build.log.txt", "build_stdout.txt",
                    "build_stderr.txt", "environment.json", "diagnostics.json",
                    "build_report.md", "main.pdf")
        for name, expected_hash in hashes.items():
            artifact = (output / name).resolve()
            artifact.relative_to(output.resolve())
            if not artifact.is_file():
                raise ValueError(f"missing hashed build artifact: {name}")
            if sha256(artifact) != expected_hash:
                raise ValueError(f"build artifact hash mismatch: {name}")
        for name in required:
            artifact = (output / name).resolve()
            artifact.relative_to(output.resolve())
            if not artifact.is_file():
                raise ValueError(f"missing build artifact: {name}")
            if name not in hashes:
                raise ValueError(f"required build artifact is not hash-bound: {name}")
        report = json.loads(read_text(output / "build_report.json"))
        if report.get("schema") != "latex-semantic-guard/build-report-v1":
            raise ValueError("unsupported or missing build report schema")
        if (report.get("source_tree_sha256") != receipt.get("source_tree_sha256") or
                report.get("status") != receipt.get("status") or
                report.get("receipt_file") != receipt_path.name):
            raise ValueError("build report does not match the receipt")
        if not (output / "main.pdf").read_bytes().startswith(b"%PDF-"):
            raise ValueError("main.pdf is not a PDF file")
        return True, receipt_path.name
    except (OSError, ValueError, json.JSONDecodeError, TypeError) as exc:
        return False, str(exc)


def markdown_report(report: dict) -> str:
    lines = ["# LaTeX semantic audit", "", f"Status: **{report['status']}**", "",
             f"Declared/observed changes: {len(report['approved_changes'])}",
             f"Undeclared changes: {len(report['unauthorized_changes'])}",
             f"Declared but unobserved changes: {len(report['unused_declarations'])}",
              f"Unresolved references: {len(report['broken_references'])}",
              f"Duplicate labels: {len(report['duplicate_labels'])}",
              f"Citations missing from .bib: {len(report['missing_citations'])}", "",
             "This is a synthetic example report." if report["note"] else "",
             "## Approved changes", ""]
    for item in report["approved_changes"]:
        lines.append(f"- `{item['kind']}` at `{item['location']}`: `{item['before']}` → `{item['after']}`; "
                     f"reason: {item['reason']}; source: `{item['source']}`.")
    lines += ["", "## Undeclared changes", ""]
    for item in report["unauthorized_changes"]:
        lines.append(f"- `{item['kind']}` at `{item['location']}`: `{item['before']}` → `{item['after']}`.")
    lines += ["", "## Reference integrity", ""]
    lines.append("- Broken references: " + (", ".join(f"`{x}`" for x in report["broken_references"]) or "none"))
    lines.append("- Duplicate labels: " + (", ".join(f"`{x}`" for x in report["duplicate_labels"]) or "none"))
    lines.append("- Missing citation keys: " + (", ".join(f"`{x}`" for x in report["missing_citations"]) or "none"))
    lines += ["", "## Scope", "", "Structural conservation is not a proof of scientific correctness or compilability. Review the source and compile independently.", ""]
    return "\n".join(lines)


def write_review_artifacts(output: Path, old: dict, new: dict) -> None:
    old_files, new_files = old.get("files", {}), new.get("files", {})
    manifest = []
    for relative in sorted(set(old_files) | set(new_files)):
        before, after = old_files.get(relative), new_files.get(relative)
        state = "unchanged" if before == after else ("added" if before is None else
                                                    "deleted" if after is None else "modified")
        manifest.append({"path": relative, "status": state,
                         "before_sha256": before, "after_sha256": after})
    (output / "file_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def contents(root: Path, relative: str) -> list[str]:
        path = root / relative if root.is_dir() else root
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            return []
        return path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)

    patch = []
    if old.get("files") or new.get("files"):
        relatives = sorted(set(old_files) | set(new_files))
    else:
        relatives = [Path(old["path"]).name]
    for relative in relatives:
        before, after = contents(Path(old["path"]), relative), contents(Path(new["path"]), relative)
        if before == after:
            continue
        old_label = relative if old.get("files") else Path(old["path"]).name
        new_label = relative if new.get("files") else Path(new["path"]).name
        patch.extend(difflib.unified_diff(before, after,
                                         fromfile=f"a/{old_label}", tofile=f"b/{new_label}"))
    (output / "source_diff.txt").write_text("".join(patch), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--revised", type=Path, required=True)
    parser.add_argument("--intent", type=Path, required=True)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--main", default="main.tex", help="Main relative path when revised is a project directory")
    parser.add_argument("--compile-status", choices=["not-run", "passed", "failed"], default="not-run")
    parser.add_argument("--compile-evidence", default="", help="Relative path to an honest text build receipt")
    parser.add_argument("--result-supplement", type=Path, default=None,
                        help="Agent-authored JSON containing task-specific output-contract values")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    try:
        for path in (args.original, args.revised, args.intent, args.case):
            if not path.exists():
                raise ValueError(f"Missing input: {path}")
        if not args.intent.is_file() or not args.case.is_file():
            raise ValueError("intent and case must be files")
        if args.revised.is_dir() and not (args.revised / args.main).is_file():
            raise ValueError("Main file is missing from revised project")
        for root in (args.original, args.revised):
            if root.is_dir():
                resolved_root, resolved_output = root.resolve(), args.output.resolve()
                if resolved_output == resolved_root or resolved_root in resolved_output.parents or resolved_output in resolved_root.parents:
                    raise ValueError("Output and source project must not overlap")
        intent = json.loads(read_text(args.intent))
        case = json.loads(read_text(args.case))
        supplement = {}
        if args.result_supplement:
            if not args.result_supplement.is_file():
                raise ValueError(f"Missing result supplement: {args.result_supplement}")
            supplement = json.loads(read_text(args.result_supplement))
            if not isinstance(supplement, dict):
                raise ValueError("result supplement must be a JSON object")
        if not isinstance(intent.get("allowed_changes", []), list):
            raise ValueError("intent.allowed_changes must be a list")
        args.output.mkdir(parents=True, exist_ok=True)
        old, new = extract_tree(args.original), extract_tree(args.revised)
        changes = compare(old, new)
        approved, unauthorized, unused = audit_changes(changes, intent)
        label_counts = collections.Counter(new["labels"])
        duplicates = sorted(key for key, count in label_counts.items() if count > 1)
        broken = sorted(set(new["refs"]) - set(new["labels"]))
        missing_citations = (sorted(set(new["citations"]) - set(new.get("bib_keys", [])))
                             if new.get("bib_keys") else [])
        status = "PASS" if (not unauthorized and not unused and not broken and
                            not duplicates and not missing_citations) else "FAIL"
        report = {"status": status, "approved_changes": approved, "unauthorized_changes": unauthorized,
                  "unused_declarations": unused, "broken_references": broken,
                  "duplicate_labels": duplicates, "missing_citations": missing_citations,
                  "note": args.note}
        (args.output / "change_records.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.output / "semantic_report.md").write_text(markdown_report(report), encoding="utf-8")
        if args.revised.is_dir():
            delivered = args.output / "project"
            if delivered.exists():
                shutil.rmtree(delivered)
            shutil.copytree(args.revised, delivered, symlinks=False,
                            ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", "venv", ".venv"))
            shutil.copyfile(args.revised / args.main, args.output / "main.tex")
        else:
            shutil.copyfile(args.revised, args.output / "main.tex")
        write_review_artifacts(args.output, old, new)
        evidence_error = ""
        if args.compile_status == "passed":
            verified, evidence_error = verify_compile_receipt(args.output, args.compile_evidence, args.revised)
            if not verified:
                args.compile_status = "failed"
        write_result(case, args.output, approved, unauthorized, unused, broken, duplicates,
                     preserved_objects(old, new), args.note, args.compile_status,
                     args.compile_evidence if not evidence_error or args.compile_status == "passed" else f"INVALID: {evidence_error}",
                     args.revised, missing_citations, supplement)
        checklist = ["# Delivery review checklist", "",
                     "- Read `source_diff.txt`; structural PASS does not validate free-text meaning.",
                     "- Confirm every change record points to an actual task/material location.",
                     "- Check formulas, table width, numbering, citations and template-required metadata in the rendered PDF/PNG.",
                     "- Complete every field listed in `result.json.output_contract_pending` before claiming completion.",
                     "- Keep runtime PDF/PNG out of the submitted text-only Skill bundle.", ""]
        (args.output / "review_checklist.md").write_text("\n".join(checklist), encoding="utf-8")
        print(json.dumps({"status": status, "approved": len(approved), "unauthorized": len(unauthorized),
                          "broken_references": len(broken), "duplicate_labels": len(duplicates)}, ensure_ascii=False))
        return 0 if status == "PASS" else 3
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"semantic_guard: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
