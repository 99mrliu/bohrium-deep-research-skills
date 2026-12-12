#!/usr/bin/env python3
"""Enumerate case inputs, extract auditable text, and create an early partial result."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DIRECT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".jsonl"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def contract_names(contract: Any) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    names: list[str] = []
    if isinstance(contract, dict):
        names = [str(key) for key in contract]
    elif isinstance(contract, list):
        for index, item in enumerate(contract):
            if isinstance(item, str) and item.strip():
                names.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if isinstance(name, str) and name.strip():
                    names.append(name)
                else:
                    errors.append(f"output_contract[{index}] 缺少非空 name/field/key")
            else:
                errors.append(f"output_contract[{index}] 不是字段名或字段对象")
    else:
        errors.append("case.json 的 output_contract 必须是对象或字段数组")
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        errors.append("output_contract 字段重复: " + ", ".join(duplicates))
    if not names:
        errors.append("output_contract 未声明任何字段")
    return names, errors


def page_map_for_text(text: str) -> tuple[str, list[dict[str, int]]]:
    """Retain real form-feed pagination; never invent a page for plain text."""
    if "\f" not in text:
        return text, []
    parts = text.split("\f")
    if parts and parts[-1] == "":
        parts.pop()
    page_map: list[dict[str, int]] = []
    cursor = 0
    for index, part in enumerate(parts, start=1):
        page_map.append({"page": index, "start": cursor, "end": cursor + len(part)})
        cursor += len(part) + 1
    return "\f".join(parts), page_map


def extract_parser_jsonl(parser_path: Path) -> tuple[str, list[dict[str, int]], str]:
    pages: list[tuple[int | None, str]] = []
    for line_number, line in enumerate(parser_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict):
            raise ValueError(f"parser JSONL 第 {line_number} 行不是对象")
        text = record.get("text", record.get("content"))
        if not isinstance(text, str):
            raise ValueError(f"parser JSONL 第 {line_number} 行缺少字符串 text/content")
        page = record.get("page", record.get("page_number", record.get("page_num")))
        if page is not None and (not isinstance(page, int) or isinstance(page, bool) or page < 1):
            raise ValueError(f"parser JSONL 第 {line_number} 行页码无效")
        pages.append((page, text))
    if not pages:
        raise ValueError("parser JSONL 没有文本记录")
    if all(page is not None for page, _ in pages):
        # Parsers may emit several blocks for the same page; retain their order.
        grouped: dict[int, list[str]] = {}
        for page, text in pages:
            grouped.setdefault(int(page), []).append(text)
        actual = sorted(grouped)
        expected = list(range(1, len(actual) + 1))
        if actual != expected:
            raise ValueError(f"parser JSONL 页码必须连续且从 1 开始，实际为 {actual}")
        page_texts = ["\n".join(grouped[page]) for page in actual]
        return page_map_for_text("\f".join(page_texts)) + (f"parser:{parser_path.name}",)
    # Text remains usable, but absent parser page labels remain unknown.
    return "\n".join(text for _, text in pages), [], f"parser:{parser_path.name};page-unavailable"


def extract_pdf(path: Path) -> tuple[str, list[dict[str, int]], str]:
    candidates = (
        path.parent / ".parser" / f"{path.stem}.jsonl",
        path.with_name(path.name + ".parser.jsonl"),
        path.with_suffix(".parser.jsonl"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return extract_parser_jsonl(candidate)
    completed = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=120,
    )
    if completed.returncode != 0:
        message = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"pdftotext 退出码 {completed.returncode}: {message}")
    text = completed.stdout.decode("utf-8")
    mapped, page_map = page_map_for_text(text)
    return mapped, page_map, "pdftotext -layout"


def extract_text(path: Path) -> tuple[str, list[dict[str, int]], str]:
    if path.suffix.lower() in DIRECT_SUFFIXES:
        text = path.read_text(encoding="utf-8-sig")
        mapped, page_map = page_map_for_text(text)
        return mapped, page_map, "direct-utf8"
    if path.suffix.lower() == ".pdf":
        return extract_pdf(path)
    raise ValueError(f"不支持的文本抽取类型: {path.suffix or '[无扩展名]'}")


def initial_result(case_id: Any, contract: Any, names: list[str], errors: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {name: None for name in names}
    result.update({"case_id": case_id, "status": "partial"})
    result["research_output"] = None
    result["sources"] = []
    result["uncertainty"] = ["尚未完成证据填写与审计；空字段不是正式研究结果。"]
    result["change_records"] = [{"at": utc_now(), "action": "bootstrap_started"}]
    result["output_contract"] = contract
    result["provenance"] = {
        "sources": [],
        "evidence": [],
        "claims": [],
        "uncertainty": ["尚未完成证据填写与审计；空字段不是正式研究结果。"],
        "change_records": [{"at": utc_now(), "action": "bootstrap_started"}],
    }
    result["audit"] = {"errors": errors, "warnings": [], "checked_at": utc_now()}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--task", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()

    work_dir = args.work_dir.resolve()
    output_dir = args.output_dir.resolve()
    input_dir = args.input_dir.resolve()
    case_path = args.case.resolve()
    task_path = args.task.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    try:
        case = read_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层必须是对象")
    except Exception as exc:
        case = {}
        errors.append(f"无法读取 case.json: {exc}")
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        errors.append("case.json 缺少非空字符串 case_id")
    contract = case.get("output_contract", case.get("outputContract"))
    names, contract_errors = contract_names(contract)
    errors.extend(contract_errors)
    result = initial_result(case_id, contract, names, errors)
    # This write deliberately precedes enumeration and extraction.
    write_json(output_dir / "result.json", result)

    if not input_dir.is_dir():
        errors.append(f"输入目录不存在: {input_dir}")
    if not task_path.is_file():
        errors.append(f"任务文件不存在: {task_path}")

    catalog: dict[str, Any] = {
        "schema_version": "1.0",
        "case_id": case_id,
        "generated_at": utc_now(),
        "sources": [],
        "errors": [],
    }
    files = sorted((p for p in input_dir.rglob("*") if p.is_file()), key=lambda p: p.as_posix()) if input_dir.is_dir() else []
    for index, path in enumerate(files, start=1):
        source_id = f"S{index:03d}"
        try:
            relative_path = path.relative_to(input_dir).as_posix()
        except ValueError:
            relative_path = str(path)
        role = "material"
        if path == case_path:
            role = "case"
        elif path == task_path:
            role = "task"
        elif path.name.endswith(".parser.jsonl"):
            role = "parser"
        source: dict[str, Any] = {
            "source_id": source_id,
            "path": relative_path,
            "role": role,
            "url": None,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "extraction": {"status": "pending", "text_path": None, "page_map": [], "parser": None, "error": None},
        }
        try:
            text, page_map, extractor = extract_text(path)
            text_path = Path("extracted") / f"{source_id}.txt"
            destination = work_dir / text_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(text, encoding="utf-8")
            source["extraction"] = {
                "status": "success",
                "text_path": text_path.as_posix(),
                "extracted_sha256": sha256_bytes(text.encode("utf-8")),
                "page_map": page_map,
                "parser": extractor,
                "error": None,
            }
        except Exception as exc:
            message = f"{source_id} {relative_path}: {exc}"
            source["extraction"]["status"] = "error"
            source["extraction"]["error"] = str(exc)
            catalog["errors"].append(message)
        catalog["sources"].append(source)

    write_json(work_dir / "source_catalog.json", catalog)
    templates: dict[str, Any] = {
        "evidence.json": {"evidence": []},
        "claims.json": {"claims": []},
        "conflicts.json": {"conflicts": []},
        "screening.json": {"records": []},
        "gaps.json": {"gaps": []},
        "protocol.json": {
            "case_id": case_id,
            "mode": "review",
            "research_question": "",
            "scope": {"supplied_corpus": True, "time_range": "", "other_sources": ""},
            "prospective": True,
            "subquestions": [],
            "search_protocol": {
                "sources": [], "queries": [], "inclusion": [], "exclusion": [],
                "stopping_rules": [], "actual_log": [], "deviations": []
            },
        },
        "answer.json": {
            "case_id": case_id,
            "contract": {name: None for name in names},
            "claim_ids": [],
            "conflict_ids": [],
            "gap_ids": [],
            "change_records": [{"at": utc_now(), "action": "answer_template_created"}],
        },
    }
    for filename, value in templates.items():
        destination = work_dir / filename
        if not destination.exists():
            write_json(destination, value)

    all_errors = errors + catalog["errors"]
    result = initial_result(case_id, contract, names, all_errors)
    result["provenance"]["sources"] = catalog["sources"]
    result["provenance"]["change_records"].append({
        "at": utc_now(), "action": "bootstrap_finished", "source_count": len(catalog["sources"])
    })
    write_json(output_dir / "result.json", result)
    print(json.dumps({
        "status": "partial", "sources": len(catalog["sources"]),
        "extraction_errors": len(catalog["errors"]), "setup_errors": len(errors),
        "result": str(output_dir / "result.json")
    }, ensure_ascii=False))
    return 2 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
