#!/usr/bin/env python3
"""Evidence-coverage gate for methodological and statistical reporting review.

This program deliberately does not recalculate statistics.  It manages extraction,
an immediate honest fallback, task-specific requirement registration, resumable
checkpoints, bidirectional coverage validation, and atomic finalization.

Standard library only; all persisted files are UTF-8 JSON, JSONL, or Markdown.
"""

from __future__ import annotations

import argparse
import copy
import datetime as _datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "1.0"
FALLBACK_MARKER = "AUTOMATIC FALLBACK"
CHECK_STATUSES = {
    "checked_clean",
    "checked_with_findings",
    "partial",
    "not_checkable",
    "not_applicable",
}
FINDING_STATUSES = {"confirmed", "partially_verified", "unresolved", "resolved"}
SEVERITIES = {"critical", "major", "minor", "informational"}
STAGES = (
    "requirements_registered",
    "evidence_reviewed",
    "coverage_audited",
    "review_written",
)
DEFAULT_CONTRACT = {
    "status": "string",
    "summary": "string",
    "review_report": "string",
    "severity_gate": "string",
    "requirements": "array",
    "findings": "array",
    "missing_materials": "array",
    "limitations": "array",
    "uncertainty": "array",
    "recommendations": "array",
    "sources": "array",
    "change_log": "array",
    "audit_metadata": "object",
}
TEXT_SUFFIXES = {".md", ".txt", ".text", ".html", ".htm", ".csv", ".tsv", ".json", ".tex"}
PDF_SUFFIXES = {".pdf"}
INLINE_TEXT_KEYS = ("full_text", "manuscript_text", "article_text", "fulltext")
PATH_TEXT_KEYS = ("manuscript_path", "fulltext_path", "full_text_path", "article_path")


class AuditError(Exception):
    """A user/actionable audit error."""


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> Optional[str]:
    try:
        return sha256_text(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return None


def atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 atomically, never leaving a half-written output artifact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json_text(value))


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise AuditError("缺少 JSON 文件: " + str(path))
    except UnicodeError as exc:
        raise AuditError("JSON 不是有效 UTF-8: %s (%s)" % (path, exc))
    except json.JSONDecodeError as exc:
        raise AuditError("JSON 解析失败: %s 行 %s 列 %s" % (path, exc.lineno, exc.colno))


def read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise AuditError("缺少文本文件: " + str(path))
    except UnicodeError as exc:
        raise AuditError("文本不是有效 UTF-8: %s (%s)" % (path, exc))


def normalized_quote(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def compact_path(path: Path, root: Optional[Path] = None) -> str:
    if root is not None:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            pass
    return path.name


def is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def require_list_of_dicts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, dict) for item in value)


# ---------------------------------------------------------------------------
# output_contract normalization: accept direct dicts, JSON-schema-like dicts,
# lists of names, and lists of field descriptor objects.
# ---------------------------------------------------------------------------


def infer_type(template: Any) -> str:
    if isinstance(template, dict):
        declared = template.get("type")
        if isinstance(declared, list):
            declared = next((item for item in declared if item != "null"), "null")
        if isinstance(declared, str):
            return declared
        if "properties" in template:
            return "object"
        if "items" in template:
            return "array"
        if "default" in template:
            return infer_type(template["default"])
        return "object"
    if isinstance(template, list):
        return "array"
    if isinstance(template, bool):
        return "boolean"
    if isinstance(template, int):
        return "integer"
    if isinstance(template, float):
        return "number"
    if template is None:
        return "null"
    if isinstance(template, str):
        lowered = template.strip().lower()
        aliases = {
            "str": "string", "text": "string", "字符串": "string",
            "list": "array", "列表": "array", "数组": "array",
            "dict": "object", "map": "object", "对象": "object",
            "bool": "boolean", "布尔值": "boolean",
            "int": "integer", "float": "number",
        }
        return aliases.get(lowered, lowered if lowered in {
            "string", "array", "object", "boolean", "integer", "number", "null"
        } else "string")
    return "null"


def fallback_for_type(field_type: str) -> Any:
    if field_type == "array":
        return []
    if field_type == "object":
        return {}
    if field_type == "string":
        return ""
    # Null is more honest than inventing a numeric or boolean value.
    return None


def field_descriptor(name: str, template: Any = None) -> Dict[str, Any]:
    descriptor = template if isinstance(template, dict) else {}
    field_type = infer_type(template)
    default = copy.deepcopy(descriptor["default"]) if "default" in descriptor else fallback_for_type(field_type)
    return {
        "name": name,
        "type": field_type,
        "fallback": default,
        "has_explicit_default": "default" in descriptor,
        "template": copy.deepcopy(template),
    }


def normalize_contract(raw: Any) -> List[Dict[str, Any]]:
    fields: List[Dict[str, Any]] = []

    def add(name: Any, template: Any = None) -> None:
        if not is_nonempty_string(name):
            return
        clean_name = name.strip()
        if clean_name != "case_id" and clean_name not in {item["name"] for item in fields}:
            fields.append(field_descriptor(clean_name, template))

    if isinstance(raw, dict):
        if isinstance(raw.get("properties"), dict):
            for name, template in raw["properties"].items():
                add(name, template)
            for name in raw.get("required", []) if isinstance(raw.get("required"), list) else []:
                add(name, "string")
        elif isinstance(raw.get("fields"), (dict, list)):
            return normalize_contract(raw["fields"])
        elif raw.get("type") == "object" and isinstance(raw.get("required"), list):
            # JSON-schema-like contracts may provide required names without a
            # properties object.  Do not mistake the schema keywords for output
            # field names.
            for name in raw["required"]:
                add(name, "string")
        else:
            for name, template in raw.items():
                add(name, template)
    elif isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str):
                add(entry, "string")
            elif isinstance(entry, dict):
                descriptor_name = next((entry[key] for key in ("name", "field", "key")
                                        if is_nonempty_string(entry.get(key))), None)
                if descriptor_name is not None:
                    add(descriptor_name, entry)
                elif len(entry) == 1:
                    for name, template in entry.items():
                        add(name, template)
    elif is_nonempty_string(raw):
        add(raw, "string")

    if not fields:
        return normalize_contract(copy.deepcopy(DEFAULT_CONTRACT))
    return fields


# ---------------------------------------------------------------------------
# Input extraction and immediate fallback.
# ---------------------------------------------------------------------------


def extract_pdf(path: Path) -> str:
    executable = shutil.which("pdftotext")
    if not executable:
        raise AuditError("PDF 需要 pdftotext，但当前环境未找到: " + str(path))
    try:
        process = subprocess.run([executable, "-layout", "-enc", "UTF-8", str(path), "-"],
                                 capture_output=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise AuditError("PDF 文本抽取超时: %s (%s)" % (path, exc))
    except OSError as exc:
        raise AuditError("PDF 文本抽取启动失败: %s (%s)" % (path, exc))
    if process.returncode:
        detail = process.stderr.decode("utf-8", errors="replace")[:500]
        raise AuditError("PDF 文本抽取失败: %s (%s)" % (path, detail))
    text = process.stdout.decode("utf-8", errors="replace")
    if not text.strip():
        raise AuditError("PDF 抽取为空，可能是扫描件；需要 OCR 后可读全文: " + str(path))
    pages = text.split("\f")
    return "\n".join("\n[[PDF_PAGE_%d]]\n%s" % (index, page)
                     for index, page in enumerate(pages, 1) if page.strip())


def source_entry(document: str, role: str, text: str, extraction_status: str = "extracted") -> Dict[str, Any]:
    extracted_name = document + ".txt" if Path(document).suffix.lower() in PDF_SUFFIXES else document
    return {
        "document": document,
        "role": role,
        "extraction_status": extraction_status,
        "extraction_method": "pdftotext -layout" if Path(document).suffix.lower() in PDF_SUFFIXES else "UTF-8 direct read",
        "sha256": sha256_text(text) if text else None,
        "characters": len(text),
        "lines": len(text.splitlines()),
        "extraction_path": "extracted/" + extracted_name if text else None,
    }


def safe_extracted_path(work_dir: Path, document: str) -> Path:
    # Inventory names are relative POSIX paths.  Strip parent components before
    # constructing a work path so extraction cannot escape the work directory.
    pieces = [piece for piece in Path(document).parts if piece not in ("", ".", "..")]
    safe = Path(*pieces) if pieces else Path("source.txt")
    target = work_dir / "extracted" / safe
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def extract_inputs(input_dir: Path, work_dir: Path, case_file: Optional[Path], task_file: Optional[Path],
                   explicit_sources: Sequence[Path]) -> Tuple[Dict[str, Any], str, Any, List[Dict[str, Any]], List[str]]:
    errors: List[str] = []
    case: Dict[str, Any] = {}
    task_text = ""
    sources: List[Dict[str, Any]] = []

    case_path = case_file or input_dir / "case.json"
    try:
        loaded = load_json(case_path)
        if not isinstance(loaded, dict):
            errors.append("case.json 顶层不是对象；case_id 与 output_contract 无法完整抽取。")
        else:
            case = loaded
    except AuditError as exc:
        errors.append(str(exc))

    task_path = task_file or input_dir / "task.md"
    try:
        task_text = read_utf8(task_path)
        entry = source_entry("task.md", "task", task_text)
        sources.append(entry)
        atomic_write_text(safe_extracted_path(work_dir, "task.md"), task_text)
    except AuditError as exc:
        errors.append(str(exc))
        sources.append({"document": "task.md", "role": "task", "extraction_status": "missing",
                        "sha256": None, "characters": 0, "lines": 0, "extraction_path": None})

    consumed: set = set()
    try:
        consumed.add(case_path.resolve())
        consumed.add(task_path.resolve())
    except OSError:
        pass

    selected: List[Tuple[Path, str]] = []
    for key in PATH_TEXT_KEYS:
        value = case.get(key)
        if isinstance(value, str) and value.strip():
            candidate = Path(value)
            if not candidate.is_absolute():
                candidate = input_dir / candidate
            selected.append((candidate, compact_path(candidate, input_dir)))
    for source in explicit_sources:
        selected.append((source, compact_path(source, input_dir)))

    if not selected and input_dir.is_dir():
        try:
            for candidate in sorted(input_dir.rglob("*")):
                if not candidate.is_file() or candidate.suffix.lower() not in TEXT_SUFFIXES | PDF_SUFFIXES:
                    continue
                try:
                    if candidate.resolve() in consumed:
                        continue
                except OSError:
                    pass
                selected.append((candidate, compact_path(candidate, input_dir)))
        except OSError as exc:
            errors.append("材料目录遍历失败: %s" % exc)

    for path, document in selected:
        try:
            resolved = path.resolve()
            if resolved in consumed:
                continue
            consumed.add(resolved)
        except OSError:
            pass
        if path.suffix.lower() not in TEXT_SUFFIXES | PDF_SUFFIXES:
            errors.append("不支持的文本抽取格式（需要 Agent 获取可读全文）: %s" % document)
            sources.append({"document": document, "role": "source", "extraction_status": "unsupported_format",
                            "sha256": None, "characters": 0, "lines": 0, "extraction_path": None})
            continue
        try:
            text = extract_pdf(path) if path.suffix.lower() in PDF_SUFFIXES else read_utf8(path)
            # Guard against accidental duplicate inventory IDs after compaction.
            original = document
            serial = 2
            while any(item["document"] == document for item in sources):
                document = "%s.%d%s" % (Path(original).stem, serial, Path(original).suffix)
                serial += 1
            entry = source_entry(document, "source", text)
            sources.append(entry)
            extracted_relative = Path(entry["extraction_path"]).relative_to("extracted")
            atomic_write_text(safe_extracted_path(work_dir, extracted_relative.as_posix()), text)
        except AuditError as exc:
            errors.append(str(exc))
            sources.append({"document": document, "role": "source", "extraction_status": "unreadable",
                            "sha256": None, "characters": 0, "lines": 0, "extraction_path": None})

    inline_text = next((case.get(key) for key in INLINE_TEXT_KEYS if is_nonempty_string(case.get(key))), None)
    if inline_text is not None:
        document = "manuscript_inline.txt"
        sources.append(source_entry(document, "source", inline_text))
        atomic_write_text(safe_extracted_path(work_dir, document), inline_text)

    if not any(item.get("role") == "source" and item.get("extraction_status") == "extracted" for item in sources):
        errors.append("没有可读全文；不得把 task.md 当作论文全文，后续必须记录 not_checkable/partial。")
    return case, task_text, case.get("output_contract", copy.deepcopy(DEFAULT_CONTRACT)), sources, errors


def canonical_values(case_id: Any, fields: List[Dict[str, Any]], review: Optional[Dict[str, Any]],
                     sources: List[Dict[str, Any]], fallback: bool = False) -> Tuple[Dict[str, Any], List[str]]:
    """Project canonical review data onto every field in output_contract."""
    requirements = review.get("requirements", []) if review else []
    findings = review.get("findings", []) if review else []
    missing = review.get("missing_materials", []) if review else []
    limitations = review.get("limitations", []) if review else []
    recommendations = review.get("recommendations", []) if review else []
    if fallback:
        missing = [{
            "material_id": "M-INIT",
            "material": "任务特定方法学审查",
            "status": "not_performed",
            "reason": "当前为 init 生成的安全回退，尚未完成 Agent 审查。",
            "impact": "不能据此判定通过、无缺陷或完成覆盖。",
            "requirement_ids": [],
        }]
        limitations = ["该结果是初始化回退；必须完成 plan/review、checkpoint 和 finalize 验证后才可交付。"]
    status = completion_status(review) if review else "partial"
    gate = severity_gate(findings) if review else "not_assessed"
    summary = review.get("summary", "") if review else "自动回退：尚未完成研究方法与统计审查。"
    metadata = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": utc_now(),
        "fallback": fallback,
        "requirement_count": len(requirements),
        "finding_count": len(findings),
        "missing_material_count": len(missing),
        "statistics_recalculated": False,
    }
    aliases = {
        "status": status,
        "completion_status": status,
        "summary": summary,
        "overall_summary": summary,
        "overall_assessment": summary,
        "review_report": review.get("review_report", "") if review else "",
        "uncertainty": list(limitations) + ["缺失材料 %s：%s" % (m.get("material_id"), m.get("reason")) for m in missing],
        "change_log": review.get("change_log", []) if review else ["init：仅生成自动 partial fallback，尚未完成审查"],
        "severity_gate": gate,
        "overall_severity": gate,
        "gate": gate,
        "decision": gate,
        "requirements": requirements,
        "requirement_checks": requirements,
        "coverage_matrix": requirements,
        "findings": findings,
        "issues": findings,
        "missing_materials": missing,
        "material_gaps": missing,
        "limitations": limitations,
        "recommendations": recommendations,
        "sources": sources,
        "source_inventory": sources,
        "audit_metadata": metadata,
        "metadata": metadata,
    }
    custom = review.get("contract_values", {}) if review else {}
    if not isinstance(custom, dict):
        custom = {}
    result: Dict[str, Any] = {"case_id": case_id}
    unfilled: List[str] = []
    for field in fields:
        name = field["name"]
        if name in aliases:
            result[name] = copy.deepcopy(aliases[name])
        elif name in custom:
            result[name] = copy.deepcopy(custom[name])
        elif fallback or field.get("has_explicit_default"):
            result[name] = copy.deepcopy(field["fallback"])
            if not fallback:
                unfilled.append(name)
        else:
            result[name] = copy.deepcopy(field["fallback"])
            unfilled.append(name)
    return result, unfilled


def fallback_report(case_id: Any, errors: Sequence[str]) -> str:
    lines = [
        "# 研究方法与统计审查报告（自动回退）", "", FALLBACK_MARKER, "",
        "- case_id: `%s`" % case_id,
        "- 完成状态: **partial**",
        "- 严重度门控: **not_assessed**", "",
        "此文件由 `init` 立即生成，仅保证崩溃或材料失败时不伪造完成状态。",
        "它不代表已经阅读全文，也不代表任何检查项 clean。", "",
        "## 初始化错误与限制", "",
    ]
    lines.extend("- %s" % item for item in (errors or ["尚未完成 Agent 审查。"]))
    lines.extend(["", "## 恢复", "", "登记 task.md 的任务特定要求，完成 review.json 与覆盖校验后重新 finalize。", ""])
    return "\n".join(lines)


def command_init(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case, task_text, raw_contract, sources, errors = extract_inputs(
        input_dir, work_dir,
        Path(args.case_file) if args.case_file else None,
        Path(args.task_file) if args.task_file else None,
        [Path(item) for item in args.source],
    )
    case_id = (case.get("case_id") or case.get("id") or "unknown-case") if isinstance(case, dict) else "unknown-case"
    fields = normalize_contract(raw_contract)
    result, _ = canonical_values(case_id, fields, None, sources, fallback=True)

    # These two writes intentionally precede plan construction: a later failure
    # still leaves a complete, honest partial fallback at the official paths.
    fallback_md = fallback_report(case_id, errors)
    if "review_report" in result:
        result["review_report"] = fallback_md
    write_json(output_dir / "result.json", result)
    atomic_write_text(output_dir / "review_report.md", fallback_md)

    plan = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "created_at": utc_now(),
        "task_analysis": {
            "registration_complete": False,
            "task_sha256": sha256_text(task_text) if task_text else None,
            "registration_notes": "Agent 必须逐句阅读 task.md 后登记；不得使用预设隐藏答案。",
            "unmapped_task_points": ["尚未登记任务要求"],
        },
        "output_contract": raw_contract,
        "output_contract_fields": fields,
        "sources": sources,
        "initialization_errors": errors,
        "requirements": [],
        "requirement_template": {
            "requirement_id": "R-001",
            "requirement": "task.md 中一条可独立检查的要求",
            "source": "task",
            "source_locator": {"document": "task.md", "section": "任务要求"},
            "source_quote": "task.md 的逐字原文",
            "applicability": "applicable",
            "rationale": "登记边界与适用性说明",
        },
    }
    write_json(work_dir / "plan.json", plan)
    write_json(work_dir / "run_config.json", {"output_dir": str(output_dir), "input_dir": str(input_dir)})
    write_json(work_dir / "review_template.json", {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "task_coverage_confirmed": False,
        "unmapped_task_points": [],
        "summary": "",
        "requirements": [],
        "findings": [],
        "missing_materials": [],
        "limitations": [],
        "recommendations": [],
        "contract_values": {},
    })
    initialize_checkpoints(work_dir, errors)
    print(json_text({"case_id": case_id, "fallback_written": True, "plan": str(work_dir / "plan.json"),
                     "sources_extracted": len([s for s in sources if s.get("extraction_status") == "extracted"]),
                     "initialization_errors": errors}).rstrip())
    return 0


# ---------------------------------------------------------------------------
# Structural, evidence, and bidirectional coverage validation.
# ---------------------------------------------------------------------------


def evidence_errors(evidence: Any, prefix: str, documents: Dict[str, str], errors: List[str]) -> None:
    if not require_list_of_dicts(evidence) or not evidence:
        errors.append(prefix + " 必须是非空 evidence 对象列表。")
        return
    for index, item in enumerate(evidence):
        at = "%s.evidence[%d]" % (prefix, index)
        locator = item.get("locator")
        if not isinstance(locator, dict) or not is_nonempty_string(locator.get("document")):
            errors.append(at + " 缺少 locator.document。")
            continue
        if not is_nonempty_string(item.get("quote")):
            errors.append(at + " 缺少原文 quote。")
        if not is_nonempty_string(item.get("supports")):
            errors.append(at + " 缺少 supports，说明证据实际支持什么。")
        document = locator["document"]
        quote = item.get("quote")
        if document not in documents:
            errors.append(at + " 引用了未登记材料: " + document)
        elif is_nonempty_string(quote) and normalized_quote(quote) not in normalized_quote(documents[document]):
            errors.append(at + " 的 quote 无法在 %s 中逐字定位（仅忽略空白差异）。" % document)


def validate_plan(plan: Any, expected_case_id: Any = None) -> List[str]:
    errors: List[str] = []
    if not isinstance(plan, dict):
        return ["plan.json 顶层必须是对象。"]
    requirements = plan.get("requirements")
    if not require_list_of_dicts(requirements) or not requirements:
        errors.append("plan.requirements 必须包含至少一条任务特定要求。")
        return errors
    analysis = plan.get("task_analysis")
    if not isinstance(analysis, dict) or analysis.get("registration_complete") is not True:
        errors.append("plan.task_analysis.registration_complete 必须为 true。")
    if not isinstance(analysis, dict) or analysis.get("unmapped_task_points") != []:
        errors.append("plan.task_analysis.unmapped_task_points 必须为空；未映射内容必须登记或说明。")
    seen = set()
    for index, req in enumerate(requirements):
        prefix = "plan.requirements[%d]" % index
        rid = req.get("requirement_id")
        if not is_nonempty_string(rid):
            errors.append(prefix + " 缺少 requirement_id。")
        elif rid in seen:
            errors.append("重复 requirement_id: " + rid)
        else:
            seen.add(rid)
        for key in ("requirement", "source", "rationale"):
            if not is_nonempty_string(req.get(key)):
                errors.append(prefix + " 缺少 " + key + "。")
        locator = req.get("source_locator")
        if not isinstance(locator, dict) or not is_nonempty_string(locator.get("document")):
            errors.append(prefix + " 缺少 source_locator.document。")
        if not is_nonempty_string(req.get("source_quote")):
            errors.append(prefix + " 缺少 source_quote。")
    if expected_case_id is not None and plan.get("case_id") != expected_case_id:
        errors.append("plan.case_id 与 review/case.json 不一致。")
    return errors


def load_source_documents(work_dir: Path, plan: Dict[str, Any]) -> Dict[str, str]:
    documents: Dict[str, str] = {}
    for source in plan.get("sources", []):
        if not isinstance(source, dict) or source.get("extraction_status") != "extracted":
            continue
        document = source.get("document")
        relative = source.get("extraction_path")
        if not is_nonempty_string(document) or not is_nonempty_string(relative):
            continue
        try:
            documents[document] = read_utf8(work_dir / relative)
        except AuditError:
            continue
    return documents


def validate_review(plan: Any, review: Any) -> Tuple[List[str], Dict[str, Any]]:
    errors = validate_plan(plan)
    if not isinstance(review, dict):
        return errors + ["review.json 顶层必须是对象。"], {}
    if not isinstance(plan, dict):
        return errors, {}
    if review.get("case_id") != plan.get("case_id"):
        errors.append("review.case_id 与 plan.case_id 不一致。")
    if review.get("task_coverage_confirmed") is not True:
        errors.append("review.task_coverage_confirmed 必须为 true；否则不能声称任务要求已完整登记。")
    if review.get("unmapped_task_points") != []:
        errors.append("review.unmapped_task_points 必须为空；不得遗留未覆盖任务点。")
    if not is_nonempty_string(review.get("summary")):
        errors.append("review.summary 不能为空。")

    requirements = review.get("requirements")
    findings = review.get("findings")
    if not require_list_of_dicts(requirements) or not requirements:
        errors.append("review.requirements 必须是非空对象列表。")
        requirements = []
    if not require_list_of_dicts(findings):
        errors.append("review.findings 必须是对象列表。")
        findings = []
    missing = review.get("missing_materials", [])
    if not require_list_of_dicts(missing):
        errors.append("review.missing_materials 必须是对象列表。")
        missing = []
    for list_key in ("limitations", "recommendations"):
        if not isinstance(review.get(list_key, []), list):
            errors.append("review.%s 必须是列表。" % list_key)
    if not isinstance(review.get("contract_values", {}), dict):
        errors.append("review.contract_values 必须是对象。")

    documents = load_source_documents_from_plan(plan)
    req_by_id: Dict[str, Dict[str, Any]] = {}
    finding_by_id: Dict[str, Dict[str, Any]] = {}
    missing_by_id: Dict[str, Dict[str, Any]] = {}
    plan_req_by_id = {req.get("requirement_id"): req for req in plan.get("requirements", [])
                      if isinstance(req, dict) and is_nonempty_string(req.get("requirement_id"))}

    for index, req in enumerate(requirements):
        prefix = "requirements[%d]" % index
        rid = req.get("requirement_id")
        if not is_nonempty_string(rid):
            errors.append(prefix + " 缺少 requirement_id。")
            continue
        prefix = rid
        if rid in req_by_id:
            errors.append("重复 requirement_id: " + rid)
        req_by_id[rid] = req
        if rid not in plan_req_by_id:
            errors.append(rid + " 未在 plan 中登记，破坏 task→检查项追踪。")
        else:
            for key in ("requirement", "source", "source_quote"):
                if req.get(key) != plan_req_by_id[rid].get(key):
                    errors.append("%s 的 %s 与 plan 登记不一致。" % (rid, key))
        status = req.get("check_status")
        if status not in CHECK_STATUSES:
            errors.append("%s.check_status 无效或仍为 pending: %r" % (rid, status))
        if not isinstance(req.get("finding_ids"), list) or not all(is_nonempty_string(x) for x in req.get("finding_ids", [])):
            errors.append(rid + ".finding_ids 必须是字符串列表。")
        evidence_errors(req.get("evidence"), rid, documents, errors) if status != "not_applicable" else None
        if status == "not_applicable" and not is_nonempty_string(req.get("rationale")):
            errors.append(rid + " 标记 not_applicable 时必须给出 rationale。")
        if status == "checked_clean":
            if req.get("finding_ids"):
                errors.append(rid + " 同时标记 checked_clean 和 finding_ids，状态矛盾。")
            # evidence_errors above enforces actual locatable evidence; a bare
            # assertion or an empty evidence list cannot pass as clean.
        if status == "checked_with_findings" and not req.get("finding_ids"):
            errors.append(rid + " 标记 checked_with_findings 但没有 finding_id。")
        if status in {"partial", "not_checkable"}:
            linked_missing = [m for m in missing if rid in m.get("requirement_ids", [])]
            limitation_text = "\n".join(str(x) for x in review.get("limitations", []))
            if not linked_missing and rid not in limitation_text and not is_nonempty_string(req.get("gap_reason")):
                errors.append(rid + " 为 %s，但缺少 missing_material、limitations 或 gap_reason。" % status)

    for index, finding in enumerate(findings):
        prefix = "findings[%d]" % index
        fid = finding.get("finding_id")
        if not is_nonempty_string(fid):
            errors.append(prefix + " 缺少 finding_id。")
            continue
        prefix = fid
        if fid in finding_by_id:
            errors.append("重复 finding_id: " + fid)
        finding_by_id[fid] = finding
        for key in ("title", "defect_type", "severity", "recommendation", "status"):
            if not is_nonempty_string(finding.get(key)):
                errors.append("%s 缺少 %s。" % (prefix, key))
        if finding.get("severity") not in SEVERITIES:
            errors.append(prefix + " severity 无效。")
        if finding.get("status") not in FINDING_STATUSES:
            errors.append(prefix + " status 无效。")
        rid = finding.get("requirement_id")
        if not is_nonempty_string(rid):
            errors.append(prefix + " 缺少单个主映射 requirement_id。")
        elif rid not in req_by_id:
            errors.append("%s 悬挂引用不存在的 requirement_id: %s" % (prefix, rid))
        locator = finding.get("locator")
        if not isinstance(locator, dict) or not is_nonempty_string(locator.get("document")):
            errors.append(prefix + " 缺少 locator.document。")
        if not is_nonempty_string(finding.get("quote")):
            errors.append(prefix + " 缺少原文 quote。")
        elif isinstance(locator, dict) and locator.get("document") in documents:
            if normalized_quote(finding["quote"]) not in normalized_quote(documents[locator["document"]]):
                errors.append(prefix + " 的主 quote 无法在原文定位。")
        elif isinstance(locator, dict):
            errors.append(prefix + " 主 locator 引用了未登记或不可读材料。")
        evidence_errors(finding.get("evidence"), prefix, documents, errors)

    for rid, req in req_by_id.items():
        for fid in req.get("finding_ids", []):
            if fid not in finding_by_id:
                errors.append("%s 悬挂引用不存在的 finding_id: %s" % (rid, fid))
            elif finding_by_id[fid].get("requirement_id") != rid:
                errors.append("双向映射不一致: %s 列出 %s，但 finding 主 requirement_id 不同。" % (rid, fid))
    for fid, finding in finding_by_id.items():
        rid = finding.get("requirement_id")
        if rid in req_by_id and fid not in req_by_id[rid].get("finding_ids", []):
            errors.append("双向映射缺失: %s.requirement_id=%s，但 requirement 未列出该 finding。" % (fid, rid))
        if finding.get("status") == "resolved":
            if not is_nonempty_string(finding.get("resolution_evidence")):
                errors.append(fid + " 标记 resolved 但没有 resolution_evidence。")

    for index, material in enumerate(missing):
        mid = material.get("material_id")
        prefix = "missing_materials[%d]" % index
        if not is_nonempty_string(mid):
            errors.append(prefix + " 缺少 material_id。")
            continue
        if mid in missing_by_id:
            errors.append("重复 material_id: " + mid)
        missing_by_id[mid] = material
        for key in ("material", "status", "reason", "impact"):
            if not is_nonempty_string(material.get(key)):
                errors.append("%s 缺少 %s。" % (mid, key))
        rids = material.get("requirement_ids")
        if not isinstance(rids, list) or not rids:
            errors.append(mid + ".requirement_ids 必须非空，以记录缺失覆盖影响。")
        else:
            for rid in rids:
                if rid not in req_by_id:
                    errors.append("%s 悬挂引用 requirement_id: %s" % (mid, rid))
                elif req_by_id[rid].get("check_status") not in {"partial", "not_checkable"}:
                    errors.append("%s 关联的 %s 必须降级为 partial/not_checkable。" % (mid, rid))

    for source in plan.get("sources", []):
        if source.get("role") == "source" and source.get("extraction_status") != "extracted":
            if not missing:
                errors.append("存在不可读全文材料，但 missing_materials 为空。")
            if completion_status(review) == "complete":
                errors.append("存在不可读材料时不得声称 complete。")
    context = {"requirements": req_by_id, "findings": finding_by_id, "missing": missing_by_id}
    return errors, context


def load_source_documents_from_plan(plan: Dict[str, Any]) -> Dict[str, str]:
    """Read source snapshots recorded in plan; plan stores work-relative paths."""
    # validate_review receives no path argument, so the plan carries a private
    # runtime-only base set by validate_work.  It is never serialized to output.
    base = Path(plan.get("_runtime_work_dir", "."))
    return load_source_documents(base, plan)


def completion_status(review: Dict[str, Any]) -> str:
    requirements = review.get("requirements", [])
    findings = review.get("findings", [])
    if any(req.get("check_status") in {"partial", "not_checkable"} for req in requirements if isinstance(req, dict)):
        return "partial"
    if any(finding.get("status") in {"partially_verified", "unresolved"} for finding in findings if isinstance(finding, dict)):
        return "partial"
    if review.get("missing_materials"):
        return "partial"
    return "complete"


def severity_gate(findings: Sequence[Dict[str, Any]]) -> str:
    active = [item for item in findings if item.get("status") != "resolved"]
    severities = {item.get("severity") for item in active}
    if "critical" in severities:
        return "critical"
    if "major" in severities:
        return "major_revision"
    if "minor" in severities:
        return "minor_revision"
    if "informational" in severities:
        return "informational"
    return "pass"


def validate_work(work_dir: Path, require_report: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any], List[str]]:
    plan = load_json(work_dir / "plan.json")
    review = load_json(work_dir / "review.json")
    if isinstance(plan, dict):
        plan["_runtime_work_dir"] = str(work_dir)
    errors, _ = validate_review(plan, review)
    if isinstance(plan, dict):
        documents = load_source_documents(work_dir, plan)
        # Requirement registration is itself evidence-bearing: task quotes must
        # remain locatable and the reviewed task snapshot must not silently drift.
        task_analysis = plan.get("task_analysis", {})
        expected_task_hash = task_analysis.get("task_sha256") if isinstance(task_analysis, dict) else None
        if expected_task_hash and "task.md" in documents and expected_task_hash != sha256_text(documents["task.md"]):
            errors.append("plan.task_analysis.task_sha256 与当前 task.md 抽取快照不一致。")
        for source in plan.get("sources", []):
            document = source.get("document") if isinstance(source, dict) else None
            expected_hash = source.get("sha256") if isinstance(source, dict) else None
            if document in documents and expected_hash and sha256_text(documents[document]) != expected_hash:
                errors.append("材料抽取快照 SHA256 已变化: %s；须重新核对证据。" % document)
        for req in plan.get("requirements", []) if isinstance(plan.get("requirements"), list) else []:
            if not isinstance(req, dict):
                continue
            rid = req.get("requirement_id", "未命名 requirement")
            locator = req.get("source_locator", {})
            document = locator.get("document") if isinstance(locator, dict) else None
            quote = req.get("source_quote")
            if document not in documents:
                errors.append("%s 的 source_locator 未指向可读已登记材料: %s" % (rid, document))
            elif is_nonempty_string(quote) and normalized_quote(quote) not in normalized_quote(documents[document]):
                errors.append("%s 的 source_quote 无法在 %s 中逐字定位。" % (rid, document))
        fields = normalize_contract(plan.get("output_contract"))
        _, unfilled = canonical_values(plan.get("case_id"), fields, review, plan.get("sources", []))
        for name in unfilled:
            errors.append("output_contract 字段 %s 未由 canonical review 或 review.contract_values 提供。" % name)
    if require_report:
        try:
            report = read_utf8(work_dir / "review_report.md")
            if FALLBACK_MARKER in report:
                errors.append("review_report.md 仍是自动 fallback。")
            for req in review.get("requirements", []) if isinstance(review, dict) else []:
                if req.get("requirement_id") not in report:
                    errors.append("review_report.md 未覆盖 requirement_id: %s" % req.get("requirement_id"))
            for finding in review.get("findings", []) if isinstance(review, dict) else []:
                if finding.get("finding_id") not in report:
                    errors.append("review_report.md 未覆盖 finding_id: %s" % finding.get("finding_id"))
        except AuditError as exc:
            errors.append(str(exc))
    return plan, review, errors


# ---------------------------------------------------------------------------
# Checkpoints and resume.  Completion checkpoints inspect real artifacts.
# ---------------------------------------------------------------------------


def checkpoint_path(work_dir: Path) -> Path:
    return work_dir / "checkpoints.jsonl"


def read_checkpoints(work_dir: Path) -> List[Dict[str, Any]]:
    path = checkpoint_path(work_dir)
    if not path.exists():
        return []
    events = []
    for line_number, line in enumerate(read_utf8(path).splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AuditError("checkpoint JSONL 损坏，行 %d: %s" % (line_number, exc))
        if not isinstance(event, dict):
            raise AuditError("checkpoint JSONL 行 %d 不是对象。" % line_number)
        events.append(event)
    return events


def append_checkpoint(work_dir: Path, stage: str, status: str, note: str = "",
                      validation_errors: Optional[List[str]] = None) -> Dict[str, Any]:
    events = read_checkpoints(work_dir)
    artifacts = {}
    for name in ("plan.json", "review.json", "review_report.md"):
        digest = sha256_file(work_dir / name)
        if digest:
            artifacts[name] = digest
    event = {
        "sequence": len(events) + 1,
        "timestamp": utc_now(),
        "stage": stage,
        "status": status,
        "note": note,
        "validation_errors": validation_errors or [],
        "artifact_sha256": artifacts,
    }
    atomic_write_text(checkpoint_path(work_dir), "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in events + [event]))
    write_json(work_dir / "checkpoint.json", event)
    return event


def initialize_checkpoints(work_dir: Path, errors: List[str]) -> None:
    # New init starts a new run.  Existing checkpoints are replaced only after
    # the official fallback has already been safely written.
    if checkpoint_path(work_dir).exists():
        checkpoint_path(work_dir).unlink()
    append_checkpoint(work_dir, "init", "started", "输入抽取并初始化运行。")
    append_checkpoint(work_dir, "fallback", "completed", "result.json 与 review_report.md 已以 partial 写出。", errors)
    append_checkpoint(work_dir, "plan_template", "completed", "plan.json 与 review_template.json 已生成。")
    append_checkpoint(work_dir, "init", "completed", "可进入任务要求登记；尚未声称完成审查。", errors)


def command_checkpoint(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    errors: List[str] = []
    if args.status == "completed":
        if args.stage == "requirements_registered":
            plan = load_json(work_dir / "plan.json")
            errors = validate_plan(plan)
        elif args.stage == "evidence_reviewed":
            plan = load_json(work_dir / "plan.json")
            review = load_json(work_dir / "review.json")
            errors = validate_plan(plan)
            if not isinstance(review, dict):
                errors.append("review.json 顶层不是对象。")
            else:
                requirements = review.get("requirements")
                if not require_list_of_dicts(requirements) or not requirements:
                    errors.append("evidence_reviewed 需要非空 review.requirements。")
                else:
                    for req in requirements:
                        if req.get("check_status") not in CHECK_STATUSES:
                            errors.append("%s 尚无真实检查状态。" % req.get("requirement_id"))
        elif args.stage in {"coverage_audited", "review_written"}:
            _, _, errors = validate_work(work_dir, require_report=args.stage == "review_written")
    event = append_checkpoint(work_dir, args.stage, args.status, args.note, errors)
    print(json_text(event).rstrip())
    return 2 if args.status == "completed" and errors else 0


def command_resume(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    events = read_checkpoints(work_dir)
    completed = {event.get("stage") for event in events if event.get("status") == "completed" and not event.get("validation_errors")}
    finalized = any(event.get("stage") == "finalize" and event.get("status") == "completed"
                    and not event.get("validation_errors") for event in events)
    next_stage = "done" if finalized else next((stage for stage in STAGES if stage not in completed), "finalize")
    result = {
        "last_checkpoint": events[-1] if events else None,
        "completed_stages": sorted(completed),
        "next_action": next_stage,
        "artifacts": {name: (work_dir / name).exists() for name in
                      ("plan.json", "review.json", "review_report.md", "finalize_errors.json")},
        "resume_policy": "从 next_action 继续；不得跳过失败校验，不得把 init fallback 当作完成审查。",
    }
    print(json_text(result).rstrip())
    return 0


# ---------------------------------------------------------------------------
# Report rendering and atomic finalization.
# ---------------------------------------------------------------------------


def md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", "<br>")


def evidence_label(items: Sequence[Dict[str, Any]]) -> str:
    labels = []
    for item in items:
        locator = item.get("locator", {})
        place = str(locator.get("document", "未知材料"))
        if locator.get("section"):
            place += " / " + str(locator["section"])
        labels.append(place + "：“" + str(item.get("quote", "")) + "”")
    return "<br>".join(md(label) for label in labels)


def render_report(plan: Dict[str, Any], review: Dict[str, Any]) -> str:
    status = completion_status(review)
    gate = severity_gate(review.get("findings", []))
    lines = [
        "# 研究方法与统计审查报告", "",
        "- case_id: `%s`" % review.get("case_id"),
        "- 完成状态: **%s**" % status,
        "- 严重度门控: **%s**" % gate,
        "- 范围: 研究设计、变量定义、统计方法适配与报告、样本量、结果报告，以及事实/引用/方法/统计/论证/规范；不执行统计数值复算。", "",
        "## 总体结论", "", str(review.get("summary", "")), "",
        "## task-specific 要求 → 检查项 → finding 双向覆盖矩阵", "",
        "| requirement_id | 登记要求 | 检查状态 | 实际证据 | finding_ids |",
        "|---|---|---|---|---|",
    ]
    for req in review.get("requirements", []):
        lines.append("| %s | %s | %s | %s | %s |" % (
            md(req.get("requirement_id")), md(req.get("requirement")), md(req.get("check_status")),
            evidence_label(req.get("evidence", [])), md(", ".join(req.get("finding_ids", [])) or "无"),
        ))
    lines.extend(["", "## Findings", ""])
    findings = review.get("findings", [])
    if not findings:
        lines.extend(["无 finding；这不替代对 partial/not_checkable 项的披露。", ""])
    for finding in findings:
        lines.extend([
            "### %s：%s" % (finding.get("finding_id"), finding.get("title")), "",
            "- requirement_id: `%s`" % finding.get("requirement_id"),
            "- 缺陷类型: `%s`" % finding.get("defect_type"),
            "- 严重度: **%s**" % finding.get("severity"),
            "- status: `%s`" % finding.get("status"),
            "- 定位: `%s`" % md(json.dumps(finding.get("locator", {}), ensure_ascii=False)),
            "- 原文: “%s”" % finding.get("quote"),
            "- 证据与推理: %s" % evidence_label(finding.get("evidence", [])),
            "- 修改建议: %s" % finding.get("recommendation"), "",
        ])
    lines.extend(["## 缺失材料与诚实降级", ""])
    for item in review.get("missing_materials", []):
        lines.append("- **%s** `%s`：%s；影响：%s；关联：%s" % (
            item.get("material_id"), item.get("status"), item.get("reason"), item.get("impact"),
            ", ".join(item.get("requirement_ids", [])),
        ))
    if not review.get("missing_materials"):
        lines.append("无已登记缺失材料。")
    lines.extend(["", "## 限制", ""])
    lines.extend("- %s" % item for item in review.get("limitations", []))
    if not review.get("limitations"):
        lines.append("- 无额外限制；仍须按 finding status 理解证据边界。")
    lines.extend(["", "## 修改建议汇总", ""])
    lines.extend("- %s" % item for item in review.get("recommendations", []))
    if not review.get("recommendations"):
        lines.append("- 无。")
    lines.extend(["", "## 材料与抽取状态", "",
                  "| document | role | extraction_status | characters | sha256 |", "|---|---|---|---:|---|"])
    for source in plan.get("sources", []):
        lines.append("| %s | %s | %s | %s | `%s` |" % (
            md(source.get("document")), md(source.get("role")), md(source.get("extraction_status")),
            source.get("characters", 0), source.get("sha256") or "无",
        ))
    lines.append("")
    return "\n".join(lines)


def command_render_report(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    plan, review, errors = validate_work(work_dir, require_report=False)
    if errors:
        write_json(work_dir / "render_errors.json", {"timestamp": utc_now(), "errors": errors})
        raise AuditError("报告生成前校验失败；见 render_errors.json。")
    atomic_write_text(work_dir / "review_report.md", render_report(plan, review))
    print(json_text({"report_written": True, "requirements": len(review.get("requirements", [])),
                     "findings": len(review.get("findings", []))}).rstrip())
    return 0


def command_finalize(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir) if args.output_dir else None
    if output_dir is None:
        config = load_json(work_dir / "run_config.json")
        output_dir = Path(config.get("output_dir", "/app/output"))
    append_checkpoint(work_dir, "finalize", "started", "开始 plan/review、双向覆盖与报告校验。")
    try:
        plan, review, errors = validate_work(work_dir, require_report=True)
        if errors:
            raise AuditError("定稿校验失败，共 %d 项；保留现有 output，不用无效 review 覆盖 fallback。" % len(errors))
        fields = normalize_contract(plan.get("output_contract"))
        report = read_utf8(work_dir / "review_report.md")
        review["review_report"] = report
        review.setdefault("change_log", ["init：材料与 fallback 已登记", "agent：任务要求与审查矩阵已填写",
                                               "validate/render/finalize：双向覆盖、证据与报告校验通过"])
        result, unfilled = canonical_values(plan.get("case_id"), fields, review, plan.get("sources", []))
        if unfilled:
            raise AuditError("output_contract 存在未填字段: " + ", ".join(unfilled))
        output_dir.mkdir(parents=True, exist_ok=True)
        # Both source documents have passed validation.  Write each atomically;
        # no failed validation path reaches these writes.
        write_json(output_dir / "result.json", result)
        atomic_write_text(output_dir / "review_report.md", report)
        event = append_checkpoint(work_dir, "finalize", "completed",
                                  "校验通过并原子化输出。", [])
        print(json_text({"finalized": True, "case_id": result.get("case_id"),
                         "status": completion_status(review), "severity_gate": severity_gate(review.get("findings", [])),
                         "output_dir": str(output_dir), "checkpoint_sequence": event["sequence"]}).rstrip())
        return 0
    except Exception as exc:
        errors = locals().get("errors", [])
        if not errors:
            errors = [str(exc)]
        write_json(work_dir / "finalize_errors.json", {"timestamp": utc_now(), "errors": errors})
        append_checkpoint(work_dir, "finalize", "failed", str(exc), errors)
        print(json_text({"finalized": False, "errors": errors,
                         "fallback_preserved": (output_dir / "result.json").exists()}).rstrip(), file=sys.stderr)
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="抽取输入，立即写 partial fallback 与 plan 模板")
    init.add_argument("--input-dir", default="/input")
    init.add_argument("--work-dir", default="/app/work")
    init.add_argument("--output-dir", default="/app/output")
    init.add_argument("--case-file")
    init.add_argument("--task-file")
    init.add_argument("--source", action="append", default=[], help="显式全文路径，可重复")
    init.set_defaults(func=command_init)

    checkpoint = sub.add_parser("checkpoint", help="记录经过真实文件校验的阶段 checkpoint")
    checkpoint.add_argument("--work-dir", default="/app/work")
    checkpoint.add_argument("--stage", required=True, choices=STAGES)
    checkpoint.add_argument("--status", choices=("started", "completed", "failed"), default="completed")
    checkpoint.add_argument("--note", default="")
    checkpoint.set_defaults(func=command_checkpoint)

    resume = sub.add_parser("resume", help="读取 checkpoint 并给出下一真实阶段")
    resume.add_argument("--work-dir", default="/app/work")
    resume.set_defaults(func=command_resume)

    validate = sub.add_parser("validate", help="校验 plan/review 与双向覆盖，不写官方输出")
    validate.add_argument("--work-dir", default="/app/work")
    validate.add_argument("--require-report", action="store_true")

    def run_validate(args: argparse.Namespace) -> int:
        _, _, errors = validate_work(Path(args.work_dir), require_report=args.require_report)
        print(json_text({"valid": not errors, "errors": errors}).rstrip())
        return 0 if not errors else 2
    validate.set_defaults(func=run_validate)

    render = sub.add_parser("render-report", help="从已验证 review.json 生成完整 Markdown 报告")
    render.add_argument("--work-dir", default="/app/work")
    render.set_defaults(func=command_render_report)

    finalize = sub.add_parser("finalize", help="验证全部产物并原子化输出；失败时保留 fallback")
    finalize.add_argument("--work-dir", default="/app/work")
    finalize.add_argument("--output-dir")
    finalize.set_defaults(func=command_finalize)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except AuditError as exc:
        print(json_text({"error": str(exc)}).rstrip(), file=sys.stderr)
        return 2
    except OSError as exc:
        print(json_text({"error": "文件操作失败: %s" % exc}).rstrip(), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
